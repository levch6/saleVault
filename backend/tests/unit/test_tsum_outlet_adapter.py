import base64
import hashlib
import hmac
import json
from copy import deepcopy
from pathlib import Path
from typing import Any

import pytest

from salevault.domain.models import Gender
from salevault.scraper.base import HttpResponse, Segment
from salevault.scraper.errors import BlockedError, ContractError, TransientError
from salevault.scraper.sites.registry import TSUM_OUTLET, create_adapter, image_urls
from salevault.scraper.sites.tsum_outlet import TsumOutletAdapter
from tests.fakes import FakeTransport

FIXTURE = Path(__file__).parent.parent / "fixtures" / "tsum_outlet" / "products_page.json"
ORIGIN = "https://outlet.tsum.ua"
CONSTANT = "00000000-1111-2222-3333-444444444444"
HOME = HttpResponse(200, '<script src="/runtime.0a.js"></script><script src="/client.0b1c.js">')
SCRIPT = HttpResponse(
    200, f'x=(e=>{{return btoa(e)}})("{CONSTANT}")\nreturn{{headers:f({{}},{{"Api-Key":a}})}}'
)
WOMEN = Segment(sex="women")


def load() -> dict[str, Any]:
    data: dict[str, Any] = json.loads(FIXTURE.read_text())
    return data


def answer(data: dict[str, Any]) -> HttpResponse:
    return HttpResponse(200, json.dumps(data))


def make_adapter(*responses: HttpResponse) -> tuple[TsumOutletAdapter, FakeTransport]:
    transport = FakeTransport(list(responses))
    return TsumOutletAdapter(TSUM_OUTLET, transport, clock=lambda: 1_700_000_000.9), transport


async def test_a_request_looks_like_the_storefronts_own() -> None:
    adapter, transport = make_adapter(HOME, SCRIPT, answer(load()))

    await adapter.warm_up()
    await adapter.warm_up()
    await adapter.fetch_page(WOMEN, 1)

    assert transport.gets == [f"{ORIGIN}/", f"{ORIGIN}/client.0b1c.js"], "read once per run"
    path, body, headers = transport.posts[0]
    assert path == "/graphql", "robots.txt allows exactly this path"
    assert body["variables"] == {"id": 692, "filter": {}, "pageSize": 60, "page": 1}
    assert headers["store"] == "outlet_ua"
    seconds, _, digest = base64.b64decode(headers["Api-Key"]).decode().partition(":")
    assert seconds == "1700000000"
    assert digest == hmac.new(CONSTANT.encode(), b"1700000000", hashlib.sha256).hexdigest()


def test_the_total_counts_an_item_of_two_sections_once() -> None:
    adapter, _ = make_adapter()

    assert adapter.variables(Segment(), 1)["filter"] == {
        "category_id": {"in": ["677", "692", "10962"]}
    }
    with pytest.raises(ValueError, match="price"):
        adapter.variables(WOMEN.with_price(1, 2), 1)


def test_segments_are_the_menu_sections() -> None:
    adapter, _ = make_adapter()
    segments = adapter.root_segments(adapter.parse_page(answer(load())))

    assert [adapter.gender_of(s) for s in segments] == [Gender.MEN, Gender.WOMEN, Gender.KIDS]
    assert adapter.gender_of(Segment()) == Gender(0)


def test_items_are_normalized() -> None:
    adapter, _ = make_adapter()
    data = load()
    raw = data["data"]["products"]["items"][0]
    price = raw["price_range"]["minimum_price"]
    raw["canonical_category_path"] = ["Women", "Clothing ", "Coats"]
    raw["variations"][0]["values"] = [
        {"label": "S", "uid": "a", "is_last_item_qty": False, "out_of_stock_label": None},
        {"label": "M", "uid": "b", "is_last_item_qty": True, "out_of_stock_label": None},
        {"label": "L", "uid": "c", "is_last_item_qty": False, "out_of_stock_label": "Sold out"},
    ]
    price["regular_price"]["value"], price["final_price"]["value"] = 36000, 24000

    page = adapter.parse_page(answer(data))

    assert (page.count, len(page.items), page.invalid_items) == (
        data["data"]["products"]["total_count"],
        6,
        0,
    )
    item = page.items[0]
    assert item.external_id == "00000001_01"
    assert item.url == f"{ORIGIN}/00000001-01.html"
    assert (item.price_minor, item.price_regular_minor) == (2_400_000, 3_600_000)
    assert item.discount_pct == 33, "the shop's own label is rounded to 35%"
    assert [(c.external_id, c.name) for c in item.categories] == [
        ("Women", "Women"),
        ("Women/Clothing", "Clothing"),
        ("Women/Clothing/Coats", "Coats"),
    ]
    assert [(s.label, s.availability, s.in_stock) for s in item.sizes] == [
        ("S", "IN_STOCK", True),
        ("M", "LAST", True),
        ("L", "OUT_OF_STOCK", False),
    ]
    assert item.available_for_buy
    assert len(item.gallery) == 3, "the main picture is not repeated"


def test_an_item_may_have_no_category_picture_or_sizes() -> None:
    adapter, _ = make_adapter()
    data = load()
    data["data"]["products"]["items"][0] |= {
        "canonical_category_path": None,
        "small_image": {"url": "https://elsewhere.test/a.jpg"},
        "media_gallery": None,
        "variations": None,
    }

    item = adapter.parse_page(answer(data)).items[0]

    assert (item.categories, item.image, item.sizes) == ((), None, ())
    assert item.available_for_buy


def test_picture_urls() -> None:
    url = "https://cdn.tsum.ua/media/catalog/product/0/0/00000001_01_1_1.jpg"

    assert image_urls("tsum_outlet", "0/0/00000001_01_1_1.jpg", "") == (f"{url}?width=560", url)


def test_a_foreign_currency_or_a_zero_price_is_invalid() -> None:
    adapter, _ = make_adapter()
    for change in ({"currency": "USD"}, {"value": 0}):
        data = load()
        price = data["data"]["products"]["items"][0]["price_range"]["minimum_price"]
        price["final_price"] |= change

        assert adapter.parse_page(answer(data)).invalid_items == 1


def test_changed_answers_are_contract_errors() -> None:
    adapter, _ = make_adapter()
    other_page = deepcopy(load())
    other_page["data"]["products"]["page_info"]["current_page"] = 2
    answers = [
        HttpResponse(200, '{"errors": [{"message": "no"}], "data": {"products": null}}'),
        HttpResponse(200, "<html>"),
        HttpResponse(400, '{"errors": [{"message": "bad key"}]}'),
        answer(other_page),
    ]
    for response in answers:
        with pytest.raises(ContractError) as error:
            adapter.parse_page(response)
        assert error.value.raw == response.text


@pytest.mark.parametrize(
    ("status", "error"), [(403, BlockedError), (429, BlockedError), (502, TransientError)]
)
def test_refusals_and_outages(status: int, error: type[Exception]) -> None:
    adapter, _ = make_adapter()
    with pytest.raises(error):
        adapter.parse_page(HttpResponse(status, ""))


async def test_a_refused_or_changed_storefront_stops_the_start() -> None:
    for responses, error in (
        ([HttpResponse(403, "")], BlockedError),
        ([HttpResponse(200, "<html>")], ContractError),
        ([HOME, HttpResponse(200, "var a=1")], ContractError),
    ):
        adapter, transport = make_adapter(*responses)
        with pytest.raises(error):
            await adapter.warm_up()
        assert transport.posts == []


def test_the_registry_knows_the_shop_and_its_slower_pace() -> None:
    assert isinstance(create_adapter("tsum_outlet", FakeTransport()), TsumOutletAdapter)
    assert TSUM_OUTLET.delay_range_s[0] >= 1.0
    assert TSUM_OUTLET.concurrency == 1
