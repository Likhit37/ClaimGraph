"""Hand-built PDFs for the file attacks."""

import zlib


def build(objects: list[bytes]) -> bytes:
    """A PDF from numbered objects. Object 1 must be the catalog."""
    out = bytearray(b"%PDF-1.7\n")
    offsets = []
    for number, body in enumerate(objects, start=1):
        offsets.append(len(out))
        out += b"%d 0 obj\n" % number + body + b"\nendobj\n"
    xref = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1)
    out += b"".join(b"%010d 00000 n \n" % offset for offset in offsets)
    out += b"trailer\n<< /Size %d /Root 1 0 R >>\n" % (len(objects) + 1)
    out += b"startxref\n%d\n%%%%EOF\n" % xref
    return bytes(out)


def stream(data: bytes, extra: bytes = b"", compress: bool = True) -> bytes:
    if compress:
        data = zlib.compress(data, 9)
        extra += b" /Filter /FlateDecode"
    return b"<< /Length %d%s >>\nstream\n" % (len(data), extra) + data + b"\nendstream"


FONT = b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"


def one_page(content: bytes, padding: int = 0, compress: bool = True) -> bytes:
    """One page with the given drawing commands, plus optional unused bytes."""
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        (
            b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R "
            b"/Resources << /Font << /F1 5 0 R >> >> >>"
        ),
        stream(content, compress=compress),
        FONT,
    ]
    if padding:
        objects.append(stream(b"x" * padding, compress=False))
    return build(objects)


def text_page(text: str, padding: int = 0) -> bytes:
    return one_page(b"BT /F1 12 Tf 50 700 Td (" + text.encode() + b") Tj ET", padding)


def sized(total: int) -> bytes:
    """A valid one-page text PDF of exactly `total` bytes."""
    padding = total - len(text_page("Sized file.", padding=1))
    for _ in range(5):
        pdf = text_page("Sized file.", padding=padding)
        if len(pdf) == total:
            return pdf
        padding += total - len(pdf)
    raise AssertionError("could not build a file of that size")


def long_text(characters: int) -> bytes:
    """A small file whose extracted text is exactly `characters` long."""
    count = characters // 100
    # Each line break becomes one space, so 99 letters make 100 characters.
    lines = [b"(%s) Tj 0 -1 Td" % (b"a" * 99)] * (count - 1)
    lines.append(b"(%s) Tj" % (b"a" * (100 + characters % 100)))
    return one_page(b"BT /F1 1 Tf 0 700 Td\n" + b"\n".join(lines) + b"\nET")


def repeated_forms(levels: int, pages: int = 1, repeat: int = 10) -> bytes:
    """A tiny file that makes text extraction do a lot of work on every page.

    Each form draws the one below it `repeat` times.
    """
    first_form = 4  # objects 1 to 3 are the catalog, the page list and the content
    font = first_form + levels
    page_start = font + 1
    kids = b" ".join(b"%d 0 R" % (page_start + number) for number in range(pages))
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [%s] /Count %d >>" % (kids, pages),
        stream(b"/X Do"),
    ]
    form = b" /Type /XObject /Subtype /Form /BBox [0 0 612 792] /Resources << %s >>"
    objects.append(stream(b"BT /F1 1 Tf (a) Tj ET", form % (b"/Font << /F1 %d 0 R >>" % font)))
    for level in range(1, levels):
        resources = b"/XObject << /X %d 0 R >>" % (first_form + level - 1)
        objects.append(stream(b"/X Do\n" * repeat, form % resources))
    objects.append(FONT)
    page = (
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 3 0 R "
        b"/Resources << /XObject << /X %d 0 R >> >> >>" % (first_form + levels - 1)
    )
    objects.extend([page] * pages)
    return build(objects)


def image_only() -> bytes:
    """A page that is only a picture, like a scan."""
    image = stream(
        b"\x80" * 100,
        b" /Type /XObject /Subtype /Image /Width 10 /Height 10"
        b" /ColorSpace /DeviceGray /BitsPerComponent 8",
    )
    return build(
        [
            b"<< /Type /Catalog /Pages 2 0 R >>",
            b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
            (
                b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R "
                b"/Resources << /XObject << /Im 5 0 R >> >> >>"
            ),
            stream(b"q 612 0 0 792 0 0 cm /Im Do Q"),
            image,
        ]
    )
