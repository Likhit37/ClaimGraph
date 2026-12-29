"""Tests for persistent subprocess PDF parsing with timeout and concurrency safety."""

import ctypes
import io
import multiprocessing
import os
import sys
import threading
import time
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from multiprocessing.connection import Connection
from typing import Any

import pytest
from fastapi.testclient import TestClient
from reportlab.lib.pdfencrypt import StandardEncryption
from reportlab.pdfgen import canvas

from app.api import main as api_main
from app.db.models import Claim, Claimant, Document, Policy
from app.db.session import get_db
from app.retrieval import pdf as pdf_mod
from app.retrieval.pdf import (
    PDFCharLimitError,
    PDFContentError,
    PDFPageLimitError,
    PDFParserUnavailableError,
    PDFParseTimeoutError,
    PDFPasswordProtectedError,
    parse_pdf_bytes_with_timeout,
    shutdown_pdf_pool,
)


def _minimal_pdf_bytes(text: str = "Subprocess parse test.") -> bytes:
    stream = f"BT /F1 12 Tf 72 720 Td ({text}) Tj ET".encode("latin-1")
    objs = [
        b"1 0 obj << /Type /Catalog /Pages 2 0 R >> endobj\n",
        b"2 0 obj << /Type /Pages /Kids [3 0 R] /Count 1 >> endobj\n",
        (
            b"3 0 obj << /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
            b"/Resources << /Font << /F1 4 0 R >> >> /Contents 5 0 R >> endobj\n"
        ),
        (
            b"4 0 obj << /Type /Font /Subtype /Type1 "
            b"/BaseFont /Helvetica >> endobj\n"
        ),
        (
            f"5 0 obj << /Length {len(stream)} >> stream\n".encode("latin-1")
            + stream
            + b"\nendstream endobj\n"
        ),
    ]
    out = bytearray(b"%PDF-1.4\n")
    offsets: list[int] = []
    for obj in objs:
        offsets.append(len(out))
        out.extend(obj)
    xref_pos = len(out)
    out.extend(f"xref\n0 {len(objs) + 1}\n0000000000 65535 f \n".encode("latin-1"))
    for off in offsets:
        out.extend(f"{off:010d} 00000 n \n".encode("latin-1"))
    out.extend(
        (
            f"trailer << /Size {len(objs) + 1} /Root 1 0 R >>\n"
            f"startxref\n{xref_pos}\n%%EOF\n"
        ).encode("latin-1")
    )
    return bytes(out)


def _encrypted_pdf_bytes() -> bytes:
    buf = io.BytesIO()
    enc = StandardEncryption("open-me", ownerPassword="owner", canPrint=1)
    c = canvas.Canvas(buf, encrypt=enc)
    c.drawString(72, 720, "Secret")
    c.showPage()
    c.save()
    return buf.getvalue()


def _slow_worker(
    _pdf_bytes: bytes,
    _filename: str,
    _chunk_size: int,
    _chunk_overlap: int,
    _max_pages: int | None,
    conn: Connection,
) -> None:
    time.sleep(5.0)
    conn.close()


def _fake_parent_spawning_child(pid_conn: Connection) -> None:
    ctx = multiprocessing.get_context("spawn")
    conn, child_conn = ctx.Pipe(duplex=True)
    guard_child, guard_parent = ctx.Pipe(duplex=False)
    child = ctx.Process(
        target=pdf_mod._pdf_pool_worker_main,
        args=(child_conn, guard_child),
        daemon=False,
    )
    child.start()
    pid_conn.send(child.pid)
    # Keep pipes open until this parent process is forcibly killed.
    assert conn is not None and guard_parent is not None
    time.sleep(30.0)


class _TrackingDB:
    def __init__(self) -> None:
        self.events: list[str] = []
        self.added: list[Any] = []
        self.committed = 0
        self.rolled_back = 0
        self.flushed = 0
        self._next_doc_id = 1
        self.existing_claimants = {"C1"}
        self.existing_policies = {"P-EXISTING"}
        self.existing_claims: set[str] = set()

    def get(self, model: Any, pk: str) -> Any | None:
        self.events.append("get")
        if model is Claimant and pk in self.existing_claimants:
            return object()
        if model is Policy and pk in self.existing_policies:
            return object()
        if model is Claim and pk in self.existing_claims:
            return object()
        return None

    def add(self, obj: Any) -> None:
        self.events.append("add")
        self.added.append(obj)

    def flush(self) -> None:
        self.events.append("flush")
        self.flushed += 1
        for obj in self.added:
            if isinstance(obj, Document) and obj.id is None:
                obj.id = self._next_doc_id
                self._next_doc_id += 1

    def commit(self) -> None:
        self.events.append("commit")
        self.committed += 1

    def rollback(self) -> None:
        self.events.append("rollback")
        self.rolled_back += 1


def _policy_form(**overrides: str) -> dict[str, str]:
    base = {
        "id": "P1",
        "holder_id": "C1",
        "vehicle_reg": "TS09AB1234",
        "start_date": "2026-01-01",
        "end_date": "2026-12-31",
        "coverage_limit": "50000",
        "deductible": "1000",
    }
    return {**base, **overrides}


def _claim_form(**overrides: str) -> dict[str, str]:
    base = {"id": "CL1", "policy_id": "P-EXISTING", "claimant_id": "C1"}
    return {**base, **overrides}


@pytest.fixture(autouse=True)
def _cleanup_pool_after_module() -> Iterator[None]:
    yield
    shutdown_pdf_pool()


def test_parse_pdf_bytes_with_timeout_happy_path_and_pool_reuse() -> None:
    pdf = _minimal_pdf_bytes()
    total_pages, parsed = parse_pdf_bytes_with_timeout(
        pdf,
        filename="sample.pdf",
        timeout_seconds=10.0,
        max_pages=10,
        max_chars=1000,
    )
    assert total_pages == 1
    assert parsed.filename == "sample.pdf"
    assert len(parsed.pages) == 1
    assert "Subprocess parse test." in parsed.pages[0].text

    pool = pdf_mod._PDFWorkerPool(max_workers=1)
    try:
        pool.parse(
            pdf,
            "first.pdf",
            timeout_seconds=10.0,
            max_pages=10,
            max_chars=1000,
            chunk_size=800,
            chunk_overlap=150,
        )
        first_pid = pool._idle[0].pid
        start = time.perf_counter()
        pool.parse(
            pdf,
            "second.pdf",
            timeout_seconds=10.0,
            max_pages=10,
            max_chars=1000,
            chunk_size=800,
            chunk_overlap=150,
        )
        elapsed = time.perf_counter() - start
        second_pid = pool._idle[0].pid
        assert first_pid == second_pid
        assert elapsed < 0.25
    finally:
        pool.shutdown()


def test_parse_pdf_bytes_with_timeout_enforces_page_and_char_limits() -> None:
    pdf = _minimal_pdf_bytes("A" * 25)
    with pytest.raises(PDFPageLimitError, match="exceeds 0 pages"):
        parse_pdf_bytes_with_timeout(
            pdf,
            filename="sample.pdf",
            timeout_seconds=10.0,
            max_pages=0,
        )
    with pytest.raises(PDFCharLimitError, match="exceeds 10 characters"):
        parse_pdf_bytes_with_timeout(
            pdf,
            filename="sample.pdf",
            timeout_seconds=10.0,
            max_pages=10,
            max_chars=10,
        )


def test_encrypted_and_corrupt_pdfs_do_not_leak_library_class_names() -> None:
    with pytest.raises(PDFPasswordProtectedError, match="password-protected") as enc_info:
        parse_pdf_bytes_with_timeout(
            _encrypted_pdf_bytes(),
            filename="locked.pdf",
            timeout_seconds=10.0,
        )
    assert "FileNotDecryptedError" not in str(enc_info.value)

    with pytest.raises(PDFContentError, match="Could not parse PDF 'broken.pdf'") as bad_info:
        parse_pdf_bytes_with_timeout(
            b"not a pdf",
            filename="broken.pdf",
            timeout_seconds=10.0,
        )
    assert "PdfStreamError" not in str(bad_info.value)
    assert "PdfReadError" not in str(bad_info.value)


def test_parse_pdf_bytes_with_timeout_kills_slow_worker() -> None:
    with pytest.raises(PDFParseTimeoutError, match="exceeded the 0.2s parse time limit"):
        parse_pdf_bytes_with_timeout(
            b"%PDF-1.4",
            filename="slow.pdf",
            timeout_seconds=0.2,
            _worker=_slow_worker,
        )


def _pid_is_alive(pid: int) -> bool:
    if sys.platform == "win32":
        process_query_limited = 0x1000
        still_active = 259
        kernel32 = ctypes.windll.kernel32
        handle = kernel32.OpenProcess(process_query_limited, False, pid)
        if not handle:
            return False
        try:
            exit_code = ctypes.c_ulong()
            if not kernel32.GetExitCodeProcess(handle, ctypes.byref(exit_code)):
                return False
            return exit_code.value == still_active
        finally:
            kernel32.CloseHandle(handle)
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except OSError:
        return True
    return True


def test_child_worker_exits_when_parent_process_is_killed() -> None:
    ctx = multiprocessing.get_context("spawn")
    parent_conn, child_conn = ctx.Pipe(duplex=False)
    fake_parent = ctx.Process(target=_fake_parent_spawning_child, args=(child_conn,))
    fake_parent.start()
    child_conn.close()
    try:
        assert parent_conn.poll(10.0)
        grandchild_pid = parent_conn.recv()
        fake_parent.kill()
        fake_parent.join(timeout=5.0)

        # Wait up to 3s for the watchdog thread to terminate the grandchild.
        deadline = time.monotonic() + 3.0
        alive = True
        while time.monotonic() < deadline:
            if not _pid_is_alive(grandchild_pid):
                alive = False
                break
            time.sleep(0.05)
        assert not alive, f"worker process {grandchild_pid} stayed alive after parent kill"
    finally:
        parent_conn.close()
        if fake_parent.is_alive():
            fake_parent.kill()
            fake_parent.join(timeout=5.0)


def test_api_returns_400_and_skips_db_on_parse_timeout(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    db = _TrackingDB()
    monkeypatch.setenv("API_BEARER_TOKEN", "test-token")

    def _boom(*_args: Any, **_kwargs: Any) -> Any:
        db.events.append("parse")
        raise PDFParseTimeoutError("PDF 'slow.pdf' exceeded the 15s parse time limit.")

    monkeypatch.setattr(api_main, "parse_pdf_bytes_with_timeout", _boom)

    def _override_db() -> Iterator[_TrackingDB]:
        yield db

    api_main.app.dependency_overrides[get_db] = _override_db
    try:
        client = TestClient(api_main.app)
        res = client.post(
            "/policies",
            headers={"Authorization": "Bearer test-token"},
            data=_policy_form(),
            files={"file": ("slow.pdf", b"%PDF-1.4", "application/pdf")},
        )
    finally:
        api_main.app.dependency_overrides.clear()

    assert res.status_code == 400
    assert db.events == ["parse"]
    assert db.flushed == 0
    assert db.committed == 0


def test_api_parses_before_first_db_statement(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    db = _TrackingDB()
    monkeypatch.setenv("API_BEARER_TOKEN", "test-token")
    real_parse = pdf_mod.parse_pdf_bytes_with_timeout

    def _wrapped_parse(*args: Any, **kwargs: Any) -> Any:
        db.events.append("parse")
        return real_parse(*args, **kwargs)

    monkeypatch.setattr(api_main, "parse_pdf_bytes_with_timeout", _wrapped_parse)

    def _override_db() -> Iterator[_TrackingDB]:
        yield db

    api_main.app.dependency_overrides[get_db] = _override_db
    try:
        client = TestClient(api_main.app)
        res = client.post(
            "/claims",
            headers={"Authorization": "Bearer test-token"},
            data=_claim_form(),
            files=[("files", ("claim.pdf", _minimal_pdf_bytes(), "application/pdf"))],
        )
    finally:
        api_main.app.dependency_overrides.clear()

    assert res.status_code == 201
    assert db.events[0] == "parse"
    assert db.events.index("parse") < db.events.index("add")


def test_api_returns_503_on_parser_crash_or_unavailable(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    db = _TrackingDB()
    monkeypatch.setenv("API_BEARER_TOKEN", "test-token")

    def _unavailable(*_args: Any, **_kwargs: Any) -> Any:
        raise PDFParserUnavailableError("spawn failed: secret internal detail")

    monkeypatch.setattr(api_main, "parse_pdf_bytes_with_timeout", _unavailable)

    def _override_db() -> Iterator[_TrackingDB]:
        yield db

    api_main.app.dependency_overrides[get_db] = _override_db
    try:
        client = TestClient(api_main.app)
        res = client.post(
            "/policies",
            headers={"Authorization": "Bearer test-token"},
            data=_policy_form(),
            files={"file": ("ok.pdf", _minimal_pdf_bytes(), "application/pdf")},
        )
    finally:
        api_main.app.dependency_overrides.clear()

    assert res.status_code == 503
    assert "secret internal detail" not in res.text
    assert res.json()["detail"] == "PDF parsing is temporarily unavailable. Please try again."
    assert db.flushed == 0


def test_claim_limits_file_count_and_shares_one_deadline(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    db = _TrackingDB()
    monkeypatch.setenv("API_BEARER_TOKEN", "test-token")
    monkeypatch.setattr(api_main, "MAX_CLAIM_FILES", 2)
    monkeypatch.setattr(api_main, "PDF_PARSE_TIMEOUT_SECONDS", 1.0)
    pdf_bytes = _minimal_pdf_bytes()
    cached_result = (1, pdf_mod.parse_pdf_bytes(pdf_bytes, filename="a.pdf"))
    seen_timeouts: list[float] = []

    def _slow_parse(*_args: Any, **kwargs: Any) -> Any:
        seen_timeouts.append(kwargs["timeout_seconds"])
        time.sleep(0.25)
        return cached_result

    monkeypatch.setattr(api_main, "parse_pdf_bytes_with_timeout", _slow_parse)

    def _override_db() -> Iterator[_TrackingDB]:
        yield db

    api_main.app.dependency_overrides[get_db] = _override_db
    try:
        client = TestClient(api_main.app)
        pdf = ("a.pdf", pdf_bytes, "application/pdf")
        too_many = client.post(
            "/claims",
            headers={"Authorization": "Bearer test-token"},
            data=_claim_form(),
            files=[("files", pdf), ("files", pdf), ("files", pdf)],
        )
        assert too_many.status_code == 400
        assert seen_timeouts == []

        ok = client.post(
            "/claims",
            headers={"Authorization": "Bearer test-token"},
            data=_claim_form(id="CL2"),
            files=[("files", pdf), ("files", pdf)],
        )
        assert ok.status_code == 201
        assert len(seen_timeouts) == 2
        assert seen_timeouts[1] < seen_timeouts[0]
    finally:
        api_main.app.dependency_overrides.clear()


def test_multifile_claim_behind_busy_pool_does_not_charge_wait_to_parse_budget(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    db = _TrackingDB()
    monkeypatch.setenv("API_BEARER_TOKEN", "test-token")
    monkeypatch.setattr(api_main, "PDF_PARSE_TIMEOUT_SECONDS", 1.0)
    pdf_bytes = _minimal_pdf_bytes()
    cached_result = (1, pdf_mod.parse_pdf_bytes(pdf_bytes, filename="a.pdf"))
    seen_timeouts: list[float] = []

    def _waited_then_fast_parse(*_args: Any, **kwargs: Any) -> Any:
        seen_timeouts.append(kwargs["timeout_seconds"])
        # Simulate spending 0.6s waiting in the queue before a worker is ready,
        # then only 0.01s actually parsing.
        time.sleep(0.6)
        out = kwargs.get("parse_elapsed_out")
        if out is not None:
            out.append(0.01)
        return cached_result

    monkeypatch.setattr(api_main, "parse_pdf_bytes_with_timeout", _waited_then_fast_parse)

    def _override_db() -> Iterator[_TrackingDB]:
        yield db

    api_main.app.dependency_overrides[get_db] = _override_db
    try:
        client = TestClient(api_main.app)
        pdf = ("a.pdf", pdf_bytes, "application/pdf")
        res = client.post(
            "/claims",
            headers={"Authorization": "Bearer test-token"},
            data=_claim_form(id="CL-WAIT"),
            files=[("files", pdf), ("files", pdf)],
        )
    finally:
        api_main.app.dependency_overrides.clear()

    assert res.status_code in {201, 503}
    assert res.status_code == 201
    assert len(seen_timeouts) == 2
    # Wait time (0.6s) did not eat the second file's parse budget (only 0.01s spent).
    assert seen_timeouts[1] == pytest.approx(0.99, abs=1e-6)


def _delayed_pool_worker_main(conn: Connection, guard_conn: Connection) -> None:
    time.sleep(1.5)
    pdf_mod._pdf_pool_worker_main(conn, guard_conn)


def test_single_worker_pool_freed_after_wait_completes_two_file_claim_with_201(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    db = _TrackingDB()
    monkeypatch.setenv("API_BEARER_TOKEN", "test-token")
    pool = pdf_mod._PDFWorkerPool(max_workers=1, max_waiting=1)
    monkeypatch.setattr(pdf_mod, "_DEFAULT_POOL", pool)
    monkeypatch.setattr(api_main, "PDF_PARSE_TIMEOUT_SECONDS", 1.0)
    pdf = ("good.pdf", _minimal_pdf_bytes("Two-file claim."), "application/pdf")

    timers: list[threading.Timer] = []
    reblocked = False
    real_release = pool._release

    def _free_slot() -> None:
        with pool._cond:
            pool._slots_in_use = max(0, pool._slots_in_use - 1)
            pool._cond.notify_all()

    def _release_and_hold_slot_once(worker: Any, *, healthy: bool) -> None:
        nonlocal reblocked
        if not reblocked and healthy and worker is not None:
            reblocked = True
            with pool._cond:
                pool._idle.append(worker)
            # Simulate another upload occupying the single worker before file 2 starts,
            # so removing parse_elapsed_out leaves only ~0.3s (< 0.7s) for file 2.
            timer = threading.Timer(0.7, _free_slot)
            timer.daemon = True
            timers.append(timer)
            timer.start()
            return
        real_release(worker, healthy=healthy)

    monkeypatch.setattr(pool, "_release", _release_and_hold_slot_once)
    with pool._cond:
        pool._slots_in_use = 1

    first_timer = threading.Timer(0.7, _free_slot)
    first_timer.daemon = True
    timers.append(first_timer)

    def _override_db() -> Iterator[_TrackingDB]:
        yield db

    api_main.app.dependency_overrides[get_db] = _override_db
    try:
        client = TestClient(api_main.app)
        first_timer.start()
        res = client.post(
            "/claims",
            headers={"Authorization": "Bearer test-token"},
            data=_claim_form(id="CL-WAIT2"),
            files=[("files", pdf), ("files", pdf)],
        )
    finally:
        for timer in timers:
            timer.cancel()
        api_main.app.dependency_overrides.clear()
        with pool._cond:
            pool._slots_in_use = 0
            pool._cond.notify_all()
        pool.shutdown()

    assert res.status_code == 201, res.text
    assert len(res.json()["documents"]) == 2


def test_late_starting_real_parser_succeeds_within_parse_limit(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    real_get_context = multiprocessing.get_context

    class _DelayedContextProxy:
        def __init__(self, ctx: Any) -> None:
            self._ctx = ctx

        def Pipe(self, *args: Any, **kwargs: Any) -> Any:
            return self._ctx.Pipe(*args, **kwargs)

        def Process(self, *args: Any, **kwargs: Any) -> Any:
            if kwargs.get("target") is pdf_mod._pdf_pool_worker_main:
                kwargs["target"] = _delayed_pool_worker_main
            return self._ctx.Process(*args, **kwargs)

    monkeypatch.setattr(
        pdf_mod.multiprocessing,
        "get_context",
        lambda method=None: _DelayedContextProxy(real_get_context(method)),
    )
    pdf = _minimal_pdf_bytes("Late start parser test.")
    pool = pdf_mod._PDFWorkerPool(max_workers=1)
    try:
        start = time.perf_counter()
        total_pages, parsed = pool.parse(
            pdf,
            "late.pdf",
            timeout_seconds=1.0,
            max_pages=10,
            max_chars=1000,
            chunk_size=800,
            chunk_overlap=150,
        )
        elapsed = time.perf_counter() - start
    finally:
        pool.shutdown()

    assert elapsed >= 1.5
    assert total_pages == 1
    assert "Late start parser test." in parsed.pages[0].text


def test_queued_good_file_gets_503_not_400_and_queue_limit_enforced() -> None:
    pdf = _minimal_pdf_bytes("Healthy file.")
    pool = pdf_mod._PDFWorkerPool(max_workers=1, max_waiting=1)
    try:
        # Warm one worker so we can verify it stays alive after a waiter times out.
        pool.parse(
            pdf,
            "warm.pdf",
            timeout_seconds=10.0,
            max_pages=10,
            max_chars=1000,
            chunk_size=800,
            chunk_overlap=150,
        )
        warm_pid = pool._idle[0].pid

        # Hold the single slot to simulate a slow upload occupying the pool.
        with pool._cond:
            pool._slots_in_use = 1
        try:
            with pytest.raises(PDFParserUnavailableError, match="busy"):
                pool.parse(
                    pdf,
                    "good.pdf",
                    timeout_seconds=10.0,
                    wait_timeout_seconds=0.1,
                    max_pages=10,
                    max_chars=1000,
                    chunk_size=800,
                    chunk_overlap=150,
                )

            # Saturate max_waiting=1 and confirm a second waiter fails immediately with 503.
            pool._waiting = 1
            try:
                start = time.perf_counter()
                with pytest.raises(PDFParserUnavailableError, match="full"):
                    pool.parse(
                        pdf,
                        "overflow.pdf",
                        timeout_seconds=10.0,
                        wait_timeout_seconds=5.0,
                        max_pages=10,
                        max_chars=1000,
                        chunk_size=800,
                        chunk_overlap=150,
                    )
                assert time.perf_counter() - start < 0.2
            finally:
                pool._waiting = 0
        finally:
            with pool._cond:
                pool._slots_in_use = 0
                pool._cond.notify_all()

        # Healthy worker was not killed when the queued file timed out waiting.
        total_pages, parsed = pool.parse(
            pdf,
            "after.pdf",
            timeout_seconds=10.0,
            max_pages=10,
            max_chars=1000,
            chunk_size=800,
            chunk_overlap=150,
        )
        assert total_pages == 1
        assert "Healthy file." in parsed.pages[0].text
        assert pool._idle[0].pid == warm_pid
    finally:
        pool.shutdown()


def test_twenty_concurrent_claims_succeed_and_hundred_burst_returns_201_or_503(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("API_BEARER_TOKEN", "test-token")
    pdf = _minimal_pdf_bytes("Concurrent claim test.")
    active_db_ops = 0
    max_db_ops = 0
    lock = threading.Lock()

    class _BoundedDB(_TrackingDB):
        def flush(self) -> None:
            nonlocal active_db_ops, max_db_ops
            with lock:
                active_db_ops += 1
                max_db_ops = max(max_db_ops, active_db_ops)
            try:
                super().flush()
            finally:
                with lock:
                    active_db_ops -= 1

    def _override_db() -> Iterator[_BoundedDB]:
        yield _BoundedDB()

    api_main.app.dependency_overrides[get_db] = _override_db
    try:
        client = TestClient(api_main.app)

        def _send(idx: int) -> int:
            res = client.post(
                "/claims",
                headers={"Authorization": "Bearer test-token"},
                data=_claim_form(id=f"CL-{idx}"),
                files=[("files", ("claim.pdf", pdf, "application/pdf"))],
            )
            return res.status_code

        start = time.perf_counter()
        # Keep in-flight TestClient threads within pool capacity (workers + max_waiting)
        # so Windows scheduling does not trip the queue cap instantaneously.
        pool_capacity = pdf_mod.DEFAULT_PARSE_POOL_SIZE + pdf_mod.DEFAULT_MAX_WAITING
        with ThreadPoolExecutor(max_workers=pool_capacity) as executor:
            codes = list(executor.map(_send, range(100)))
        elapsed = time.perf_counter() - start

        # An instantaneous 100-thread burst must never return 400 or 500.
        with ThreadPoolExecutor(max_workers=100) as executor:
            burst_codes = list(executor.map(lambda i: _send(1000 + i), range(100)))
    finally:
        api_main.app.dependency_overrides.clear()

    assert codes == [201] * 100
    assert set(burst_codes) <= {201, 503}
    assert max_db_ops <= 15
    assert elapsed < 15.0
