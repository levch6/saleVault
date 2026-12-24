"""Command line interface: `salevault ...` or `python -m salevault ...`."""

import asyncio
import json
import logging
import os
import signal
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager, nullcontext
from pathlib import Path
from typing import Annotated, cast

import typer
import uvicorn
from alembic.migration import MigrationContext
from rich.console import Console
from rich.logging import RichHandler
from rich.table import Table
from sqlalchemy import Engine, select
from sqlalchemy.orm import Session, sessionmaker

from salevault import __version__
from salevault.config import get_settings
from salevault.db.categorize import coverage, mark_categorized, recategorize, recompute_depths
from salevault.db.engine import create_db_engine, make_session_factory, session_scope, sqlite_url
from salevault.db.maintenance import backup, vacuum
from salevault.db.migrate import upgrade
from salevault.db.models import Site
from salevault.db.runs import NothingToResumeError, RunAlreadyRunningError, RunRepository
from salevault.scraper.base import SiteAdapter, SiteConfig, TransportMode
from salevault.scraper.errors import ScrapeError
from salevault.scraper.raw_archive import RawArchive
from salevault.scraper.report import (
    RichProgress,
    make_progress,
    render_run_outcome,
    render_runs,
    render_summary,
)
from salevault.scraper.runner import RunOptions, ScrapeResult, ScrapeRunner
from salevault.scraper.service import RunOutcome, execute_run
from salevault.scraper.sites.registry import SITES, get_config
from salevault.scraper.transports import open_adapter
from salevault.server import port_in_use, registered, running_server, scrape_is_running, stop_server

app = typer.Typer(help="saleVault: sale items sorted by discount.", no_args_is_help=True)
db_app = typer.Typer(help="Database maintenance.", no_args_is_help=True)
app.add_typer(db_app, name="db")
console = Console()


def _setup_logging(verbose: bool) -> None:
    logging.basicConfig(
        level=logging.DEBUG if verbose else logging.INFO,
        format="%(message)s",
        handlers=[RichHandler(console=console, show_path=False, rich_tracebacks=True)],
        force=True,
    )
    logging.getLogger("alembic").setLevel(logging.WARNING)


def _open_database(*, write: bool = False) -> tuple[Engine, sessionmaker[Session]]:
    """Open the local DB, applying pending migrations first."""
    engine = create_db_engine(sqlite_url(get_settings().db_path))
    upgrade(engine)
    return engine, make_session_factory(engine, write=write)


@app.command()
def scrape(
    site: Annotated[str, typer.Argument(help="Site code (e.g. prm) or 'all'.")],
    dry_run: Annotated[
        bool, typer.Option("--dry-run", help="Collect and summarize without saving to the DB.")
    ] = False,
    resume: Annotated[
        bool, typer.Option("--resume", help="Continue the last failed or cancelled run.")
    ] = False,
    headed: Annotated[
        bool | None,
        typer.Option(
            "--headed/--headless",
            help="Visible browser window (via WSLg) or headless. Default: per site config.",
            show_default=False,
        ),
    ] = None,
    transport: Annotated[
        str | None,
        typer.Option(
            help="auto (HTTP, browser if refused), browser or http. Default: per site config.",
            show_default=False,
        ),
    ] = None,
    max_pages: Annotated[
        int | None, typer.Option(min=1, help="Debug: at most N pages per segment.")
    ] = None,
    save_raw: Annotated[
        bool, typer.Option(help="Archive raw API responses under data/raw (last 2 runs).")
    ] = True,
    jsonl: Annotated[
        Path | None, typer.Option(help="Also write normalized items to this JSONL file.")
    ] = None,
    top: Annotated[int, typer.Option(min=0, help="How many top discounts to print.")] = 20,
    verbose: Annotated[bool, typer.Option("--verbose", "-v", help="Debug logging.")] = False,
    trigger: Annotated[str, typer.Option(hidden=True)] = "cli",
) -> None:
    """Scrape the sale section of a site and merge it into the local catalog."""
    codes = sorted(SITES) if site == "all" else [site]
    for code in codes:
        try:
            get_config(code)
        except KeyError as exc:
            raise typer.BadParameter(str(exc.args[0]), param_hint="SITE") from None
    if resume and dry_run:
        raise typer.BadParameter("--resume cannot be combined with --dry-run")
    if transport not in (None, "auto", "browser", "http"):
        raise typer.BadParameter("must be auto, browser or http", param_hint="--transport")

    _setup_logging(verbose)
    failed = False
    for code in codes:
        config = get_config(code)
        headless = config.headless if headed is None else not headed
        mode = cast(TransportMode, transport or config.transport)
        try:
            if dry_run:
                result = asyncio.run(
                    _dry_run(
                        code,
                        transport=mode,
                        headless=headless,
                        max_pages=max_pages,
                        save_raw=save_raw,
                    )
                )
                render_summary(console, result, top=top)
            else:
                outcome = asyncio.run(
                    _persisted_run(
                        code,
                        transport=mode,
                        headless=headless,
                        max_pages=max_pages,
                        save_raw=save_raw,
                        resume=resume,
                        trigger=trigger,
                        keep_items=jsonl is not None,
                    )
                )
                result = outcome.result
                render_summary(console, result, top=top)
                render_run_outcome(console, outcome)
        except (RunAlreadyRunningError, NothingToResumeError) as exc:
            console.print(f"[red]{code}: {exc}[/]")
            failed = True
            continue
        except ScrapeError as exc:
            console.print(f"[red]{code}: scrape failed: {exc}[/]")
            if not dry_run and _can_resume(code):
                console.print("Fetched pages are kept; continue with [bold]--resume[/].")
            failed = True
            continue
        except KeyboardInterrupt:
            console.print(f"[yellow]{code}: cancelled[/]" + _resume_hint(code, dry_run))
            raise typer.Exit(130) from None
        except asyncio.CancelledError:
            console.print(f"[yellow]{code}: terminated[/]" + _resume_hint(code, dry_run))
            raise typer.Exit(143) from None
        if jsonl is not None:
            _write_jsonl(jsonl, result)
            console.print(f"Items written to {jsonl}")
    if failed:
        raise typer.Exit(1)


def _can_resume(code: str) -> bool:
    """Did the run that just ended keep anything to continue with? (Not if it was refused, or
    found the catalog empty, before it had a plan.)"""
    engine, factory = _open_database()
    try:
        return RunRepository(factory).resumable(code) is not None
    finally:
        engine.dispose()


def _resume_hint(code: str, dry_run: bool) -> str:
    return "; continue with --resume" if not dry_run and _can_resume(code) else ""


def _cancel_on_sigterm() -> None:
    """SIGTERM (e.g. Cancel in the UI) cancels the run cleanly, like Ctrl+C."""
    task = asyncio.current_task()
    if task is not None:
        asyncio.get_running_loop().add_signal_handler(signal.SIGTERM, task.cancel)


def _run_options(
    config: SiteConfig, max_pages: int | None, *, keep_items: bool = True
) -> RunOptions:
    return RunOptions(
        concurrency=config.concurrency,
        delay_range_s=config.delay_range_s,
        segment_completeness=config.coverage.segment,
        total_completeness=config.coverage.total,
        max_pages_per_segment=max_pages,
        keep_items=keep_items,
    )


async def _dry_run(
    code: str, *, transport: TransportMode, headless: bool, max_pages: int | None, save_raw: bool
) -> ScrapeResult:
    settings = get_settings()
    config = get_config(code)
    archive = RawArchive(settings.raw_dir, code) if save_raw else None
    options = _run_options(config, max_pages)
    _cancel_on_sigterm()

    profile = settings.browser_profile_dir(code)
    async with open_adapter(
        code,
        transport=transport,
        headless=headless,
        profile_dir=profile,
        chromium_sandbox=settings.chromium_sandbox,
    ) as adapter:
        with make_progress(console) as progress:
            runner = ScrapeRunner(
                adapter,
                options,
                progress=RichProgress(progress, code),
                raw_sink=archive.save if archive else None,
            )
            result = await runner.run()

    _finish_archive(archive)
    return result


async def _persisted_run(
    code: str,
    *,
    transport: TransportMode,
    headless: bool,
    max_pages: int | None,
    save_raw: bool,
    resume: bool,
    trigger: str,
    keep_items: bool,
) -> RunOutcome:
    settings = get_settings()
    config = get_config(code)
    archive = RawArchive(settings.raw_dir, code) if save_raw else None
    options = _run_options(config, max_pages, keep_items=keep_items)
    _cancel_on_sigterm()

    @asynccontextmanager
    async def opener() -> AsyncIterator[SiteAdapter]:
        profile = settings.browser_profile_dir(code)
        async with open_adapter(
            code,
            transport=transport,
            headless=headless,
            profile_dir=profile,
            chromium_sandbox=settings.chromium_sandbox,
        ) as adapter:
            yield adapter

    engine, factory = _open_database(write=True)
    try:
        with make_progress(console) as progress:
            return await execute_run(
                opener,
                config.site_info,
                factory,
                options=options,
                trigger=trigger,
                resume=resume,
                progress=RichProgress(progress, code),
                raw_sink=archive.save if archive else None,
            )
    finally:
        engine.dispose()
        _finish_archive(archive)


def _finish_archive(archive: RawArchive | None) -> None:
    if archive is not None and archive.run_dir.is_dir():
        archive.prune()
        console.print(f"Raw responses archived in {archive.run_dir}")


def _write_jsonl(path: Path, result: ScrapeResult) -> None:
    if result.items is None:
        raise RuntimeError("Items were not kept in memory for this run")
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as fh:
        for item in result.items.values():
            row = item.model_dump(mode="json")
            row["gender_mask"] = int(result.genders.get(item.external_id, 0))
            fh.write(json.dumps(row, ensure_ascii=False) + "\n")


@app.command()
def runs(
    site: Annotated[str | None, typer.Option(help="Only runs of this site.")] = None,
    limit: Annotated[int, typer.Option(min=1, help="How many runs to show.")] = 20,
) -> None:
    """Show recent scrape runs."""
    engine, factory = _open_database()
    try:
        rows = RunRepository(factory).list_runs(site=site, limit=limit)
    finally:
        engine.dispose()
    render_runs(console, rows)


@db_app.command("backup")
def db_backup(
    keep: Annotated[int, typer.Option(min=1, help="How many backups to keep.")] = 5,
) -> None:
    """Copy the database to data/backups (consistent even while the app runs)."""
    settings = get_settings()
    target = backup(settings.db_path, settings.data_dir / "backups", keep=keep)
    console.print(f"Backup written to {target} ({target.stat().st_size / 1e6:.0f} MB)")


@db_app.command("vacuum")
def db_vacuum() -> None:
    """Shrink the database file (runs also do this when it has grown a lot)."""
    before, after = vacuum(get_settings().db_path)
    console.print(f"Database compacted: {before / 1e6:.0f} MB -> {after / 1e6:.0f} MB")


@db_app.command("upgrade")
def db_upgrade() -> None:
    """Apply pending migrations (scrapes do this automatically too)."""
    settings = get_settings()
    engine = create_db_engine(sqlite_url(settings.db_path))
    try:
        upgrade(engine)
        with engine.connect() as connection:
            revision = MigrationContext.configure(connection).get_current_revision()
    finally:
        engine.dispose()
    console.print(f"Database {settings.db_path} is at revision {revision}")


@db_app.command("recategorize")
def db_recategorize() -> None:
    """Put every product in the shared category tree again and show how well each shop is
    covered (this also happens on start after the rules change)."""
    engine, factory = _open_database(write=True)
    try:
        with session_scope(factory) as session:
            for site_id in session.scalars(select(Site.id)):
                recompute_depths(session, site_id)
            moved = recategorize(session)
            mark_categorized(session)
            report = coverage(session)
    finally:
        engine.dispose()
    console.print(f"{moved} products moved to another category.")
    table = Table("Shop", "Active items", "Specific", "Group catch-all", "Other")
    for row in report:
        table.add_row(
            row.site,
            f"{row.total:,}",
            _share(row.specific, row.total),
            _share(row.catch_all, row.total),
            _share(row.other, row.total),
        )
    console.print(table)


def _share(part: int, total: int) -> str:
    return f"{part / total:.1%}" if total else "-"


@app.command()
def version() -> None:
    """Print the version."""
    typer.echo(__version__)


@app.command()
def serve(
    host: Annotated[str | None, typer.Option(help="Bind host (default from settings).")] = None,
    port: Annotated[int | None, typer.Option(help="Bind port (default from settings).")] = None,
    reload: Annotated[bool, typer.Option(help="Auto-reload on code changes (dev).")] = False,
) -> None:
    """Run the API server; also serves the built UI if frontend/dist exists."""
    settings = get_settings()
    bind = host or settings.host
    if bind not in ("127.0.0.1", "localhost", "::1"):
        if os.environ.get("SALEVAULT_CONTAINER"):
            # Inside a container the published port is the boundary (compose.yaml: localhost).
            console.print(
                "Serving on port "
                f"{port or settings.port} in a container: publish it on 127.0.0.1 only."
            )
        else:
            console.print(
                f"[bold yellow]Warning:[/] binding to {bind} exposes an API without "
                "authentication that can start scrapes. Keep it on 127.0.0.1 unless you know "
                "what you are doing."
            )
    chosen = port or settings.port
    # `just dev` manages its own server, so only a plain one can be stopped by the next start.
    with nullcontext() if reload else registered(settings.data_dir, chosen):
        uvicorn.run(
            "salevault.api.app:create_app",
            factory=True,
            host=bind,
            port=chosen,
            reload=reload,
            reload_dirs=[str(Path(__file__).parent)] if reload else None,
        )


SCRAPE_RUNNING = 3


@app.command()
def stop(
    port: Annotated[int | None, typer.Option(help="Its port (default from settings).")] = None,
) -> None:
    """Stop the app server if one is running, unless a scrape is (exit code 3)."""
    settings = get_settings()
    chosen = port or settings.port
    pid = running_server(settings.data_dir, chosen)
    if pid is not None:
        if scrape_is_running(settings.db_path):
            console.print("The app is already running and a scrape is in progress: left as it is.")
            raise typer.Exit(SCRAPE_RUNNING)
        if not stop_server(pid):
            console.print(f"[red]The app server (process {pid}) did not stop.[/]")
            raise typer.Exit(1)
        console.print("Stopped the app server that was running.")
    if port_in_use(chosen):
        console.print(
            f"[red]Port {chosen} is used by another program[/] (`just dev` or `just demo`, "
            "for example): close it first."
        )
        raise typer.Exit(1)


@app.command()
def openapi(
    out: Annotated[Path, typer.Option("--out", "-o", help="Where to write the schema.")],
) -> None:
    """Write the OpenAPI schema to a JSON file (used by `just gen-api`)."""
    from salevault.api.app import create_app

    schema = create_app().openapi()
    out.write_text(json.dumps(schema, indent=2) + "\n", encoding="utf-8")
    typer.echo(f"OpenAPI schema written to {out}")
