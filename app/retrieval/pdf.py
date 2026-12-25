import hashlib
import io
from dataclasses import dataclass
from pathlib import Path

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
