import pymupdf

from app.retrieval.pdf import parse_pdf_bytes

# =============================================================================
# Helper
# =============================================================================


def make_sample_pdf(page_texts: list[str]) -> bytes:
    doc = pymupdf.open()
    for text in page_texts:
        page = doc.new_page()
        page.insert_text((50, 72), text)
    pdf_bytes = doc.tobytes()
    doc.close()
    return pdf_bytes


# =============================================================================
# Tests
# =============================================================================


def test_parse_pdf_preserves_page_numbers_and_hash():
    pdf_bytes = make_sample_pdf(
        [
            "Motor Policy Schedule. Coverage limit is 500000.",
            "Exclusions: Driving under the influence is not covered.",
        ]
    )
    result = parse_pdf_bytes(pdf_bytes, filename="policy.pdf", chunk_size=50, chunk_overlap=10)

    assert result.filename == "policy.pdf"
    assert len(result.sha256) == 64
    assert len(result.pages) == 2
    assert result.pages[0].page == 1
    assert result.pages[1].page == 2
    assert any(c.page == 2 and "Exclusions" in c.content for c in result.chunks)
