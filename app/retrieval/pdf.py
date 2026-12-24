import hashlib
from dataclasses import dataclass
from pathlib import Path

import pymupdf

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
    with pymupdf.open(stream=pdf_bytes, filetype="pdf") as doc:
        for page in doc:
            raw_text = page.get_text("text", sort=True)
            cleaned = " ".join(raw_text.split())
            if cleaned:
                pages.append(PageText(page=page.number + 1, text=cleaned))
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
    step = chunk_size - chunk_overlap

    for page_item in pages:
        text = page_item.text
        if len(text) <= chunk_size:
            chunks.append(
                TextChunk(page=page_item.page, chunk_index=0, content=text)
            )
            continue

        start = 0
        idx = 0
        while start < len(text):
            end = start + chunk_size
            slice_text = text[start:end].strip()
            if slice_text:
                chunks.append(
                    TextChunk(
                        page=page_item.page,
                        chunk_index=idx,
                        content=slice_text,
                    )
                )
                idx += 1
            if end >= len(text):
                break
            start += step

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
