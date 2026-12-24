"""A persisted scrape run: lock, stage pages, finalize into the catalog, record the outcome."""

import asyncio
import logging
import random
from collections.abc import Callable
from contextlib import AbstractAsyncContextManager
from dataclasses import dataclass
from pathlib import Path

from sqlalchemy.orm import Session, sessionmaker

from salevault.db.engine import analyze, session_scope
from salevault.db.finalize import RunStats, finalize_run
from salevault.db.maintenance import compact_if_bloated
from salevault.db.runs import DbRunSink, RunRepository, mark_finished
from salevault.scraper.base import SiteAdapter, SiteInfo
from salevault.scraper.errors import ScrapeError
from salevault.scraper.runner import (
    ProgressListener,
    RawSink,
    RunOptions,
    ScrapeResult,
    ScrapeRunner,
    Sleep,
)

log = logging.getLogger(__name__)

SHRINK_RATIO = 0.5
"""A complete run with fewer items than this share of the previous one removes nothing yet."""
SHRINK_MIN_ITEMS = 100
"""Small catalogs fluctuate; the check starts at this size."""


@dataclass(frozen=True, slots=True)
class RunOutcome:
    run_id: int
    status: str
    result: ScrapeResult
    stats: RunStats
    note: str | None = None
    """Why a complete run was not taken as `success`."""


AdapterOpener = Callable[[], AbstractAsyncContextManager[SiteAdapter]]
"""Opens the adapter (and its browser) only after the run lock is taken."""


async def execute_run(
    open_adapter: AdapterOpener,
    site: SiteInfo,
    factory: sessionmaker[Session],
    *,
    options: RunOptions | None = None,
    trigger: str = "cli",
    resume: bool = False,
    progress: ProgressListener | None = None,
    raw_sink: RawSink | None = None,
    sleep: Sleep = asyncio.sleep,
    rng: random.Random | None = None,
) -> RunOutcome:
    """Run (or resume) a scrape and merge it into the catalog.

    Status: `success` (complete, may deactivate items), `partial` (finished but incomplete, or
    suspiciously small: merged, nothing deactivated), `failed` / `cancelled` (staging kept for
    `--resume`).
    """
    repo = RunRepository(factory)
    if resume:
        keep_items = options.keep_items if options is not None else True
        run_id, state = repo.resume(site, trigger=trigger, with_items=keep_items)
        log.info("Resuming run #%d of %s", run_id, site.code)
    else:
        run_id, state = repo.start(site, trigger=trigger), None
        log.info("Started run #%d of %s", run_id, site.code)

    try:
        async with open_adapter() as adapter:
            runner = ScrapeRunner(
                adapter,
                options,
                progress=progress,
                sink=DbRunSink(factory, run_id),
                raw_sink=raw_sink,
                sleep=sleep,
                rng=rng,
            )
            result = await runner.run(state)
        status = "success" if result.complete else "partial"
        shrunk_from = _shrunk_from(repo, run_id, result) if result.complete else None
        note = None
        if shrunk_from is not None:
            status = "partial"
            note = (
                f"Only {result.item_count:,} items, {shrunk_from:,} in the last full run: "
                "nothing removed until another run confirms it"
            )
            log.warning("%s: %s", site.code, note)
        duration = (result.finished_at - result.started_at).total_seconds()
        # The merge and the outcome commit together: the catalog never shows a merged run that
        # is still `running`, and a crash right after the merge cannot leave it half-recorded.
        with session_scope(factory) as session:
            stats = finalize_run(session, run_id, deactivate=status == "success")
            mark_finished(
                session,
                run_id,
                status,
                error=note,
                stats=stats.to_json()
                | {
                    "expected": result.expected_total,
                    "coverage": round(result.completeness, 4),
                    "requests": result.requests,
                    "retries": result.retries,
                    "invalid_items": result.invalid_items,
                    "duration_s": round(duration, 1),
                }
                | ({"shrunk_from": shrunk_from} if shrunk_from is not None else {}),
            )
    except asyncio.CancelledError:
        _record_failure(repo, run_id, "cancelled", "Cancelled")
        raise
    except ScrapeError as exc:
        _record_failure(repo, run_id, "failed", str(exc))
        raise
    except Exception as exc:
        _record_failure(repo, run_id, "failed", f"{type(exc).__name__}: {exc}")
        raise

    try:
        analyze(factory)
        database = _database_path(factory)
        if database is not None:
            compact_if_bloated(database)
    except Exception as exc:  # housekeeping is an optimization, never a reason to fail a run
        log.warning("Housekeeping after run #%d failed: %s", run_id, exc)
    return RunOutcome(run_id=run_id, status=status, result=result, stats=stats, note=note)


def _shrunk_from(repo: RunRepository, run_id: int, result: ScrapeResult) -> int | None:
    """The size of the previous run if this one saw so much less that the shop's listing is more
    likely broken than sold out. The next run is compared with this one, so a real drop only
    needs a second run to confirm it."""
    previous = repo.previous_size(run_id)
    if previous is None or previous < SHRINK_MIN_ITEMS:
        return None
    return previous if result.item_count < previous * SHRINK_RATIO else None


def _record_failure(repo: RunRepository, run_id: int, status: str, error: str) -> None:
    """Record why a run ended; never let a failure to record hide the original error."""
    try:
        repo.finish(run_id, status, error=error)
    except Exception:
        log.exception("Could not record run #%d as %s; it will be reaped as failed", run_id, status)


def _database_path(factory: sessionmaker[Session]) -> Path | None:
    with factory() as session:
        database = session.get_bind().engine.url.database
    return Path(database) if database and database != ":memory:" else None
