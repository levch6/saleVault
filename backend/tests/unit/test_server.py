import os
import subprocess
import sys
import threading
from collections.abc import Iterator
from pathlib import Path

import pytest
from typer.testing import CliRunner

from salevault import server
from salevault.cli import app
from salevault.config import get_settings
from salevault.db.engine import create_db_engine, make_session_factory, sqlite_url
from salevault.db.migrate import upgrade
from salevault.db.runs import RunRepository, process_start
from tests.fakes import FAKE_SITE

PORT = 18765


@pytest.fixture
def data_dir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Path]:
    monkeypatch.setenv("SALEVAULT_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("SALEVAULT_PORT", str(PORT))
    monkeypatch.setattr("salevault.cli.port_in_use", lambda _port: False)
    get_settings.cache_clear()
    yield tmp_path
    get_settings.cache_clear()


@pytest.fixture
def old_server(data_dir: Path) -> Iterator[subprocess.Popen[bytes]]:
    """A process that the data folder names as its server."""
    code = "import time; time.sleep(60)"
    with subprocess.Popen([sys.executable, "-c", code]) as process:  # noqa: S603
        note(data_dir, process.pid, process_start(process.pid))
        yield process
        process.kill()


def note(data_dir: Path, pid: int, start: int | None) -> None:
    text = f'{{"pid": {pid}, "start": {"null" if start is None else start}}}'
    (data_dir / f"server-{PORT}.json").write_text(text)


def stop() -> int:
    return CliRunner().invoke(app, ["stop"]).exit_code


def test_a_running_server_is_known_until_it_ends(data_dir: Path) -> None:
    with server.registered(data_dir, PORT):
        assert server.running_server(data_dir, PORT) == os.getpid()
        assert server.running_server(data_dir, PORT + 1) is None
    assert server.running_server(data_dir, PORT) is None
    assert list(data_dir.iterdir()) == []


def test_a_second_server_does_not_take_over_the_note(
    data_dir: Path, old_server: subprocess.Popen[bytes]
) -> None:
    with server.registered(data_dir, PORT):
        pass

    assert server.running_server(data_dir, PORT) == old_server.pid


def test_stop_ends_the_old_server(data_dir: Path, old_server: subprocess.Popen[bytes]) -> None:
    # The test is its parent: reap it, or it stays around as a zombie with the same start time.
    threading.Thread(target=old_server.wait, daemon=True).start()

    assert stop() == 0
    assert old_server.wait(5) != 0
    assert server.running_server(data_dir, PORT) is None
    assert stop() == 0, "nothing to stop is fine"


def test_stop_leaves_the_server_alone_while_a_scrape_runs(
    data_dir: Path, old_server: subprocess.Popen[bytes]
) -> None:
    engine = create_db_engine(sqlite_url(data_dir / "salevault.db"))
    upgrade(engine)
    runs = RunRepository(make_session_factory(engine, write=True))
    run_id = runs.start(FAKE_SITE, trigger="ui")

    assert stop() == 3
    assert old_server.poll() is None

    runs.finish(run_id, "success")
    engine.dispose()
    assert not server.scrape_is_running(data_dir / "salevault.db")


@pytest.mark.parametrize("start", [None, 1])
def test_another_process_with_the_same_pid_is_never_stopped(
    data_dir: Path, old_server: subprocess.Popen[bytes], start: int | None
) -> None:
    note(data_dir, old_server.pid, start)

    assert stop() == 0
    assert old_server.poll() is None


def test_a_port_of_another_program_is_reported(
    data_dir: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("salevault.cli.port_in_use", lambda _port: True)

    result = CliRunner().invoke(app, ["stop"])

    assert result.exit_code == 1
    assert "used by another program" in " ".join(result.output.split())
