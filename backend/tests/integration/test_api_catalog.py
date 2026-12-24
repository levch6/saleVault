from collections.abc import Iterator
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session, sessionmaker

from salevault.api.app import create_app
from salevault.catalog.queries import resolve_filter
from salevault.catalog.schemas import ProductsQuery
from salevault.config import Settings
from salevault.db.engine import session_scope
from salevault.db.models import Product
from salevault.db.runs import RunRepository
from salevault.domain.models import BrandRef, CategoryNode, Gender
from salevault.scraper.sites.registry import ANSWEAR_UA, PRM
from tests.integration.helpers import complete_run, product, seed_run

SITE = PRM.site_info


def factory_of(client: TestClient) -> sessionmaker[Session]:
    factory: sessionmaker[Session] = client.app.state.factory  # type: ignore[attr-defined]
    return factory


@pytest.fixture
def client(tmp_path: Path) -> Iterator[TestClient]:
    app = create_app(Settings(data_dir=tmp_path, frontend_dist=tmp_path / "dist"))
    with TestClient(app) as test_client:
        yield test_client


JACKETS = [("100", "Одяг"), ("101", "Куртки")]
DRESSES = [("100", "Одяг"), ("102", "Сукні")]
CANDLES = [("200", "Дім"), ("201", "Свічки")]


@pytest.fixture
def seeded(client: TestClient) -> TestClient:
    """Two runs. Run 2: `a` got cheaper, `e` is new, `d` was not seen (grace period)."""
    tree = [
        CategoryNode(external_id="100", name="Одяг", parent_external_id=None, depth=0),
        CategoryNode(external_id="101", name="Куртки", parent_external_id="100", depth=1),
        CategoryNode(external_id="102", name="Сукні", parent_external_id="100", depth=1),
        CategoryNode(external_id="200", name="Дім", parent_external_id=None, depth=0),
        CategoryNode(external_id="201", name="Свічки", parent_external_id="200", depth=1),
    ]
    a = product("a", 100, regular=400, sizes=[("S", True), ("M", False)], categories=JACKETS)
    b = product(
        "b", 300, regular=600, min30=350, brand="2", sizes=[("M", True)], categories=DRESSES
    )
    c = product("c", 900, regular=1000, sizes=[("L", True)], categories=JACKETS)
    d = product("d", 50, regular=100, brand="3", sizes=[("ONE", True)], categories=CANDLES)
    factory = factory_of(client)
    seed_run(
        factory, SITE, [(Gender.MEN, [a, c]), (Gender.WOMEN, [b, c]), (Gender.HOME, [d])], tree=tree
    )
    client.put(f"/api/favorites/{ids(client)['a']}")
    a2 = product("a", 80, regular=400, sizes=[("S", True), ("M", False)], categories=JACKETS)
    e = product("e", 200, regular=1000, brand="2", sizes=[("S", True)], categories=JACKETS)
    seed_run(factory, SITE, [(Gender.MEN, [a2, c, e]), (Gender.WOMEN, [b, c])], tree=tree)
    return client


def items(client: TestClient, **params: Any) -> list[dict[str, Any]]:
    response = client.get("/api/products", params=params)
    assert response.status_code == 200, response.text
    result: list[dict[str, Any]] = response.json()["items"]
    return result


def names(client: TestClient, **params: Any) -> list[str]:
    return [i["name"].removeprefix("Product ") for i in items(client, **params)]


def ids(client: TestClient) -> dict[str, int]:
    return {
        i["name"].removeprefix("Product "): i["id"] for i in items(client, include_inactive=True)
    }


def test_empty_catalog(client: TestClient) -> None:
    body = client.get("/api/products").json()

    assert body == {"items": [], "total": 0, "page": 1, "page_size": 60}


def test_default_sort_is_biggest_discount_first(seeded: TestClient) -> None:
    # e 80% (saves 800), a 80% (saves 320), b 50% (saves 300), d 50% (saves 50), c 10%
    assert names(seeded) == ["e", "a", "b", "d", "c"]


def test_card_shape(seeded: TestClient) -> None:
    card = next(i for i in items(seeded) if i["name"] == "Product b")

    assert card["site"] == "prm"
    assert (card["price"], card["price_regular"], card["price_min30"]) == (300, 600, 350)
    assert (card["discount_pct"], card["discount_min30_pct"], card["savings"]) == (50, 14, 300)
    assert card["currency"] == "UAH"
    assert card["brand"]["name"] == "Brand 2"
    assert card["genders"] == ["women"]
    assert card["sizes"] == [{"label": "M", "in_stock": True, "is_mine": False}]
    assert card["image"]["thumb"].startswith("https://img2.ans-media.com/i/316x478/b_F1.jpg")
    assert card["image"]["full"].startswith("https://img2.ans-media.com/i/1200x1800/")
    assert card["is_active"] is True


def test_unisex_items_match_both_genders(seeded: TestClient) -> None:
    assert sorted(names(seeded, gender="women")) == ["b", "c"]
    assert sorted(names(seeded, gender="men")) == ["a", "c", "e"]
    assert sorted(names(seeded, gender=["home", "women"])) == ["b", "c", "d"]


@pytest.mark.parametrize(
    ("params", "expected"),
    [
        ({"brand": "brand-2"}, ["b", "e"]),
        ({"price_min": 100, "price_max": 300}, ["b", "e"]),
        ({"discount_min": 50, "discount_max": 60}, ["b", "d"]),
        ({"q": "PRODUCT  E"}, ["e"]),  # casefolded, any whitespace
        ({"q": "brand 2"}, ["b", "e"]),
        ({"q": "100%_"}, []),  # LIKE wildcards are escaped
        ({"size": "S"}, ["a", "e"]),
        ({"size": "M"}, ["b"]),  # `a` has M, but out of stock
        ({"site": "nope"}, []),
        ({"site": "prm"}, ["a", "b", "c", "d", "e"]),
    ],
)
def test_filters(seeded: TestClient, params: dict[str, Any], expected: list[str]) -> None:
    assert sorted(names(seeded, **params)) == expected


def test_categories_are_the_shared_tree(seeded: TestClient) -> None:
    facets = seeded.get("/api/facets").json()

    assert [(c["id"], c["parent_id"], c["count"]) for c in facets["categories"]] == [
        ("clothing", None, 4),
        ("clothing.jackets", "clothing", 3),
        ("clothing.dresses", "clothing", 1),
        ("home", None, 1),
        ("home.fragrance", "home", 1),
    ]
    assert facets["categories"][1]["name"] == "Jackets"


def test_category_filter_matches_a_group_and_a_leaf(seeded: TestClient) -> None:
    assert sorted(names(seeded, category="clothing")) == ["a", "b", "c", "e"]
    assert sorted(names(seeded, category="clothing.jackets")) == ["a", "c", "e"]
    assert sorted(names(seeded, category=["clothing.dresses", "home"])) == ["b", "d"]


def test_unknown_or_malformed_categories(seeded: TestClient) -> None:
    assert names(seeded, category="clothing.unicorns") == []
    response = seeded.get("/api/products", params={"category": "1; drop"})
    assert response.status_code == 422


def test_my_sizes(seeded: TestClient) -> None:
    seeded.put("/api/settings", json={"my_sizes": ["M", " L ", "M"]})

    assert sorted(names(seeded, my_sizes=True)) == ["b", "c"]
    card = next(i for i in items(seeded) if i["name"] == "Product a")
    assert {s["label"]: s["is_mine"] for s in card["sizes"]} == {"S": False, "M": True}


def test_facets_combine_with_every_filter(seeded: TestClient) -> None:
    """Regression: EXISTS filters on tables the facet query joins itself (sizes, categories)."""
    seeded.put("/api/settings", json={"my_sizes": ["M", "L"]})
    cases: tuple[dict[str, str | bool], ...] = (
        {"my_sizes": True},
        {"size": "S"},
        {"category": "clothing"},
        {"my_sizes": True, "size": "M", "category": "clothing.jackets", "flags": "favorite"},
    )
    for params in cases:
        response = seeded.get("/api/facets", params=params)
        assert response.status_code == 200, (params, response.text)

    facets = seeded.get("/api/facets", params={"my_sizes": True}).json()
    assert facets["total"] == 2
    assert {s["label"]: s["count"] for s in facets["sizes"]} == {"M": 1, "L": 1}


def test_badges_and_flags(seeded: TestClient) -> None:
    by_name = {i["name"]: i for i in items(seeded)}

    assert by_name["Product e"]["badges"] == ["new"]
    assert by_name["Product a"]["badges"] == ["price_drop"]
    assert by_name["Product a"]["prev_price"] == 100
    assert by_name["Product b"]["badges"] == []
    assert names(seeded, flags="new") == ["e"]
    assert names(seeded, flags="price_drop") == ["a"]
    assert names(seeded, flags="favorite") == ["a"]


def test_items_in_grace_stay_and_gone_items_are_hidden(seeded: TestClient) -> None:
    assert "d" in names(seeded), "missed once: still active"

    a = product("a", 80, regular=400)
    seed_run(factory_of(seeded), SITE, [(Gender.MEN, [a])])  # d: second miss -> inactive
    seed_run(factory_of(seeded), SITE, [(Gender.MEN, [a])])  # b, c, e: second miss

    assert names(seeded) == ["a"]
    assert sorted(names(seeded, include_inactive=True)) == ["a", "b", "c", "d", "e"]


def test_pagination_is_stable_and_complete(seeded: TestClient) -> None:
    pages = [
        seeded.get("/api/products", params={"page": p, "page_size": 2}).json() for p in (1, 2, 3)
    ]

    assert [p["total"] for p in pages] == [5, 5, 5]
    seen = [i["name"] for p in pages for i in p["items"]]
    assert len(seen) == len(set(seen)) == 5


@pytest.mark.parametrize(
    ("sort", "first"),
    [
        ("price_asc", "d"),
        ("price_desc", "c"),
        ("discount_min30_desc", "b"),
        ("savings_desc", "e"),
        ("newest", "e"),
    ],
)
def test_sorts(seeded: TestClient, sort: str, first: str) -> None:
    assert names(seeded, sort=sort)[0] == first


def test_facets_ignore_their_own_filter(seeded: TestClient) -> None:
    facets = seeded.get("/api/facets", params={"brand": "brand-2"}).json()

    assert facets["total"] == 2
    assert {b["name"]: b["count"] for b in facets["brands"]} == {
        "Brand 1": 2,
        "Brand 2": 2,
        "Brand 3": 1,
    }
    assert {g["value"]: g["count"] for g in facets["genders"]} == {
        "men": 1,
        "women": 1,
        "home": 0,
        "kids": 0,
    }
    assert facets["sites"] == [{"value": "prm", "label": "PRM", "count": 2}]
    assert {s["label"]: s["count"] for s in facets["sizes"]} == {"S": 1, "M": 1}
    assert facets["price"] == {"min": 200, "max": 300}
    assert facets["discount"] == {"min": 50, "max": 80}


def test_a_brand_is_one_entry_across_shops(seeded: TestClient) -> None:
    other = product("x", 100, regular=200, categories=JACKETS)
    other = other.model_copy(
        update={"site": ANSWEAR_UA.code, "brand": BrandRef(external_id="77", name="BRAND® 2")}
    )
    seed_run(factory_of(seeded), ANSWEAR_UA.site_info, [(Gender.MEN, [other])])

    brands = {b["id"]: (b["name"], b["count"]) for b in seeded.get("/api/facets").json()["brands"]}

    assert brands["brand-2"] == ("Brand 2", 3)  # the spelling with the most items
    assert sorted(names(seeded, brand="brand-2")) == ["b", "e", "x"]


def test_light_facets_skip_sizes(seeded: TestClient) -> None:
    light = seeded.get("/api/facets", params={"heavy": False}).json()
    full = seeded.get("/api/facets").json()

    assert light["sizes"] is None
    assert {k: v for k, v in light.items() if k != "sizes"} == {
        k: v for k, v in full.items() if k != "sizes"
    }
    assert full["categories"]
    assert full["sizes"]


def test_facets_reflect_new_data(seeded: TestClient) -> None:
    before = seeded.get("/api/facets").json()["total"]
    seed_run(
        factory_of(seeded), SITE, [(Gender.MEN, [product("z", 10, regular=20)])], status="partial"
    )

    assert seeded.get("/api/facets").json()["total"] == before + 1, "cache is keyed by data version"


def test_facets_follow_runs_that_finish_out_of_order(client: TestClient) -> None:
    """ "All shops" from the UI starts both shops at once; the lower run id may finish last."""
    factory = factory_of(client)
    repo = RunRepository(factory)
    first = repo.start(ANSWEAR_UA.site_info, trigger="ui")
    second = repo.start(SITE, trigger="ui")
    complete_run(factory, second, [(Gender.MEN, [product("p", 10, regular=20)])])
    assert client.get("/api/facets").json()["total"] == 1

    complete_run(
        factory, first, [(Gender.MEN, [product("x", 10, regular=20), product("y", 10, regular=20)])]
    )

    assert client.get("/api/facets").json()["total"] == 3


def test_flag_ids_beyond_the_sqlite_variable_limit(seeded: TestClient) -> None:
    """A big run can mark more items new or cheaper than SQLite allows variables (32,766)."""
    with session_scope(factory_of(seeded)) as session:
        flt = resolve_filter(session, ProductsQuery(flags=["new"]))
        many = replace(flt, flag_ids={"new": tuple(range(1, 40_001))})
        count = session.scalar(select(func.count()).select_from(Product).where(*many.conditions()))

    assert count == len(ids(seeded)), "every product id is in the list, all of them active"


def test_product_detail(seeded: TestClient) -> None:
    detail = seeded.get(f"/api/products/{ids(seeded)['a']}").json()

    assert [h["price"] for h in detail["price_history"]] == [100, 80]
    assert detail["category_paths"] == [
        [
            {"id": detail["category_paths"][0][0]["id"], "name": "Одяг"},
            {"id": detail["category_paths"][0][1]["id"], "name": "Куртки"},
        ]
    ]
    assert detail["gallery"][0]["thumb"].endswith("a_F2.jpg?v=1")
    assert [(s["label"], s["availability"]) for s in detail["size_details"]] == [
        ("S", "IN_STOCK"),
        ("M", "OUT_OF_STOCK"),
    ]
    assert detail["is_favorite"] is True
    assert seeded.get("/api/products/999999").status_code == 404
    assert seeded.get("/api/products/999999").json()["code"] == "not_found"


def test_favorites_track_price_change(seeded: TestClient) -> None:
    favs = seeded.get("/api/favorites").json()

    assert [(f["product"]["name"], f["price_at_add"], f["price_change"]) for f in favs] == [
        ("Product a", 100, -20)
    ]
    a_id = favs[0]["product"]["id"]
    assert seeded.put(f"/api/favorites/{a_id}", json={"note": "wait for -90%"}).status_code == 204
    assert seeded.get("/api/favorites").json()[0]["note"] == "wait for -90%"
    assert seeded.delete(f"/api/favorites/{a_id}").status_code == 204
    assert seeded.delete(f"/api/favorites/{a_id}").status_code == 204, "idempotent"
    assert seeded.get("/api/favorites").json() == []
    assert seeded.put("/api/favorites/999999").status_code == 404


def test_settings_roundtrip(client: TestClient) -> None:
    assert client.get("/api/settings").json() == {"my_sizes": []}

    response = client.put("/api/settings", json={"my_sizes": ["43", " M", "", "43"]})

    assert response.json() == {"my_sizes": ["43", "M"]}
    assert client.put("/api/settings", json={}).json() == {"my_sizes": ["43", "M"]}, (
        "partial update"
    )
    assert client.put("/api/settings", json={"theme": "dark"}).status_code == 422


def test_unknown_query_parameters_are_rejected(client: TestClient) -> None:
    assert client.get("/api/products", params={"brnad": 1}).status_code == 422
    assert client.get("/api/products", params={"page_size": 500}).status_code == 422


def test_the_same_item_in_other_shops(client: TestClient) -> None:
    factory = factory_of(client)
    code = {"S": "4000000000011", "M": "4000000000028"}
    here = product("a", 300, regular=600, sizes=[("S", True), ("M", True)], eans=code)
    twin = product("b", 250, regular=600, sizes=[("M", True), ("L", True)], eans=code)
    sold_out = product("c", 200, regular=600, sizes=[("S", False)], eans=code)
    short = {"S": "12345"}
    other = product("d", 100, regular=600, eans=short)
    seed_run(factory, SITE, [(Gender.MEN, [here, other])])
    same_short = product("e", 90, regular=600, eans=short)
    seed_run(factory, ANSWEAR_UA.site_info, [(Gender.MEN, [twin, sold_out, same_short])])

    cards = {i["name"].removeprefix("Product "): i for i in items(client)}

    assert cards["a"]["offers"] == [
        {
            "product_id": cards["b"]["id"],
            "site": "answear_ua",
            "url": cards["b"]["url"],
            "price": 250,
            "sizes": ["M", "L"],
        }
    ], "one entry per item, sold-out ones left out"
    assert [o["price"] for o in cards["b"]["offers"]] == [300]
    assert cards["d"]["offers"] == [], "a short code is the shop's own number, not an EAN"
    detail = client.get(f"/api/products/{cards['a']['id']}").json()
    assert detail["offers"] == cards["a"]["offers"]


def test_an_item_that_left_the_other_shop_is_no_offer(client: TestClient) -> None:
    factory = factory_of(client)
    code = {"S": "4000000000011"}
    seed_run(factory, SITE, [(Gender.MEN, [product("a", 300, regular=600, eans=code)])])
    twin, stays = product("b", 250, regular=600, eans=code), product("z", 250, regular=600)
    seed_run(factory, ANSWEAR_UA.site_info, [(Gender.MEN, [twin, stays])])
    for _ in range(2):
        seed_run(factory, ANSWEAR_UA.site_info, [(Gender.MEN, [stays])])

    assert next(i for i in items(client, site="prm"))["offers"] == []
