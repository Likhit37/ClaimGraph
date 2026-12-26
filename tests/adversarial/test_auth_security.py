"""Login, injection and secrets in logs."""

import socket
import time
from urllib.parse import urlsplit

import httpx
import pytest
from conftest import claim_form, make_pdf, new_claimant, new_policy, uid

ROUTES = ["/claimants", "/policies", "/claims"]


@pytest.mark.parametrize("path", ROUTES)
@pytest.mark.parametrize(
    "header",
    [None, "Bearer wrong", "Bearer", "Basic dXNlcjpwYXNz", "Token qa", "wrong"],
    ids=["none", "wrong", "scheme-only", "basic", "other-scheme", "bare"],
)
def test_bad_login_is_401(shared_server, path, header):
    headers = {} if header is None else {"Authorization": header}
    response = httpx.post(shared_server.url + path, headers=headers, json={})
    assert response.status_code == 401, f"{response.status_code}: {response.text[:200]}"


@pytest.mark.parametrize("path", ROUTES)
def test_token_with_non_english_letters_is_401_not_500(shared_server, path):
    headers = [(b"Authorization", "Bearer töken".encode("latin-1"))]
    response = httpx.post(shared_server.url + path, headers=headers, json={})
    assert response.status_code == 401, response.status_code


def test_prefix_of_the_token_is_401(shared_server, token):
    headers = {"Authorization": f"Bearer {token[:-1]}"}
    assert httpx.post(shared_server.url + "/claimants", headers=headers, json={}).status_code == 401


@pytest.mark.parametrize("path", ["/docs", "/openapi.json"])
def test_every_route_needs_a_token(shared_server, path):
    """SPEC.md section 8: all routes need a bearer token. /health is left out on purpose."""
    assert httpx.get(shared_server.url + path).status_code == 401


@pytest.mark.parametrize("path", ["/policies", "/claims"])
def test_upload_without_token_is_refused_before_the_body_is_read(shared_server, path):
    """Announce 100 MB, send 1 MB, and expect the 401 straight away."""
    address = urlsplit(shared_server.url)
    with socket.create_connection((address.hostname, address.port), timeout=8) as sock:
        sock.sendall(
            f"POST {path} HTTP/1.1\r\nHost: {address.netloc}\r\n"
            "Content-Type: multipart/form-data; boundary=qa\r\n"
            "Content-Length: 100000000\r\n\r\n".encode()
        )
        sock.sendall(
            b'--qa\r\nContent-Disposition: form-data; name="file"; filename="a.pdf"\r\n\r\n'
            + b"x" * 1_000_000
        )
        started = time.perf_counter()
        try:
            reply = sock.recv(100)
        except TimeoutError:
            pytest.fail("no answer after 8 s: the server waits for the whole upload first")
        assert b"401" in reply, reply
        assert time.perf_counter() - started < 8


# --- injection ---------------------------------------------------------------

INJECTIONS = [
    "'; DROP TABLE claimants; --",
    "' OR '1'='1",
    "x\"); DELETE FROM policies; --",
    "$(whoami) `id` {{7*7}} %s %(name)s",
    "MATCH (n) DETACH DELETE n //",
]


@pytest.mark.parametrize("payload", INJECTIONS)
def test_injection_text_is_stored_as_plain_text(api, db, payload):
    identifier = f"{payload}-{uid('x')}"
    new_claimant(api, id=identifier, name=payload, phone=payload)
    row = db("SELECT name, phone FROM claimants WHERE id = :i", i=identifier)[0]
    assert tuple(row) == (payload, payload)
    assert db("SELECT count(*) FROM claimants")[0][0] >= 1


def test_injection_in_form_fields_is_stored_as_plain_text(api, db):
    payload = "'; DROP TABLE claims; --"
    policy = new_policy(api, vehicle_reg=payload)
    assert db("SELECT vehicle_reg FROM policies WHERE id = :i", i=policy["id"])[0][0] == payload
    assert db("SELECT count(*) FROM claims")


# --- secrets and personal data in logs ---------------------------------------

PHONE = "00000-55667"
ACCOUNT = "TEST-ACCT-778899"


def test_token_and_database_password_are_not_logged(server, token):
    import os

    from sqlalchemy.engine import make_url

    password = make_url(os.environ["DATABASE_URL"]).password
    with httpx.Client(base_url=server.url, headers={"Authorization": f"Bearer {token}"}) as client:
        new_claimant(client)
        client.post("/claimants", json={"id": uid("C"), "name": "a\x00b"})  # causes an error
        client.post("/claimants", json={}, headers={"Authorization": "Bearer wrong-secret-123"})
    time.sleep(0.5)
    log = server.log()
    assert token not in log
    assert password not in log
    assert "wrong-secret-123" not in log


def test_phone_and_account_numbers_are_not_logged_when_a_save_fails(server, token):
    """SPEC.md section 10: mask phone and account numbers in traces."""
    with httpx.Client(base_url=server.url, headers={"Authorization": f"Bearer {token}"}) as client:
        client.post(
            "/claimants",
            json={"id": uid("C"), "name": "a\x00b", "phone": PHONE, "bank_account": ACCOUNT},
        )
    time.sleep(0.5)
    log = server.log()
    assert PHONE not in log, "phone number written to the server log"
    assert ACCOUNT not in log, "account number written to the server log"


def test_a_parse_error_does_not_echo_library_internals(api):
    response = api.post(
        "/claims",
        data=claim_form(new_policy(api)),
        files=[("files", ("a.pdf", make_pdf()[:60], "application/pdf"))],
    )
    assert response.status_code == 400, response.text[:200]
    assert "Traceback" not in response.text and "site-packages" not in response.text
