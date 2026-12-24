"""Take the README pictures from the demo (`just screenshots`), in light and dark."""

import base64
import re
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from playwright.sync_api import Browser, Page, sync_playwright

from demo.server import BACKEND, running_demo

ASSETS = BACKEND.parent / ".github" / "assets"
DESKTOP = (1440, 900)
PHONE = (390, 844)
GAP = 48
THEMES = ("light", "dark")

TO_WEBP = """async ({ sources, gap, quality }) => {
  const images = await Promise.all(sources.map(async (source) => {
    const image = new Image()
    image.src = `data:image/png;base64,${source}`
    await image.decode()
    return image
  }))
  const canvas = document.createElement('canvas')
  canvas.width = images.reduce((sum, i) => sum + i.width, gap * (images.length - 1))
  canvas.height = Math.max(...images.map((i) => i.height))
  const context = canvas.getContext('2d')
  let x = 0
  for (const image of images) {
    if (gap) {
      context.save()
      context.beginPath()
      context.roundRect(x, 0, image.width, image.height, 48)
      context.clip()
    }
    context.drawImage(image, x, 0)
    if (gap) {
      context.restore()
      context.strokeStyle = '#8b8b8b'
      context.lineWidth = 3
      context.beginPath()
      context.roundRect(x + 1.5, 1.5, image.width - 3, image.height - 3, 48)
      context.stroke()
    }
    x += image.width + gap
  }
  return canvas.toDataURL('image/webp', quality).split(',')[1]
}"""


def _catalog(page: Page) -> None:
    page.goto("/")


def _item(page: Page) -> None:
    page.goto("/?sort=savings_desc")
    page.get_by_role("article").filter(has_text="cheaper").get_by_role(
        "button", name="Open "
    ).first.click()
    page.get_by_role("dialog").get_by_text("In the sale since").scroll_into_view_if_needed()
    page.wait_for_timeout(1800)  # the chart draws itself


def _favorites(page: Page) -> None:
    page.goto("/favorites")


def _refresh(page: Page) -> None:
    page.goto("/runs")
    page.get_by_role("banner").get_by_role("button", name="Refresh").click()
    page.get_by_role("menuitem", name="All shops").click()
    page.get_by_role("banner").get_by_text(re.compile(r"[2-9]/\d+ pages")).first.wait_for()


def _phone_filters(page: Page) -> None:
    page.goto("/")
    page.get_by_role("button", name="Filters").click()
    page.get_by_role("dialog").get_by_text("Size in stock").wait_for()


def _phone_item(page: Page) -> None:
    page.goto("/")
    page.get_by_role("button", name="Open ").nth(1).click()
    page.get_by_role("dialog").get_by_text("Price history").wait_for()


SHOTS: dict[str, Callable[[Page], None]] = {
    "catalog": _catalog,
    "item": _item,
    "favorites": _favorites,
    "refresh": _refresh,  # last: it changes the runs
}


def _shoot(
    browser: Browser, url: str, prepare: Callable[[Page], None], size: tuple[int, int], theme: str
) -> bytes:
    context = browser.new_context(
        base_url=url,
        viewport={"width": size[0], "height": size[1]},
        device_scale_factor=2,
        color_scheme="dark" if theme == "dark" else "light",
    )
    context.route(lambda target: not target.startswith((url, "data:")), lambda r: r.abort())
    page = context.new_page()
    prepare(page)
    page.wait_for_timeout(1200)  # pictures and transitions
    picture = page.screenshot()
    context.close()
    return picture


def _save(browser: Browser, name: str, pictures: list[bytes], *, gap: int = 0) -> None:
    page = browser.new_page()
    encoded = page.evaluate(
        TO_WEBP,
        {
            "sources": [base64.b64encode(picture).decode() for picture in pictures],
            "gap": gap,
            "quality": 0.86,
        },
    )
    page.close()
    target = ASSETS / f"{name}.webp"
    target.write_bytes(base64.b64decode(encoded))
    print(f"{target.relative_to(Path.cwd().parent)}: {target.stat().st_size / 1024:.0f} KB")


def _take(theme: str) -> None:
    # A demo per theme: the last picture starts runs.
    with sync_playwright() as playwright, running_demo() as url:
        browser = playwright.chromium.launch()
        phone = [
            _shoot(browser, url, prepare, PHONE, theme)
            for prepare in (_catalog, _phone_filters, _phone_item)
        ]
        _save(browser, f"phone-{theme}", phone, gap=GAP)
        for name, prepare in SHOTS.items():
            _save(browser, f"{name}-{theme}", [_shoot(browser, url, prepare, DESKTOP, theme)])
        browser.close()


def main() -> None:
    ASSETS.mkdir(parents=True, exist_ok=True)
    with ThreadPoolExecutor() as threads:
        for _ in threads.map(_take, THEMES):
            pass


if __name__ == "__main__":
    main()
