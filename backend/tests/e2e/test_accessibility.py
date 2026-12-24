from collections.abc import Callable

import pytest
from playwright.sync_api import Page

from tests.e2e.conftest import DESKTOP, PHONE, OpenPage

pytestmark = pytest.mark.e2e


def _nothing(_page: Page) -> None:
    pass


def _open_item(page: Page) -> None:
    page.get_by_role("button", name="Open ").first.click()
    page.get_by_role("dialog").get_by_text("Price history").wait_for()


def _open_menu(page: Page) -> None:
    page.get_by_role("button", name="Refresh").click()
    page.get_by_role("menu").wait_for()


def _open_filters(page: Page) -> None:
    page.get_by_role("button", name="Filters").click()
    page.get_by_role("dialog").get_by_text("Size in stock").wait_for()


VIEWS: dict[str, tuple[str, tuple[int, int], Callable[[Page], None]]] = {
    "catalog": ("/", DESKTOP, _nothing),
    "catalog filtered": ("/?category=%5B%22shoes%22%5D&my_sizes=true", DESKTOP, _nothing),
    "nothing found": ("/?q=no-such-item", DESKTOP, _nothing),
    "item": ("/", DESKTOP, _open_item),
    "refresh menu": ("/", DESKTOP, _open_menu),
    "favorites": ("/favorites", DESKTOP, _nothing),
    "runs": ("/runs", DESKTOP, _nothing),
    "settings": ("/settings", DESKTOP, _nothing),
    "phone catalog": ("/", PHONE, _nothing),
    "phone filters": ("/", PHONE, _open_filters),
    "phone runs": ("/runs", PHONE, _nothing),
}


@pytest.mark.parametrize("view", VIEWS)
def test_no_accessibility_problems(
    open_page: OpenPage, violations: Callable[[Page], list[str]], view: str
) -> None:
    path, size, prepare = VIEWS[view]
    page = open_page(path, size=size)
    prepare(page)
    light = violations(page)

    page.emulate_media(color_scheme="dark")  # an open page follows the system theme
    page.locator("html.dark").wait_for()
    page.wait_for_timeout(300)  # color transitions
    dark = violations(page)

    assert light == []
    assert dark == []
