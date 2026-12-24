"""`python -m demo`: serve the demo until Ctrl+C. Its data lives in a temporary folder."""

import argparse
import contextlib
import os
import signal
import sys
import tempfile
import time
from pathlib import Path

import uvicorn

from demo.app import create_demo_app
from demo.catalog import build
from salevault.api.launcher import RunLauncher, RunNotRunningError
from salevault.config import Settings
from salevault.db.engine import create_db_engine, make_session_factory, sqlite_url
from salevault.db.runs import RunRepository
from salevault.scraper.sites.registry import SITES


def _stop_runs(data_dir: Path) -> None:
    """Pretended runs outlive the server, like real ones: end them before their data goes."""
    engine = create_db_engine(sqlite_url(data_dir / "salevault.db"))
    repo = RunRepository(make_session_factory(engine, write=True))
    launcher = RunLauncher(repo, data_dir=data_dir)
    for run in filter(None, map(repo.active_run, SITES)):
        with contextlib.suppress(RunNotRunningError):
            launcher.cancel(run.id)
    deadline = time.monotonic() + 5
    while any(map(repo.active_run, SITES)) and time.monotonic() < deadline:
        time.sleep(0.1)
    engine.dispose()


def main() -> None:
    # Without a handler SIGTERM ends the process at once and the folder stays behind.
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(128 + signal.SIGTERM))
    parser = argparse.ArgumentParser(prog="python -m demo", description=__doc__)
    parser.add_argument("--port", type=int, default=8000)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(
        prefix="salevault-demo-", ignore_cleanup_errors=True
    ) as folder:
        os.environ["SALEVAULT_DATA_DIR"] = folder
        settings = Settings(data_dir=Path(folder), port=args.port)
        if not (settings.frontend_dist / "index.html").is_file():
            raise SystemExit("The UI is not built yet: run `just build` first.")
        print("Preparing the demo catalog ...")
        build(settings.data_dir)
        print(f"Demo: http://localhost:{args.port} (invented items, nothing is saved)")
        try:
            uvicorn.run(
                create_demo_app(settings), host="127.0.0.1", port=args.port, log_level="warning"
            )
        finally:
            _stop_runs(settings.data_dir)


if __name__ == "__main__":
    main()
