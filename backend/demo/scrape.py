"""What "Refresh" starts in the demo: a run with real progress, cancel and resume, but its pages
come from `demo.catalog` instead of a shop."""

import argparse
import signal
import sys
import time

from demo.catalog import RUN_DAYS, Staging
from salevault.config import get_settings
from salevault.db.engine import create_db_engine, make_session_factory, session_scope, sqlite_url
from salevault.db.finalize import finalize_run
from salevault.db.runs import RunRepository, mark_finished
from salevault.scraper.sites.registry import SITES

PAGE_SECONDS = 0.7


def main() -> int:
    parser = argparse.ArgumentParser(description="A pretended run of the demo.")
    parser.add_argument("site", choices=sorted(SITES))
    parser.add_argument("--resume", action="store_true")
    args = parser.parse_args()

    def cancel(*_: object) -> None:
        raise KeyboardInterrupt

    signal.signal(signal.SIGTERM, cancel)
    engine = create_db_engine(sqlite_url(get_settings().db_path))
    factory = make_session_factory(engine, write=True)
    repo = RunRepository(factory)
    site = SITES[args.site].site_info
    done: set[int] = set()
    if args.resume:
        run_id, state = repo.resume(site, trigger="ui", with_items=False)
        done = {number for _, number in state.done_pages}
    else:
        run_id = repo.start(site, trigger="ui")
    try:
        staging = Staging(factory, run_id, args.site, len(RUN_DAYS))
        for page in staging.pages:
            if page[1] not in done:
                time.sleep(PAGE_SECONDS)
                staging.write(page)
        with session_scope(factory) as session:
            stats = finalize_run(session, run_id, deactivate=True)
            mark_finished(session, run_id, "success", stats=stats.to_json())
    except KeyboardInterrupt:
        repo.finish(run_id, "cancelled")
        return 130
    finally:
        engine.dispose()
    return 0


if __name__ == "__main__":
    sys.exit(main())
