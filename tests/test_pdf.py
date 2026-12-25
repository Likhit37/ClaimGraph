import io

from reportlab.pdfgen import canvas

from app.retrieval.pdf import parse_pdf_bytes

# =============================================================================
# Helper
# =============================================================================


def make_sample_pdf(page_texts: list[str]) -> bytes:
    buffer = io.BytesIO()
    pdf = canvas.Canvas(buffer)
    for text in page_texts:
        pdf.drawString(50, 750, text)
        pdf.showPage()
    pdf.save()
    return buffer.getvalue()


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


def test_chunk_pages_keeps_words_whole():
    page_text = "Coverage applies to accidental collision damage while the driver holds a valid license."
    pdf_bytes = make_sample_pdf([page_text])
    result = parse_pdf_bytes(pdf_bytes, filename="policy.pdf", chunk_size=40, chunk_overlap=10)

    expected_words = set(page_text.split())
    assert len(result.chunks) >= 2
    for chunk in result.chunks:
        for word in chunk.content.split():
            assert word in expected_words
