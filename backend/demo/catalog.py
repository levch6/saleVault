"""An invented sale catalog, written through the real pipeline (staging, merge, price history).

Every item is a pure function of its shop and number, so the catalog is the same on every
machine; only the dates move, to stay recent.
"""

import random
from collections.abc import Iterator, Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from demo.drawings import COLORS, VIEWS, image_code
from salevault.catalog.queries import update_settings
from salevault.catalog.schemas import SettingsIn
from salevault.db.engine import (
    analyze,
    create_db_engine,
    make_session_factory,
    session_scope,
    sqlite_url,
)
from salevault.db.finalize import finalize_run
from salevault.db.migrate import upgrade
from salevault.db.models import Favorite, PriceHistory, Product, ScrapeRun
from salevault.db.runs import DbRunSink, RunRepository
from salevault.db.types import utcnow
from salevault.domain.models import (
    BrandRef,
    CategoryNode,
    CategoryRef,
    Gender,
    ImageRef,
    ProductRecord,
    SizeRecord,
)
from salevault.scraper.base import Facets, PageResult, Segment
from salevault.scraper.runner import SegmentPlan
from salevault.scraper.sites.registry import SITES

LETTERS = ("XS", "S", "M", "L", "XL", "XXL")
WAISTS = ("W28", "W30", "W31", "W32", "W33", "W34", "W36")
SHOES = tuple(str(size) for size in range(36, 47))
KIDS = ("104", "116", "128", "140", "152")
ONE_SIZE = ("One size",)


@dataclass(frozen=True, slots=True)
class Kind:
    name: str
    category: tuple[str, str]
    """Where the shops file it: group and leaf."""
    styles: tuple[str, ...]
    material: str
    price: int
    """A typical regular price, in whole hryvnias."""
    sizes: tuple[str, ...] = LETTERS
    women_only: bool = False


KINDS: dict[str, Kind] = {
    "tshirt": Kind(
        "T-shirt", ("Clothing", "T-shirts"), ("Boxy", "Everyday", "Striped"), "cotton", 1200
    ),
    "shirt": Kind(
        "shirt", ("Clothing", "Shirts"), ("Oxford", "Linen", "Relaxed"), "cotton poplin", 2600
    ),
    "sweater": Kind(
        "sweater", ("Clothing", "Sweaters"), ("Ribbed", "Merino", "Chunky"), "merino wool", 3400
    ),
    "hoodie": Kind(
        "hoodie", ("Clothing", "Hoodies"), ("Heavy", "Washed", "Oversized"), "fleece", 2900
    ),
    "jacket": Kind(
        "jacket", ("Clothing", "Jackets"), ("Bomber", "Light", "Waxed"), "recycled nylon", 6400
    ),
    "coat": Kind("coat", ("Clothing", "Coats"), ("Wool", "Belted", "Long"), "wool blend", 9800),
    "vest": Kind("vest", ("Clothing", "Vests"), ("Quilted", "Light", "Puffer"), "nylon", 3900),
    "dress": Kind(
        "dress",
        ("Clothing", "Dresses"),
        ("Midi", "Slip", "Pleated"),
        "viscose",
        4200,
        women_only=True,
    ),
    "skirt": Kind(
        "skirt",
        ("Clothing", "Skirts"),
        ("Pleated", "Satin", "Denim"),
        "satin",
        2700,
        women_only=True,
    ),
    "trousers": Kind(
        "trousers", ("Clothing", "Trousers"), ("Tailored", "Wide", "Cropped"), "wool", 3600
    ),
    "jeans": Kind(
        "jeans",
        ("Clothing", "Jeans"),
        ("Straight", "Loose", "Tapered"),
        "rigid denim",
        3800,
        WAISTS,
    ),
    "shorts": Kind("shorts", ("Clothing", "Shorts"), ("Running", "Linen", "Cargo"), "cotton", 1700),
    "sneakers": Kind(
        "sneakers", ("Shoes", "Sneakers"), ("Court", "Trail", "Retro"), "suede", 5200, SHOES
    ),
    "boots": Kind(
        "boots", ("Shoes", "Boots"), ("Chelsea", "Ankle", "Lined"), "leather", 7600, SHOES
    ),
    "bag": Kind(
        "bag",
        ("Accessories", "Handbags"),
        ("Tote", "Shoulder", "Mini"),
        "leather",
        5400,
        ONE_SIZE,
        women_only=True,
    ),
    "backpack": Kind(
        "backpack",
        ("Accessories", "Backpacks"),
        ("Roll-top", "City", "Trail"),
        "canvas",
        3300,
        ONE_SIZE,
    ),
    "cap": Kind(
        "cap", ("Accessories", "Caps"), ("Wool", "Washed", "Corduroy"), "cotton", 1100, ONE_SIZE
    ),
    "scarf": Kind(
        "scarf",
        ("Accessories", "Scarves"),
        ("Fringed", "Checked", "Soft"),
        "lambswool",
        1500,
        ONE_SIZE,
    ),
    "mug": Kind(
        "mug",
        ("Home", "Tableware"),
        ("Stoneware", "Speckled", "Tall"),
        "stoneware",
        650,
        ONE_SIZE,
    ),
    "cushion": Kind(
        "cushion",
        ("Home", "Towels and cushions"),
        ("Woven", "Linen", "Velvet"),
        "linen",
        1300,
        ONE_SIZE,
    ),
}
WEIGHTS = {"mug": 0.35, "cushion": 0.35, "skirt": 0.7, "bag": 0.8, "scarf": 0.6, "vest": 0.7}
# Placeholder names on purpose: nobody should mistake these for a real brand.
BRANDS = (
    "Acme Outerwear",
    "Dolor & Sit",
    "Example Supply",
    "Foobar Running",
    "Ipsum",
    "Lorem",
    "Mock Denim",
    "Null & Void",
    "Placeholder Studio",
    "Quux",
    "Sample Atelier",
    "Testwear",
)
SHOP_SIZES = {"answear_ua": 420, "modivo_ua": 360, "prm": 300, "saks85": 140, "tsum_outlet": 180}
"""Items per shop."""
TWIN_SHOPS = ("answear_ua", "prm")
TWINS = 120
"""The first items of these two shops are the same ones, at different prices."""
RUN_DAYS = (62, 48, 34, 20, 9, 0)
"""The catalog is this old at each successful run; the last one ends a moment ago."""
MY_SIZES = ["M", "42", "W32"]
FAVORITES = 10
PAGE = 60


def kinds_of(shop: str) -> tuple[str, ...]:
    if shop == "saks85":
        return tuple(kind for kind in KINDS if kind != "shorts")
    return tuple(kind for kind in KINDS if kind not in ("mug", "cushion") or shop == "answear_ua")


@dataclass(frozen=True, slots=True)
class Item:
    record: ProductRecord
    gender: Gender


def make_item(shop: str, number: int, run: int) -> Item | None:
    """The item as the shop shows it during run `run`, or None while it is not in the sale."""
    twin = shop == TWIN_SHOPS[1] and number <= TWINS
    source = TWIN_SHOPS[0] if twin else shop
    rng = random.Random(f"{source}/{number}")  # noqa: S311 (a catalog, not a secret)
    kinds = kinds_of(source)
    kind_id = rng.choices(kinds, [WEIGHTS.get(kind, 1.0) for kind in kinds])[0]
    kind = KINDS[kind_id]
    color = rng.randrange(len(COLORS))
    gender = _gender(rng, kind)
    sizes = KIDS if gender is Gender.KIDS and kind.sizes in (LETTERS, WAISTS) else kind.sizes

    # Most items are there from the start; some join later, a few leave before the last run.
    joined = rng.choices(range(len(RUN_DAYS)), [70, 6, 6, 6, 6, 6])[0]
    leaves = rng.random() < 0.04 and joined < len(RUN_DAYS) - 1
    left = rng.randint(joined + 1, len(RUN_DAYS) - 1) if leaves else len(RUN_DAYS) + 1
    regular = max(290, round(kind.price * rng.uniform(0.6, 1.7) / 50) * 50 - 1)
    deepest = rng.uniform(0.6, 0.86)
    discount = min(deepest, 0.08 + rng.betavariate(2.0, 3.4) * 0.8)
    prices = []
    for _ in range(len(RUN_DAYS) + 1):
        prices.append(max(99, round(regular * (1 - discount) / 10) * 10 - 1))
        if rng.random() < 0.22:
            discount = min(deepest, max(0.05, discount + rng.choice((0.05, 0.08, 0.12, -0.06))))
    if twin:  # the other shop has its own price for the same item
        factor = random.Random(f"twin/{number}").choice((0.84, 0.92, 1, 1.09))  # noqa: S311
        prices = [min(regular - 10, round(price * factor / 10) * 10 - 1) for price in prices]
    if not joined <= run < left:
        return None

    brand = rng.randrange(len(BRANDS))
    price = prices[run]
    lowest = min([*prices[max(joined, run - 2) : run], regular if run == joined else price])
    stock = [rng.random() for _ in sizes]
    known_ean = shop in TWIN_SHOPS and number <= TWINS
    images = [image_code(kind_id, color, number, view) for view in range(VIEWS)]
    root = {Gender.HOME: "Home", Gender.KIDS: "Kids", Gender.WOMEN: "Women"}.get(gender, "Men")
    path = [root, *kind.category] if root != "Home" else list(kind.category)
    record = ProductRecord.create(
        site=shop,
        external_id=str(number),
        url=f"https://example.com/{shop}/{number}",
        name=f"{rng.choice(kind.styles)} {kind.name}",
        subtitle=kind.material,
        brand=BrandRef(external_id=str(brand), name=BRANDS[brand]),
        color=COLORS[color][0],
        image=ImageRef(name=f"{images[0]}.jpg", version="1"),
        gallery=tuple(ImageRef(name=f"{code}.jpg", version="1") for code in images[1:]),
        categories=tuple(
            CategoryRef(external_id=external_id, name=name)
            for external_id, name in zip(_ids(path), path, strict=True)
        ),
        price_minor=price * 100,
        price_regular_minor=regular * 100,
        price_min30_minor=lowest * 100,
        available_for_buy=True,
        sizes=tuple(
            SizeRecord(
                external_id=label,
                label=label,
                variation_id=f"{number}-{label}",
                ean=f"20{number:07d}{index:04d}" if known_ean else None,
                availability=_availability(chance),
                in_stock=chance < 0.62,
            )
            for index, (label, chance) in enumerate(zip(sizes, stock, strict=True))
        ),
    )
    return Item(record, gender)


def _availability(chance: float) -> str:
    return "LAST" if chance < 0.12 else "IN_STOCK" if chance < 0.62 else "OUT_OF_STOCK"


def _gender(rng: random.Random, kind: Kind) -> Gender:
    if kind.category[0] == "Home":
        return Gender.HOME
    if kind.women_only:
        return Gender.WOMEN
    unisex = Gender.MEN | Gender.WOMEN
    return rng.choices([Gender.MEN, Gender.WOMEN, unisex, Gender.KIDS], [40, 36, 12, 12])[0]


def _ids(path: Sequence[str]) -> list[str]:
    return ["/".join(path[: i + 1]).lower() for i in range(len(path))]


def pages(shop: str, run: int) -> Iterator[tuple[Gender, list[ProductRecord]]]:
    """What the shop shows during run `run`, a page of one gender section at a time."""
    sections: dict[Gender, list[ProductRecord]] = {}
    for number in range(1, SHOP_SIZES[shop] + 1):
        if (item := make_item(shop, number, run)) is not None:
            sections.setdefault(item.gender, []).append(item.record)
    for gender, records in sections.items():
        for start in range(0, len(records), PAGE):
            yield gender, records[start : start + PAGE]


def tree(records: Sequence[ProductRecord]) -> list[CategoryNode]:
    nodes: dict[str, CategoryNode] = {}
    for record in records:
        parent = None
        for depth, category in enumerate(record.categories):
            nodes.setdefault(
                category.external_id,
                CategoryNode(
                    external_id=category.external_id,
                    name=category.name,
                    parent_external_id=parent,
                    depth=depth,
                ),
            )
            parent = category.external_id
    return list(nodes.values())


class Staging:
    """A run written page by page, like the scraper writes it."""

    def __init__(self, factory: sessionmaker[Session], run_id: int, shop: str, run: int) -> None:
        self._sink = DbRunSink(factory, run_id)
        batches = list(pages(shop, run))
        self.total = sum(len(records) for _, records in batches)
        self.pages = [
            (Segment(), number, gender, records)
            for number, (gender, records) in enumerate(batches, start=1)
        ]
        records = [record for _, batch in batches for record in batch]
        self._sink.on_category_tree(tree(records))
        plan = SegmentPlan(Segment(), count=self.total, pages=len(batches), full_pages=len(batches))
        self._sink.on_plan(self.total, [plan])

    def write(self, page: tuple[Segment, int, Gender, list[ProductRecord]]) -> None:
        segment, number, gender, records = page
        result = PageResult(count=self.total, items=tuple(records), facets=Facets(), raw="{}")
        self._sink.on_page(segment, number, gender, result)


def _finished_run(factory: sessionmaker[Session], shop: str, run: int, ended: datetime) -> None:
    repo = RunRepository(factory)
    run_id = repo.start(SITES[shop].site_info, trigger="cli" if run % 2 else "ui")
    staging = Staging(factory, run_id, shop, run)
    for page in staging.pages:
        staging.write(page)
    with session_scope(factory) as session:
        stats = finalize_run(session, run_id, deactivate=True, now=ended)
    repo.finish(run_id, "success", stats=stats.to_json())
    _date(factory, run_id, ended, minutes=2 + staging.total / 70)


def _cancelled_run(factory: sessionmaker[Session], shop: str, ended: datetime) -> None:
    repo = RunRepository(factory)
    run_id = repo.start(SITES[shop].site_info, trigger="ui")
    repo.finish(run_id, "cancelled")
    _date(factory, run_id, ended, minutes=0.6)


def _date(factory: sessionmaker[Session], run_id: int, ended: datetime, *, minutes: float) -> None:
    with session_scope(factory) as session:
        run = session.get_one(ScrapeRun, run_id)
        run.started_at = ended - timedelta(minutes=minutes)
        run.finished_at = run.updated_at = ended


def build(data_dir: Path) -> None:
    """Create `data_dir`/salevault.db: five shops, two months of runs, favorites and sizes."""
    engine = create_db_engine(sqlite_url(data_dir / "salevault.db"))
    upgrade(engine)
    factory = make_session_factory(engine, write=True)
    now = utcnow().replace(microsecond=0)
    for run, days in enumerate(RUN_DAYS):
        for offset, shop in enumerate(SHOP_SIZES):
            ended = now - timedelta(days=days, minutes=11 + 9 * (len(SHOP_SIZES) - offset))
            _finished_run(factory, shop, run, ended)
        if run == 3:
            _cancelled_run(factory, "saks85", now - timedelta(days=days - 2))
    _choices(factory)
    analyze(factory)
    engine.dispose()


def _choices(factory: sessionmaker[Session]) -> None:
    """What a user would have done meanwhile: saved sizes, and stars on items whose price moved."""
    with session_scope(factory) as session:
        update_settings(session, SettingsIn(my_sizes=MY_SIZES))
        moved = session.scalars(
            select(Product)
            .where(Product.last_price_change_run_id.is_not(None))
            .order_by(Product.id)
        ).all()
        for product in moved[:: len(moved) // FAVORITES][:FAVORITES]:
            first = session.scalars(
                select(PriceHistory)
                .where(PriceHistory.product_id == product.id)
                .order_by(PriceHistory.observed_at)
            ).first()
            if first is not None:
                session.add(
                    Favorite(
                        product_id=product.id,
                        added_at=first.observed_at + timedelta(hours=2),
                        price_at_add_minor=first.price_minor,
                    )
                )
