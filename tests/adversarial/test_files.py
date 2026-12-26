"""Attacks with files: broken, encrypted, scanned, empty, huge, not PDFs, odd names."""

import base64
import time
from pathlib import Path

import httpx
import pdfs
import pytest
from conftest import (
    claim_files,
    claim_form,
    make_pdf,
    new_claimant,
    new_policy,
    pdf_file,
    policy_form,
)

FIXTURES = Path(__file__).parent / "fixtures"
MB = 1024 * 1024


def send_policy(api, content: bytes, name: str = "policy.pdf"):
    form = policy_form(new_claimant(api)["id"])
    return form, api.post("/policies", data=form, files=pdf_file(content, name))


def assert_refused_and_nothing_stored(api, db, content: bytes, status: int = 400):
    form, response = send_policy(api, content)
    assert response.status_code == status, f"{response.status_code}: {response.text[:300]}"
    assert not db("SELECT 1 FROM policies WHERE id = :i", i=form["id"])


@pytest.mark.parametrize(
    "content",
    [
        b"",
        b"This is a text file.",
        b"\x89PNG\r\n\x1a\n" + b"\x00" * 100,
        b"PK\x03\x04" + b"\x00" * 100,
        b"%PDF-1.7\n",
        make_pdf()[:120],
        bytes(range(256)) * 200,
    ],
    ids=["empty", "text", "png", "zip", "header-only", "truncated", "random-bytes"],
)
def test_broken_or_non_pdf_is_refused(api, db, content):
    assert_refused_and_nothing_stored(api, db, content)


def test_password_protected_pdf_is_refused(api, db):
    assert_refused_and_nothing_stored(api, db, make_pdf("Secret", encrypt="open-me"))


def test_owner_only_rc4_pdf_opens_without_a_password(api):
    from reportlab.lib.pdfencrypt import StandardEncryption

    locked = StandardEncryption("", ownerPassword="owner", canPrint=1)
    _, response = send_policy(api, make_pdf("Protected against editing.", encrypt=locked))
    assert response.status_code == 201, response.text[:300]


def test_owner_only_aes_pdf_opens_without_a_password(api):
    """Many real insurer PDFs look like this: AES, readable by anyone."""
    content = base64.b64decode((FIXTURES / "aes_owner_only.pdf.b64").read_text())
    _, response = send_policy(api, content)
    assert response.status_code == 201, response.text[:300]


def test_scanned_only_pdf_is_refused(api, db):
    assert_refused_and_nothing_stored(api, db, pdfs.image_only())


def test_blank_pdf_is_refused(api, db):
    assert_refused_and_nothing_stored(api, db, make_pdf(""))


def test_partly_scanned_pdf_is_reported(api):
    _, response = send_policy(api, make_pdf("Page one has text.", ""))
    assert response.status_code == 201
    assert response.json()["document"]["missing_pages"] == 1


def test_nul_and_broken_characters_inside_a_pdf_do_not_crash(api):
    _, response = send_policy(api, pdfs.text_page(r"A\000B and more"))
    assert response.status_code == 201, response.text[:300]


# --- size limits at their exact edges ----------------------------------------


@pytest.mark.parametrize(("size", "status"), [(10 * MB, 201), (10 * MB + 1, 413)])
def test_byte_limit_edge(api, size, status):
    _, response = send_policy(api, pdfs.sized(size))
    assert response.status_code == status, response.text[:300]


@pytest.mark.parametrize(("pages", "status"), [(100, 201), (101, 400)])
def test_page_limit_edge(api, pages, status):
    _, response = send_policy(api, make_pdf(*[f"Page {n}" for n in range(pages)]))
    assert response.status_code == status, response.text[:300]


@pytest.mark.parametrize(("characters", "status"), [(500_000, 201), (500_001, 400)])
def test_character_limit_edge(api, characters, status):
    _, response = send_policy(api, pdfs.long_text(characters))
    assert response.status_code == status, response.text[:300]


def test_claim_with_very_many_files_is_refused(api):
    form = claim_form(new_policy(api))
    one = make_pdf("Claim form.")
    response = api.post("/claims", data=form, files=claim_files(*[one] * 500), timeout=300)
    assert response.status_code != 201, f"500 files accepted in one claim ({response.status_code})"


def test_tiny_slow_pdf_does_not_tie_up_the_server(server, token):
    """About 20 KB on disk. It should be answered (accepted or refused) quickly."""
    content = pdfs.repeated_forms(levels=5, pages=20)
    assert len(content) < 20_000
    with httpx.Client(base_url=server.url, headers={"Authorization": f"Bearer {token}"}) as client:
        form = policy_form(new_claimant(client)["id"])
        started = time.perf_counter()
        try:
            client.post("/policies", data=form, files=pdf_file(content), timeout=20)
        except httpx.ReadTimeout:
            pytest.fail(f"{len(content)} byte PDF: no answer after 20 s")
        assert time.perf_counter() - started < 20


# --- filenames ---------------------------------------------------------------


@pytest.mark.parametrize(
    "name",
    [
        "../../../etc/passwd.pdf",
        "..\\..\\Windows\\win.ini.pdf",
        "C:\\Users\\someone\\secret.pdf",
        "/etc/shadow",
    ],
    ids=["unix-traversal", "windows-traversal", "windows-absolute", "unix-absolute"],
)
def test_only_the_base_filename_is_kept(api, db, name):
    form, response = send_policy(api, make_pdf(), name)
    assert response.status_code == 201, response.text[:300]
    stored = db("SELECT filename FROM documents WHERE policy_id = :i", i=form["id"])[0][0]
    assert "/" not in stored and "\\" not in stored, f"stored as {stored!r}"


def test_very_long_filename_is_cut_or_refused(api, db):
    form, response = send_policy(api, make_pdf(), "a" * 5_000 + ".pdf")
    if response.status_code == 201:
        stored = db("SELECT filename FROM documents WHERE policy_id = :i", i=form["id"])[0][0]
        assert len(stored) <= 255, f"stored a {len(stored)} character filename"
    else:
        assert 400 <= response.status_code < 500


@pytest.mark.parametrize(
    "name", ["दावा-फ़ॉर्म.pdf", "<script>alert(1)</script>.pdf", "'; DROP TABLE documents;--.pdf"]
)
def test_unusual_filename_is_handled_safely(api, db, name):
    form, response = send_policy(api, make_pdf(), name)
    assert response.status_code == 201, response.text[:300]
    stored = db("SELECT filename FROM documents WHERE policy_id = :i", i=form["id"])[0][0]
    assert stored == name


def test_nul_in_filename_is_not_a_crash(server, token):
    with httpx.Client(base_url=server.url, headers={"Authorization": f"Bearer {token}"}) as client:
        form = policy_form(new_claimant(client)["id"])
        boundary = "qa-boundary"
        parts = [
            f'--{boundary}\r\nContent-Disposition: form-data; name="{key}"\r\n\r\n{value}\r\n'.encode()
            for key, value in form.items()
        ]
        parts.append(
            f'--{boundary}\r\nContent-Disposition: form-data; name="file"; '
            f'filename="a\x00b.pdf"\r\nContent-Type: application/pdf\r\n\r\n'.encode()
            + make_pdf()
            + f"\r\n--{boundary}--\r\n".encode()
        )
        response = client.post(
            "/policies",
            content=b"".join(parts),
            headers={"Content-Type": f"multipart/form-data; boundary={boundary}"},
        )
        assert response.status_code < 500, response.status_code
