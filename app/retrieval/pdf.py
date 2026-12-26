import hashlib
import io
import multiprocessing
from collections.abc import Callable
from dataclasses import dataclass
from multiprocessing.connection import Connection
from pathlib import Path
from typing import Any

from pypdf import PdfReader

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


def extract_pages(pdf_bytes: bytes) -> list[PageText]:
    pages: list[PageText] = []
    reader = PdfReader(io.BytesIO(pdf_bytes))
    for number, page in enumerate(reader.pages, start=1):
        # PostgreSQL cannot store NUL characters or half characters.
        raw = (page.extract_text() or "").replace("\x00", " ")
        raw = raw.encode("utf-8", "replace").decode("utf-8")
        cleaned = " ".join(raw.split())
        if cleaned:
            pages.append(PageText(page=number, text=cleaned))
    return pages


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

DEFAULT_PARSE_TIMEOUT_SECONDS = 15.0


class PDFParseTimeoutError(TimeoutError):
    """Raised when PDF parsing exceeds the configured time limit."""


class PDFPageLimitError(ValueError):
    """Raised when a PDF has more pages than allowed."""


def _parse_pdf_worker(
    pdf_bytes: bytes,
    filename: str,
    chunk_size: int,
    chunk_overlap: int,
    max_pages: int | None,
    conn: Connection,
) -> None:
    try:
        total_pages = len(PdfReader(io.BytesIO(pdf_bytes)).pages)
        if max_pages is not None and total_pages > max_pages:
            conn.send(("page_limit", f"PDF '{filename}' exceeds {max_pages} pages."))
            return
        parsed = parse_pdf_bytes(
            pdf_bytes=pdf_bytes,
            filename=filename,
            chunk_size=chunk_size,
            chunk_overlap=chunk_overlap,
        )
        conn.send(("ok", (total_pages, parsed)))
    except Exception as exc:  # noqa: BLE001
        conn.send(("error", f"{type(exc).__name__}: {exc}"))
    finally:
        conn.close()


def parse_pdf_bytes_with_timeout(
    pdf_bytes: bytes,
    filename: str,
    *,
    timeout_seconds: float = DEFAULT_PARSE_TIMEOUT_SECONDS,
    max_pages: int | None = None,
    chunk_size: int = 800,
    chunk_overlap: int = 150,
    _worker: Callable[..., Any] = _parse_pdf_worker,
) -> tuple[int, ParsedDocument]:
    """Parse PDF bytes in an isolated child process with a hard wall-clock timeout."""
    ctx = multiprocessing.get_context("spawn")
    parent_conn, child_conn = ctx.Pipe(duplex=False)
    proc = ctx.Process(
        target=_worker,
        args=(pdf_bytes, filename, chunk_size, chunk_overlap, max_pages, child_conn),
    )
    proc.start()
    child_conn.close()

    try:
        if not parent_conn.poll(timeout_seconds):
            proc.terminate()
            proc.join(timeout=2.0)
            if proc.is_alive():
                proc.kill()
                proc.join(timeout=2.0)
            raise PDFParseTimeoutError(
                f"PDF '{filename}' exceeded the {timeout_seconds:g}s parse time limit."
            )
        try:
            status_tag, payload = parent_conn.recv()
        except EOFError as exc:
            proc.join(timeout=2.0)
            raise ValueError(
                f"PDF parser exited unexpectedly (code {proc.exitcode})."
            ) from exc
    finally:
        parent_conn.close()
        if proc.is_alive():
            proc.join(timeout=2.0)
            if proc.is_alive():
                proc.kill()
                proc.join(timeout=2.0)

    if status_tag == "ok":
        return payload
    if status_tag == "page_limit":
        raise PDFPageLimitError(payload)
    raise ValueError(payload)
