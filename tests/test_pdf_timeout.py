"""Tests for subprocess-isolated PDF parsing with wall-clock timeout."""

import time
from collections.abc import Iterator
from multiprocessing.connection import Connection
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.api import main as api_main
from app.db.session import get_db
from app.retrieval.pdf import (
    PDFPageLimitError,
    PDFParseTimeoutError,
    parse_pdf_bytes_with_timeout,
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


def test_parse_pdf_bytes_with_timeout_happy_path() -> None:
    total_pages, parsed = parse_pdf_bytes_with_timeout(
        _minimal_pdf_bytes(),
        filename="sample.pdf",
        timeout_seconds=10.0,
        max_pages=10,
    )
    assert total_pages == 1
    assert parsed.filename == "sample.pdf"
    assert len(parsed.pages) == 1
    assert "Subprocess parse test." in parsed.pages[0].text


def test_parse_pdf_bytes_with_timeout_enforces_page_limit() -> None:
    with pytest.raises(PDFPageLimitError, match="exceeds 0 pages"):
        parse_pdf_bytes_with_timeout(
            _minimal_pdf_bytes(),
            filename="sample.pdf",
            timeout_seconds=10.0,
            max_pages=0,
        )


def test_parse_pdf_bytes_with_timeout_kills_slow_worker() -> None:
    with pytest.raises(PDFParseTimeoutError, match="exceeded the 0.2s parse time limit"):
        parse_pdf_bytes_with_timeout(
            b"%PDF-1.4",
            filename="slow.pdf",
            timeout_seconds=0.2,
            _worker=_slow_worker,
        )


def test_api_returns_408_and_rolls_back_on_parse_timeout(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class _FakeDB:
        def __init__(self) -> None:
            self.committed = 0
            self.rolled_back = 0

        def add(self, _obj: Any) -> None:
            pass

        def flush(self) -> None:
            pass

        def commit(self) -> None:
            self.committed += 1

        def rollback(self) -> None:
            self.rolled_back += 1

    db = _FakeDB()
    monkeypatch.setenv("API_BEARER_TOKEN", "test-token")

    def _boom(*_args: Any, **_kwargs: Any) -> Any:
        raise PDFParseTimeoutError("PDF 'slow.pdf' exceeded the 15s parse time limit.")

    monkeypatch.setattr(api_main, "parse_pdf_bytes_with_timeout", _boom)

    def _override_db() -> Iterator[_FakeDB]:
        yield db

    api_main.app.dependency_overrides[get_db] = _override_db
    try:
        client = TestClient(api_main.app)
        res = client.post(
            "/policies",
            headers={"Authorization": "Bearer test-token"},
            data={
                "id": "P1",
                "holder_id": "C1",
                "vehicle_reg": "TS09AB1234",
                "start_date": "2026-01-01",
                "end_date": "2026-12-31",
                "coverage_limit": "50000",
                "deductible": "1000",
            },
            files={"file": ("slow.pdf", b"%PDF-1.4", "application/pdf")},
        )
    finally:
        api_main.app.dependency_overrides.clear()

    assert res.status_code == 408
    assert db.committed == 0
    assert db.rolled_back == 1
