import re

import pytest
from playwright.sync_api import Locator, Page, expect

from tests.e2e.conftest import DESKTOP, PHONE, OpenPage

pytestmark = pytest.mark.e2e


def test_filters_live_in_the_url(open_page: OpenPage) -> None:
    page = open_page()
    cards = page.get_by_role("article")
    total = _total(page)
    everything = total.inner_text()

    page.get_by_role("searchbox", name="Search", exact=True).press_sequentially("wool coat")
    expect(page).to_have_url(re.compile(r"q=wool\+coat"))
    expect(total).not_to_have_text(everything)
    for text in cards.all_inner_texts():
        assert "coat" in text
    coats = total.inner_text()

    page.locator("aside").get_by_role("checkbox", name=re.compile("^PRM")).click()
    expect(page).to_have_url(re.compile("prm"))
    expect(total).not_to_have_text(coats)
    expect(cards.first).to_contain_text("PRM", ignore_case=True)
    filtered = total.inner_text()
    page.reload()
    expect(total).to_have_text(filtered)

    page.get_by_role("button", name="Reset all").click()
    expect(total).to_have_text(everything)
    expect(page.get_by_role("searchbox", name="Search", exact=True)).to_have_value("")


def test_scrolling_loads_the_next_page(open_page: OpenPage) -> None:
    page = open_page()
    cards = page.get_by_role("article")
    expect(cards).to_have_count(60)

    page.mouse.move(800, 500)
    page.mouse.wheel(0, 20_000)

    expect(cards).to_have_count(120)


def test_item_opens_from_the_keyboard_and_closes_with_escape(open_page: OpenPage) -> None:
    page = open_page("/?sort=savings_desc")
    first = page.get_by_role("button", name="Open ").first
    first.focus()
    page.keyboard.press("Enter")
    item = page.get_by_role("dialog")
    expect(item.get_by_role("heading", name="Price history")).to_be_visible()
    expect(page).to_have_url(re.compile(r"product=\d+"))
    picture = item.get_by_role("img").or_(item.locator("img")).first
    assert picture.evaluate("image => image.complete && image.naturalWidth > 0")

    page.keyboard.press("Escape")

    expect(item).to_be_hidden()
    expect(page).not_to_have_url(re.compile("product="))
    expect(first).to_be_focused()


def test_item_fills_a_phone_and_leaves_room_on_a_desktop(open_page: OpenPage) -> None:
    for size, width in ((PHONE, PHONE[0]), (DESKTOP, 576)):
        page = open_page(size=size)
        page.get_by_role("button", name="Open ").first.click()
        item = page.get_by_role("dialog")
        expect(item.get_by_role("heading", name="Price history")).to_be_visible()
        box = item.bounding_box()
        assert box is not None
        assert round(box["width"]) == width


def test_star_an_item_and_find_it_in_favorites(open_page: OpenPage) -> None:
    page = open_page("/?site=%5B%22saks85%22%5D&sort=price_asc")
    card = page.get_by_role("article").filter(
        has=page.get_by_role("button", name="Add to favorites")
    )
    name = card.first.get_by_role("button", name="Open ").inner_text().split("\n")[0]
    card.first.get_by_role("button", name="Add to favorites").click()
    page.get_by_role("link", name="Favorites").click()

    starred = page.get_by_role("article").filter(has_text=name.removeprefix("Open ")).first
    expect(starred).to_be_visible()
    expect(starred).to_contain_text("Added")


def test_only_my_sizes(open_page: OpenPage) -> None:
    page = open_page("/settings")
    size = page.get_by_role("button", name="XXL", exact=True)
    size.click()
    expect(size).to_have_attribute("aria-pressed", "true")

    page.get_by_role("link", name="Catalog").click()
    everything = _total(page).inner_text()
    page.get_by_role("switch", name="Only my sizes").click()
    expect(page).to_have_url(re.compile("my_sizes=true"))
    expect(_total(page)).not_to_have_text(everything)  # the answer is on the screen
    mine = {"M", "42", "W32", "XXL"}
    for sizes in page.get_by_role("list", name="Sizes in stock").all()[:20]:
        labels = set(sizes.get_by_role("listitem").all_inner_texts())
        assert labels & mine or any(label.startswith("+") for label in labels)

    page.get_by_role("link", name="Settings").click()
    size.click()
    expect(size).to_have_attribute("aria-pressed", "false")


def test_cancel_a_run_and_resume_it(open_page: OpenPage) -> None:
    page = open_page("/runs")
    latest = page.get_by_role("table").get_by_role("row").nth(1)

    def choose(item: str) -> None:
        page.get_by_role("banner").get_by_role("button", name="Refresh").click()
        page.get_by_role("menuitem", name=re.compile(item)).click()

    choose("^Saks85")
    cancel = page.get_by_role("button", name="Cancel Saks85 run")
    expect(page.get_by_role("banner")).to_contain_text(re.compile(r"[1-9]/\d+ pages"))
    cancel.click()
    expect(page.get_by_text("Continue it from the Refresh menu")).to_be_visible()
    expect(latest).to_contain_text("cancelled")
    number = latest.get_by_role("cell").first.inner_text()

    choose("^Resume Saks85")
    expect(cancel).to_be_visible()
    expect(latest).to_contain_text("success", timeout=20_000)
    expect(latest.get_by_role("cell").first).to_have_text(number)


@pytest.mark.parametrize("path", ["/", "/favorites", "/runs", "/settings"])
def test_nothing_is_wider_than_a_phone(open_page: OpenPage, path: str) -> None:
    page = open_page(path, size=PHONE)

    assert _overflow(page) == 0


def _total(page: Page) -> Locator:
    return page.get_by_text(re.compile(r"^[\d,]+ items$"))


def _overflow(page: Page) -> int:
    return int(
        page.evaluate("document.documentElement.scrollWidth - document.documentElement.clientWidth")
    )
