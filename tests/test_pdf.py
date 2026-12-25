import io

from pypdf import PageObject
from reportlab.pdfgen import canvas

from app.retrieval.pdf import PageText, chunk_pages, parse_pdf_bytes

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


def test_blank_page_keeps_later_page_numbers():
    pdf_bytes = make_sample_pdf(["First page.", "", "Third page."])
    result = parse_pdf_bytes(pdf_bytes, filename="policy.pdf")
    assert [p.page for p in result.pages] == [1, 3]


def test_long_page_loses_no_words():
    words = [f"w{n}" for n in range(100)]
    page = PageText(page=1, text=" ".join(words))
    chunks = chunk_pages([page], chunk_size=40, chunk_overlap=10)
    assert {w for c in chunks for w in c.content.split()} == set(words)
    assert all(len(c.content) <= 40 for c in chunks)
    assert [c.chunk_index for c in chunks] == list(range(len(chunks)))
    assert chunks[0].content.split()[-1] in chunks[1].content.split()


def test_nul_characters_are_removed(monkeypatch):
    monkeypatch.setattr(PageObject, "extract_text", lambda self: "Amount \x00 5000")
    result = parse_pdf_bytes(make_sample_pdf(["Amount"]), filename="a.pdf")
    assert result.pages[0].text == "Amount 5000"
