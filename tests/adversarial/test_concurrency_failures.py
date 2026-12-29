"""Many requests at once, a database that fails, and a server that dies mid-request."""

import os
import socket
import threading
import time
from concurrent.futures import ThreadPoolExecutor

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
    uid,
)
from sqlalchemy.engine import make_url


def client_for(server, token, timeout: float = 60) -> httpx.Client:
    return httpx.Client(
        base_url=server.url, headers={"Authorization": f"Bearer {token}"}, timeout=timeout
    )


def together(count: int, send) -> list[int]:
    with ThreadPoolExecutor(count) as pool:
        return sorted(pool.map(lambda _: send().status_code, range(count)))


# --- the same request many times at once --------------------------------------


def test_twenty_identical_claimants_give_one_201(api):
    body = {"id": uid("C"), "name": "Asha"}
    codes = together(20, lambda: api.post("/claimants", json=body))
    assert codes == [201] + [409] * 19


def test_twenty_identical_policies_give_one_201(api, db):
    form = policy_form(new_claimant(api)["id"])
    content = make_pdf(*["A long clause. " * 5] * 20)
    codes = together(20, lambda: api.post("/policies", data=form, files=pdf_file(content)))
    assert codes == [201] + [409] * 19
    assert len(db("SELECT 1 FROM documents WHERE policy_id = :i", i=form["id"])) == 1
    assert api.get("/health").status_code == 200


def test_twenty_identical_claims_give_one_201(api, db):
    form = claim_form(new_policy(api))
    codes = together(20, lambda: api.post("/claims", data=form, files=claim_files()))
    assert codes == [201] + [409] * 19
    assert len(db("SELECT 1 FROM documents WHERE claim_id = :i", i=form["id"])) == 1


def test_a_hundred_different_claims_at_once_all_succeed(api):
    policy = new_policy(api)
    codes = together(
        100, lambda: api.post("/claims", data=claim_form(policy), files=claim_files())
    )
    assert codes == [201] * 100


def test_slow_uploads_do_not_block_other_requests(server, token):
    """15 small slow PDFs: each request holds a database connection while it parses."""
    slow = pdfs.repeated_forms(levels=5, pages=20)
    with client_for(server, token) as client:
        holder = new_claimant(client)["id"]

        def upload():
            try:
                with client_for(server, token, timeout=60) as other:
                    other.post("/policies", data=policy_form(holder), files=pdf_file(slow))
            except httpx.HTTPError:
                pass

        for _ in range(15):
            threading.Thread(target=upload, daemon=True).start()
        time.sleep(5)
        try:
            response = client.post("/claimants", json={"id": uid("C"), "name": "x"}, timeout=10)
        except httpx.ReadTimeout:
            pytest.fail("a simple request got no answer for 10 s while 15 uploads were parsing")
        assert response.status_code == 201


# --- the database fails --------------------------------------------------------


class Proxy:
    """Sits between the server and Postgres so the connection can be broken."""

    def __init__(self) -> None:
        target = make_url(os.environ["DATABASE_URL"])
        self.target = (target.host, target.port)
        self.mode = "forward"  # or "silent": accept, then never answer
        self.cut_on: bytes | None = None  # cut instead of passing on data that holds this
        self.sockets: list[socket.socket] = []
        self.listener = socket.socket()
        self.listener.bind(("127.0.0.1", 0))
        self.listener.listen(100)
        self.port = self.listener.getsockname()[1]
        # no encryption, so that cut_on can read what the server sends
        url = target.set(port=self.port).update_query_dict({"sslmode": "disable"})
        self.url = url.render_as_string(hide_password=False)
        threading.Thread(target=self._accept, daemon=True).start()

    def _accept(self) -> None:
        while True:
            try:
                client, _ = self.listener.accept()
            except OSError:
                return
            self.sockets.append(client)
            if self.mode == "silent":
                continue
            upstream = socket.create_connection(self.target)
            self.sockets.append(upstream)
            for source, sink in ((client, upstream), (upstream, client)):
                threading.Thread(target=self._pipe, args=(source, sink), daemon=True).start()

    def _pipe(self, source: socket.socket, sink: socket.socket) -> None:
        try:
            while data := source.recv(65536):
                if self.cut_on and self.cut_on in data:
                    self.cut_on = None
                    self.cut()
                    return
                if self.mode == "forward":
                    sink.sendall(data)
        except OSError:
            pass

    def cut(self) -> None:
        for sock in self.sockets:
            try:
                sock.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
            sock.close()
        self.sockets.clear()

    def close(self) -> None:
        self.cut()
        self.listener.close()


@pytest.fixture
def proxy():
    proxy = Proxy()
    yield proxy
    proxy.close()


def test_database_down_gives_a_clear_error(start_server, token):
    url = make_url(os.environ["DATABASE_URL"]).set(port=1).render_as_string(hide_password=False)
    server = start_server(DATABASE_URL=url)
    with client_for(server, token, timeout=30) as client:
        response = client.post("/claimants", json={"id": uid("C"), "name": "x"})
    assert response.status_code == 503, f"{response.status_code}: {response.text[:100]}"


def test_database_that_never_answers_does_not_hang_requests(start_server, token, proxy):
    proxy.mode = "silent"
    server = start_server(DATABASE_URL=proxy.url)
    with client_for(server, token, timeout=20) as client:
        try:
            response = client.post("/claimants", json={"id": uid("C"), "name": "x"})
        except httpx.ReadTimeout:
            pytest.fail("no answer after 20 s: there is no database timeout")
    assert response.status_code >= 500


def test_server_recovers_after_the_connection_drops(start_server, token, proxy):
    server = start_server(DATABASE_URL=proxy.url)
    with client_for(server, token) as client:
        new_claimant(client)
        time.sleep(1)  # let the first request finish closing its session
        proxy.cut()
        time.sleep(1)
        try:
            response = client.post("/claimants", json={"id": uid("C"), "name": "x"})
        except httpx.HTTPError as error:
            time.sleep(1)
            pytest.fail(
                f"{type(error).__name__}; server exit code {server.process.poll()}; "
                f"log tail: {server.log()[-2000:]}"
            )
        assert response.status_code == 201, response.text[:200]


def test_connection_lost_during_an_upload_stores_nothing(start_server, token, proxy, db):
    """The connection drops with every row but the last page's chunk sent, none committed.

    Files are parsed without using the database, so the cut waits for the write.
    """
    server = start_server(DATABASE_URL=proxy.url)
    with client_for(server, token) as client:
        form = policy_form(new_claimant(client)["id"])
        proxy.cut_on = b"SECOND-PAGE"  # two pages, so there is more than one chunk
        content = make_pdf("A clause.", "SECOND-PAGE")
        response = client.post("/policies", data=form, files=pdf_file(content))
    assert proxy.cut_on is None, "the connection was never cut: page two was never written"
    assert response.status_code >= 500, response.text[:200]
    assert not db("SELECT 1 FROM policies WHERE id = :i", i=form["id"])
    assert not db("SELECT 1 FROM documents WHERE policy_id = :i", i=form["id"])


def test_server_killed_during_an_upload_stores_nothing(server, token, db):
    with client_for(server, token) as client:
        form = claim_form(new_policy(client))
        slow = pdfs.repeated_forms(levels=5, pages=3)
        timer = threading.Timer(3, server.process.kill)
        timer.start()
        with pytest.raises(httpx.HTTPError):
            client.post("/claims", data=form, files=claim_files(make_pdf("first"), slow))
    time.sleep(2)
    assert not db("SELECT 1 FROM claims WHERE id = :i", i=form["id"])
    assert not db("SELECT 1 FROM documents WHERE claim_id = :i", i=form["id"])


# --- missing settings -----------------------------------------------------------


def test_no_api_token_configured_never_lets_a_request_in(start_server):
    server = start_server(API_BEARER_TOKEN="")
    response = httpx.post(
        server.url + "/claimants", json={}, headers={"Authorization": "Bearer anything"}
    )
    assert response.status_code in (401, 500)


def test_no_database_url_fails_at_start_with_a_clear_message(start_server):
    with pytest.raises(RuntimeError, match="DATABASE_URL environment variable is not set"):
        start_server(DATABASE_URL="")
