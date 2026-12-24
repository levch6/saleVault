"""One app server per port: `serve` leaves a note about its process, `stop` ends that process.

Without this, starting the app again next to a forgotten server built a new UI under the old API.
"""

import json
import os
import signal
import socket
import time
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from sqlalchemy import inspect, select

from salevault.db.engine import create_db_engine, sqlite_url
from salevault.db.models import ScrapeRun
from salevault.db.runs import process_start, same_process

STOP_TIMEOUT_S = 15.0


def _note(data_dir: Path, port: int) -> Path:
    return data_dir / f"server-{port}.json"


@contextmanager
def registered(data_dir: Path, port: int) -> Iterator[None]:
    """While the server runs, a file in the data folder names its process."""
    note = _note(data_dir, port)
    data_dir.mkdir(parents=True, exist_ok=True)
    pid = os.getpid()
    if running_server(data_dir, port) is None:  # else the port is taken and this start fails
        note.write_text(json.dumps({"pid": pid, "start": process_start(pid)}))
    try:
        yield
    finally:
        if running_server(data_dir, port) == pid:
            note.unlink(missing_ok=True)


def running_server(data_dir: Path, port: int) -> int | None:
    """The pid of the app server of this data folder on `port`, if it is still alive."""
    try:
        note = json.loads(_note(data_dir, port).read_text())
        pid, start = int(note["pid"]), int(note["start"])
    except OSError, ValueError, KeyError, TypeError:
        return None  # no note, or not one that identifies a process for certain
    return pid if same_process(pid, start) else None


def stop_server(pid: int, *, timeout_s: float = STOP_TIMEOUT_S) -> bool:
    """Ask the server to end and wait for it; False if it is still there after `timeout_s`."""
    start = process_start(pid)
    try:
        os.kill(pid, signal.SIGTERM)
    except ProcessLookupError:
        return True
    deadline = time.monotonic() + timeout_s
    while start is not None and process_start(pid) == start:
        if time.monotonic() > deadline:
            return False
        time.sleep(0.1)
    return True


def port_in_use(port: int) -> bool:
    with socket.socket() as probe:
        probe.settimeout(1)
        return probe.connect_ex(("127.0.0.1", port)) == 0


def scrape_is_running(db_path: Path) -> bool:
    """Reads the database as it is: migrations wait until the new server starts."""
    if not db_path.is_file():
        return False
    engine = create_db_engine(sqlite_url(db_path))
    try:
        with engine.connect() as connection:
            if not inspect(connection).has_table(ScrapeRun.__tablename__):
                return False
            rows = connection.execute(
                select(ScrapeRun.pid, ScrapeRun.pid_start).where(ScrapeRun.status == "running")
            ).all()
    finally:
        engine.dispose()
    return any(pid is not None and same_process(pid, start) for pid, start in rows)
