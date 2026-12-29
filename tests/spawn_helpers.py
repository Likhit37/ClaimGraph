"""Lightweight spawn targets so Windows child processes skip importing heavy test modules."""

import multiprocessing
import time
from multiprocessing.connection import Connection

from app.retrieval import pdf as pdf_mod


def _delayed_pool_worker_main(conn: Connection, guard_conn: Connection) -> None:
    time.sleep(1.5)
    pdf_mod._pdf_pool_worker_main(conn, guard_conn)


def _fake_parent_spawning_child(pid_conn: Connection) -> None:
    ctx = multiprocessing.get_context("spawn")
    conn, child_conn = ctx.Pipe(duplex=True)
    guard_child, guard_parent = ctx.Pipe(duplex=False)
    child = ctx.Process(
        target=pdf_mod._pdf_pool_worker_main,
        args=(child_conn, guard_child),
        daemon=False,
    )
    child.start()
    pid_conn.send(child.pid)
    # Keep pipes open until this parent process is forcibly killed.
    assert conn is not None and guard_parent is not None
    time.sleep(30.0)
