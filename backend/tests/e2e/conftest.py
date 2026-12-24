"""The built UI and the real API over the demo catalog (`backend/demo`), in headless Chromium.

Run with `just e2e`. Every page fails its test on a console error (a blocked resource or a React
warning, for example) and on any request that leaves the demo server.
"""

import json
from collections.abc import Callable, Iterator
from typing import Any

import pytest
from playwright.sync_api import Browser, Page, Route, sync_playwright

from demo.server import BACKEND, running_demo

AXE = BACKEND.parent / "frontend" / "node_modules" / "axe-core" / "axe.min.js"
DESKTOP = (1440, 900)
PHONE = (390, 844)


@pytest.fixture(scope="session")
def demo_url() -> Iterator[str]:
    with running_demo() as url:
        yield url


@pytest.fixture(scope="session")
def browser() -> Iterator[Browser]:
    with sync_playwright() as playwright:
        chromium = playwright.chromium.launch()
        yield chromium
        chromium.close()


OpenPage = Callable[..., Page]


@pytest.fixture
def open_page(browser: Browser, demo_url: str) -> Iterator[OpenPage]:
    """Opens a path of the app in a browser context of its own."""
    contexts = []
    problems: list[str] = []

    def outside(route: Route) -> None:
        problems.append(f"request to {route.request.url}")
        route.abort()

    def open_(path: str = "/", *, size: tuple[int, int] = DESKTOP) -> Page:
        context = browser.new_context(
            base_url=demo_url,
            viewport={"width": size[0], "height": size[1]},
            color_scheme="light",
            reduced_motion="reduce",
        )
        contexts.append(context)
        context.set_default_timeout(10_000)
        context.route(lambda url: not url.startswith((demo_url, "data:")), outside)
        page = context.new_page()
        page.on(
            "console",
            lambda message: (
                problems.append(f"console {message.type}: {message.text}")
                if message.type in ("error", "warning")
                else None
            ),
        )
        page.on("pageerror", lambda error: problems.append(f"uncaught: {error}"))
        page.goto(path)
        page.wait_for_load_state("networkidle")
        return page

    yield open_
    for context in contexts:
        context.close()
    assert problems == []


SETTLED = """() => document.getAnimations().every(
    (animation) => animation.playState !== 'running'
        || animation.effect.getComputedTiming().iterations === Infinity
)"""
"""Nothing is fading or sliding any more (a spinner may turn on)."""


@pytest.fixture(scope="session")
def violations() -> Callable[[Page], list[str]]:
    """Accessibility problems that axe finds on a page (WCAG 2.2 A and AA, best practices)."""
    source = AXE.read_text(encoding="utf-8")

    def check(page: Page) -> list[str]:
        # Halfway through a fade the colors are blends that fail the contrast check.
        page.wait_for_function(SETTLED)
        page.evaluate(source)
        result: dict[str, Any] = json.loads(
            page.evaluate("async () => JSON.stringify(await axe.run(document))")
        )
        return [
            f"{rule['id']} ({rule['impact']}): {node['html'][:160]} :: {node['failureSummary']}"
            for rule in result["violations"]
            for node in rule["nodes"]
            # An open menu is rendered at the end of the page, outside the landmarks.
            if not (rule["id"] == "region" and "data-radix-popper" in node["html"])
        ]

    return check
