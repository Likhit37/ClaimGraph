import atexit
import hashlib
import io
import logging
import multiprocessing
import os
import pickle
import threading
import time
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass
from multiprocessing.connection import Connection
from pathlib import Path
from typing import Any

from pypdf import PdfReader
from pypdf.errors import FileNotDecryptedError, WrongPasswordError

logger = logging.getLogger(__name__)

# =============================================================================
# Data Structures
# =============================================================================


@dataclass(frozen=True)
class PageText:
    page: int
    text: str


@dataclass(frozen=True)
class TextChunk:
    page: int
    chunk_index: int
    content: str


@dataclass(frozen=True)
class ParsedDocument:
    filename: str
    sha256: str
    pages: list[PageText]
    chunks: list[TextChunk]


# =============================================================================
# Hashing & PDF Extraction
# =============================================================================


def compute_sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _extract_pages_from_reader(reader: PdfReader) -> list[PageText]:
    pages: list[PageText] = []
    for number, page in enumerate(reader.pages, start=1):
        # PostgreSQL cannot store NUL characters or half characters.
        raw = (page.extract_text() or "").replace("\x00", " ")
        raw = raw.encode("utf-8", "replace").decode("utf-8")
        cleaned = " ".join(raw.split())
        if cleaned:
            pages.append(PageText(page=number, text=cleaned))
    return pages


def extract_pages(pdf_bytes: bytes) -> list[PageText]:
    reader = PdfReader(io.BytesIO(pdf_bytes))
    return _extract_pages_from_reader(reader)


# =============================================================================
# Chunking
# =============================================================================


def chunk_pages(
    pages: list[PageText],
    chunk_size: int = 800,
    chunk_overlap: int = 150,
) -> list[TextChunk]:
    if chunk_overlap >= chunk_size:
        raise ValueError("chunk_overlap must be smaller than chunk_size")

    chunks: list[TextChunk] = []
    for page_item in pages:
        words = page_item.text.split()
        start = 0
        index = 0
        while start < len(words):
            end = start + 1
            while end < len(words) and len(" ".join(words[start : end + 1])) <= chunk_size:
                end += 1
            content = " ".join(words[start:end])
            chunks.append(TextChunk(page=page_item.page, chunk_index=index, content=content))
            index += 1
            if end == len(words):
                break
            # Step back over whole words so the next chunk repeats a little.
            back = end
            while back - 1 > start and len(" ".join(words[back - 1 : end])) <= chunk_overlap:
                back -= 1
            start = back
    return chunks


# =============================================================================
# Public Entrypoint
# =============================================================================


def parse_pdf_bytes(
    pdf_bytes: bytes,
    filename: str,
    chunk_size: int = 800,
    chunk_overlap: int = 150,
) -> ParsedDocument:
    pages = extract_pages(pdf_bytes)
    chunks = chunk_pages(pages, chunk_size=chunk_size, chunk_overlap=chunk_overlap)
    return ParsedDocument(
        filename=filename,
        sha256=compute_sha256(pdf_bytes),
        pages=pages,
        chunks=chunks,
    )


def parse_pdf_file(
    file_path: str | Path,
    chunk_size: int = 800,
    chunk_overlap: int = 150,
) -> ParsedDocument:
    path = Path(file_path)
    return parse_pdf_bytes(
        pdf_bytes=path.read_bytes(),
        filename=path.name,
        chunk_size=chunk_size,
        chunk_overlap=chunk_overlap,
    )


# =============================================================================
# Isolated Subprocess Pool With Wall-Clock Timeout
# =============================================================================

DEFAULT_PARSE_TIMEOUT_SECONDS = 15.0
DEFAULT_QUEUE_WAIT_SECONDS = 5.0
DEFAULT_STARTUP_TIMEOUT_SECONDS = 10.0
DEFAULT_PARSE_POOL_SIZE = 4
DEFAULT_MAX_WAITING = 16


class PDFParseTimeoutError(TimeoutError):
    """Raised when PDF parsing exceeds the configured time limit."""


class PDFPageLimitError(ValueError):
    """Raised when a PDF has more pages than allowed."""


class PDFCharLimitError(ValueError):
    """Raised when extracted PDF text exceeds the character limit."""


class PDFPasswordProtectedError(ValueError):
    """Raised when a PDF requires a password to open."""


class PDFContentError(ValueError):
    """Raised when a PDF cannot be parsed due to invalid or unsupported content."""


class PDFParserUnavailableError(RuntimeError):
    """Raised when the parser worker pool cannot start, crashes, or is full."""


def _watch_parent(guard_conn: Connection) -> None:
    """Exit immediately if the parent process dies or closes the guard pipe."""
    try:
        while True:
            guard_conn.recv()
    except (EOFError, OSError):
        os._exit(1)


def _run_parse_task(
    pdf_bytes: bytes,
    filename: str,
    chunk_size: int,
    chunk_overlap: int,
    max_pages: int | None,
    max_chars: int | None,
) -> tuple[int, ParsedDocument]:
    reader = PdfReader(io.BytesIO(pdf_bytes))
    total_pages = len(reader.pages)
    if max_pages is not None and total_pages > max_pages:
        raise PDFPageLimitError(f"PDF '{filename}' exceeds {max_pages} pages.")
    pages = _extract_pages_from_reader(reader)
    if max_chars is not None and sum(len(p.text) for p in pages) > max_chars:
        raise PDFCharLimitError(f"PDF '{filename}' exceeds {max_chars} characters.")
    chunks = chunk_pages(pages, chunk_size=chunk_size, chunk_overlap=chunk_overlap)
    parsed = ParsedDocument(
        filename=filename,
        sha256=compute_sha256(pdf_bytes),
        pages=pages,
        chunks=chunks,
    )
    return total_pages, parsed


def _parse_pdf_worker(
    pdf_bytes: bytes,
    filename: str,
    chunk_size: int,
    chunk_overlap: int,
    max_pages: int | None,
    conn: Connection,
    max_chars: int | None = None,
) -> None:
    try:
        result = _run_parse_task(
            pdf_bytes=pdf_bytes,
            filename=filename,
            chunk_size=chunk_size,
            chunk_overlap=chunk_overlap,
            max_pages=max_pages,
            max_chars=max_chars,
        )
        conn.send(("ok", result))
    except PDFPageLimitError:
        conn.send(("page_limit", max_pages))
    except PDFCharLimitError:
        conn.send(("char_limit", max_chars))
    except (FileNotDecryptedError, WrongPasswordError):
        conn.send(("encrypted", None))
    except Exception as exc:  # noqa: BLE001
        conn.send(("bad_pdf", f"{type(exc).__name__}: {exc}"))
    finally:
        conn.close()


def _pdf_pool_worker_main(conn: Connection, guard_conn: Connection) -> None:
    watcher = threading.Thread(target=_watch_parent, args=(guard_conn,), daemon=True)
    watcher.start()
    try:
        conn.send(("ready", None))
        while True:
            try:
                job = conn.recv()
            except (EOFError, OSError):
                break
            if job is None:
                break
            pdf_bytes, filename, chunk_size, chunk_overlap, max_pages, max_chars = job
            try:
                result = _run_parse_task(
                    pdf_bytes=pdf_bytes,
                    filename=filename,
                    chunk_size=chunk_size,
                    chunk_overlap=chunk_overlap,
                    max_pages=max_pages,
                    max_chars=max_chars,
                )
                conn.send(("ok", result))
            except PDFPageLimitError:
                conn.send(("page_limit", max_pages))
            except PDFCharLimitError:
                conn.send(("char_limit", max_chars))
            except (FileNotDecryptedError, WrongPasswordError):
                conn.send(("encrypted", None))
            except Exception as exc:  # noqa: BLE001
                conn.send(("bad_pdf", f"{type(exc).__name__}: {exc}"))
    except (EOFError, OSError):
        pass
    finally:
        conn.close()
        guard_conn.close()


def _guarded_one_off_worker(
    worker_fn: Callable[..., Any],
    pdf_bytes: bytes,
    filename: str,
    chunk_size: int,
    chunk_overlap: int,
    max_pages: int | None,
    conn: Connection,
    guard_conn: Connection,
) -> None:
    watcher = threading.Thread(target=_watch_parent, args=(guard_conn,), daemon=True)
    watcher.start()
    try:
        worker_fn(pdf_bytes, filename, chunk_size, chunk_overlap, max_pages, conn)
    finally:
        guard_conn.close()


def _stop_process(proc: Any, *, terminate: bool) -> None:
    if proc.is_alive():
        if terminate:
            proc.terminate()
        proc.join(timeout=2.0)
        if proc.is_alive():
            proc.kill()
            proc.join(timeout=2.0)
    if not proc.is_alive():
        proc.close()


def _decode_worker_reply(
    status_tag: str,
    payload: Any,
    *,
    filename: str,
) -> tuple[int, ParsedDocument]:
    if status_tag == "ok":
        return payload
    if status_tag == "page_limit":
        raise PDFPageLimitError(f"PDF '{filename}' exceeds {payload} pages.")
    if status_tag == "char_limit":
        raise PDFCharLimitError(f"PDF '{filename}' exceeds {payload} characters.")
    if status_tag == "encrypted":
        raise PDFPasswordProtectedError(f"PDF '{filename}' is password-protected.")
    if status_tag in {"bad_pdf", "error"}:
        logger.warning("PDF parse failed for %r: %s", filename, payload)
        raise PDFContentError(f"Could not parse PDF '{filename}'.")
    logger.error("Unexpected PDF worker status %r for %r", status_tag, filename)
    raise PDFParserUnavailableError("PDF parsing is temporarily unavailable.")


class _WorkerHandle:
    def __init__(self) -> None:
        ctx = multiprocessing.get_context("spawn")
        self.conn, child_conn = ctx.Pipe(duplex=True)
        guard_child, self.guard_parent = ctx.Pipe(duplex=False)
        self.proc = ctx.Process(
            target=_pdf_pool_worker_main,
            args=(child_conn, guard_child),
            daemon=True,
        )
        try:
            self.proc.start()
        except Exception:
            child_conn.close()
            guard_child.close()
            self.conn.close()
            self.guard_parent.close()
            raise
        child_conn.close()
        guard_child.close()
        try:
            if not self.conn.poll(DEFAULT_STARTUP_TIMEOUT_SECONDS):
                raise TimeoutError("PDF parser worker did not report ready in time.")
            ready_tag, _ = self.conn.recv()
            if ready_tag != "ready":
                raise RuntimeError(f"Unexpected worker ready tag: {ready_tag!r}")
        except Exception:
            self.close(graceful=False)
            raise

    @property
    def pid(self) -> int | None:
        return self.proc.pid

    def is_alive(self) -> bool:
        return self.proc.is_alive()

    def close(self, *, graceful: bool = False) -> None:
        if graceful and self.proc.is_alive():
            try:
                self.conn.send(None)
            except (BrokenPipeError, EOFError, OSError):
                pass
        for pipe in (self.conn, self.guard_parent):
            try:
                pipe.close()
            except OSError:
                pass
        _stop_process(self.proc, terminate=not graceful)


class _PDFWorkerPool:
    def __init__(
        self,
        max_workers: int = DEFAULT_PARSE_POOL_SIZE,
        max_waiting: int = DEFAULT_MAX_WAITING,
    ) -> None:
        self._max_workers = max_workers
        self._max_waiting = max_waiting
        self._lock = threading.Lock()
        self._cond = threading.Condition(self._lock)
        self._idle: deque[_WorkerHandle] = deque()
        self._slots_in_use = 0
        self._waiting = 0

    def _acquire(self, wait_deadline: float) -> _WorkerHandle | None:
        with self._cond:
            if self._slots_in_use >= self._max_workers:
                if self._waiting >= self._max_waiting:
                    raise PDFParserUnavailableError("PDF parser queue is full.")
                self._waiting += 1
                try:
                    while self._slots_in_use >= self._max_workers:
                        remaining = wait_deadline - time.monotonic()
                        if remaining <= 0:
                            raise PDFParserUnavailableError("PDF parser pool is busy.")
                        self._cond.wait(timeout=remaining)
                finally:
                    self._waiting -= 1
            self._slots_in_use += 1
            while self._idle:
                candidate = self._idle.popleft()
                if candidate.is_alive():
                    return candidate
                candidate.close(graceful=False)
            return None

    def _release(self, worker: _WorkerHandle | None, *, healthy: bool) -> None:
        if worker is not None and not (healthy and worker.is_alive()):
            worker.close(graceful=False)
            worker = None
        with self._cond:
            if worker is not None:
                self._idle.append(worker)
            self._slots_in_use -= 1
            self._cond.notify()

    def parse(
        self,
        pdf_bytes: bytes,
        filename: str,
        *,
        timeout_seconds: float,
        wait_timeout_seconds: float | None = None,
        parse_elapsed_out: list[float] | None = None,
        max_pages: int | None,
        max_chars: int | None,
        chunk_size: int,
        chunk_overlap: int,
    ) -> tuple[int, ParsedDocument]:
        wait_limit = (
            min(DEFAULT_QUEUE_WAIT_SECONDS, timeout_seconds)
            if wait_timeout_seconds is None
            else wait_timeout_seconds
        )
        wait_deadline = time.monotonic() + max(0.0, wait_limit)
        worker = self._acquire(wait_deadline)
        healthy = False
        try:
            if worker is None:
                try:
                    worker = _WorkerHandle()
                except Exception as exc:
                    logger.exception("Failed to start PDF parser worker")
                    raise PDFParserUnavailableError(
                        "PDF parsing is temporarily unavailable."
                    ) from exc

            # Start the parse clock only after a worker is acquired and reported ready.
            parse_started = time.monotonic()
            parse_deadline = parse_started + timeout_seconds

            job = (pdf_bytes, filename, chunk_size, chunk_overlap, max_pages, max_chars)
            try:
                worker.conn.send(job)
            except (BrokenPipeError, EOFError, OSError) as exc:
                logger.error("PDF parser worker failed while receiving job: %s", exc)
                raise PDFParserUnavailableError(
                    "PDF parsing is temporarily unavailable."
                ) from exc

            remaining = parse_deadline - time.monotonic()
            if remaining <= 0 or not worker.conn.poll(remaining):
                raise PDFParseTimeoutError(
                    f"PDF '{filename}' exceeded the {timeout_seconds:g}s parse time limit."
                )

            try:
                status_tag, payload = worker.conn.recv()
            except (EOFError, OSError, pickle.UnpicklingError) as exc:
                exit_code = worker.proc.exitcode
                logger.error(
                    "PDF parser worker exited unexpectedly (code %s): %s",
                    exit_code,
                    exc,
                )
                raise PDFParserUnavailableError(
                    "PDF parsing is temporarily unavailable."
                ) from exc

            if parse_elapsed_out is not None:
                parse_elapsed_out.append(max(0.0, time.monotonic() - parse_started))
            healthy = True
            return _decode_worker_reply(status_tag, payload, filename=filename)
        finally:
            self._release(worker, healthy=healthy)

    def shutdown(self) -> None:
        with self._cond:
            workers = list(self._idle)
            self._idle.clear()
        for worker in workers:
            worker.close(graceful=True)


_DEFAULT_POOL = _PDFWorkerPool()


def shutdown_pdf_pool() -> None:
    """Gracefully stop all idle PDF parser worker processes."""
    _DEFAULT_POOL.shutdown()


atexit.register(shutdown_pdf_pool)


def _parse_with_one_off_worker(
    pdf_bytes: bytes,
    filename: str,
    *,
    timeout_seconds: float,
    max_pages: int | None,
    chunk_size: int,
    chunk_overlap: int,
    worker_fn: Callable[..., Any],
) -> tuple[int, ParsedDocument]:
    ctx = multiprocessing.get_context("spawn")
    parent_conn, child_conn = ctx.Pipe(duplex=False)
    guard_child, guard_parent = ctx.Pipe(duplex=False)
    proc = ctx.Process(
        target=_guarded_one_off_worker,
        args=(
            worker_fn,
            pdf_bytes,
            filename,
            chunk_size,
            chunk_overlap,
            max_pages,
            child_conn,
            guard_child,
        ),
        daemon=True,
    )
    try:
        proc.start()
    except Exception as exc:
        child_conn.close()
        guard_child.close()
        parent_conn.close()
        guard_parent.close()
        logger.exception("Failed to start one-off PDF parser worker")
        raise PDFParserUnavailableError("PDF parsing is temporarily unavailable.") from exc
    child_conn.close()
    guard_child.close()

    try:
        if not parent_conn.poll(timeout_seconds):
            raise PDFParseTimeoutError(
                f"PDF '{filename}' exceeded the {timeout_seconds:g}s parse time limit."
            )
        try:
            status_tag, payload = parent_conn.recv()
        except (EOFError, OSError, pickle.UnpicklingError) as exc:
            logger.error("PDF parser worker exited unexpectedly (code %s): %s", proc.exitcode, exc)
            raise PDFParserUnavailableError("PDF parsing is temporarily unavailable.") from exc
    finally:
        parent_conn.close()
        guard_parent.close()
        _stop_process(proc, terminate=True)

    return _decode_worker_reply(status_tag, payload, filename=filename)


def parse_pdf_bytes_with_timeout(
    pdf_bytes: bytes,
    filename: str,
    *,
    timeout_seconds: float = DEFAULT_PARSE_TIMEOUT_SECONDS,
    wait_timeout_seconds: float | None = None,
    parse_elapsed_out: list[float] | None = None,
    max_pages: int | None = None,
    max_chars: int | None = None,
    chunk_size: int = 800,
    chunk_overlap: int = 150,
    _worker: Callable[..., Any] | None = None,
) -> tuple[int, ParsedDocument]:
    """Parse PDF bytes in an isolated child process with a hard wall-clock timeout."""
    if _worker is not None:
        started = time.monotonic()
        result = _parse_with_one_off_worker(
            pdf_bytes,
            filename,
            timeout_seconds=timeout_seconds,
            max_pages=max_pages,
            chunk_size=chunk_size,
            chunk_overlap=chunk_overlap,
            worker_fn=_worker,
        )
        if parse_elapsed_out is not None:
            parse_elapsed_out.append(max(0.0, time.monotonic() - started))
        return result
    return _DEFAULT_POOL.parse(
        pdf_bytes,
        filename,
        timeout_seconds=timeout_seconds,
        wait_timeout_seconds=wait_timeout_seconds,
        parse_elapsed_out=parse_elapsed_out,
        max_pages=max_pages,
        max_chars=max_chars,
        chunk_size=chunk_size,
        chunk_overlap=chunk_overlap,
    )
