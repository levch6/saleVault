"""How the real browser is started; Playwright itself is faked, so no Chromium runs."""

from pathlib import Path
from types import SimpleNamespace

import pytest
from playwright.async_api import Error as PlaywrightError

from salevault.scraper import browser
from salevault.scraper.browser import BrowserSession
from salevault.scraper.errors import ScrapeError


class FakePlaywright:
    """Stands in for `async_playwright()`: records launch options, or fails to launch."""

    def __init__(self, error: str | None = None) -> None:
        self.error = error
        self.options: dict[str, object] = {}
        self.stopped = False
        self.chromium = self

    async def start(self) -> FakePlaywright:
        return self

    async def stop(self) -> None:
        self.stopped = True

    async def launch_persistent_context(self, **options: object) -> SimpleNamespace:
        if self.error is not None:
            raise PlaywrightError(self.error)
        self.options = options

        async def close() -> None:
            pass

        page = SimpleNamespace(set_default_timeout=lambda _ms: None)
        return SimpleNamespace(pages=[page], close=close)


def fake(monkeypatch: pytest.MonkeyPatch, error: str | None = None) -> FakePlaywright:
    playwright = FakePlaywright(error)
    monkeypatch.setattr(browser, "async_playwright", lambda: playwright)
    return playwright


async def test_chromium_runs_in_its_sandbox(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    playwright = fake(monkeypatch)

    async with BrowserSession(tmp_path / "profile"):
        assert playwright.options["chromium_sandbox"] is True
    async with BrowserSession(tmp_path / "profile", sandbox=False):
        assert playwright.options["chromium_sandbox"] is False

    assert playwright.stopped


async def test_a_system_without_sandbox_support_gets_a_hint(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    playwright = fake(monkeypatch, "Target closed\nChromium sandboxing failed!\n<launching> ...")

    with pytest.raises(ScrapeError, match="SALEVAULT_CHROMIUM_SANDBOX"):
        async with BrowserSession(tmp_path / "profile"):
            pass

    assert playwright.stopped


async def test_other_launch_errors_stay_as_they_are(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    playwright = fake(monkeypatch, "Missing X server or $DISPLAY")

    with pytest.raises(PlaywrightError, match="DISPLAY"):
        async with BrowserSession(tmp_path / "profile"):
            pass

    assert playwright.stopped
