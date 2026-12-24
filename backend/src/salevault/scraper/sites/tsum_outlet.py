"""Adapter for TSUM Outlet (outlet.tsum.ua): the GraphQL API its storefront reads.

The shop runs Magento 2 with a storefront rendered in the browser: its pages hold no products,
the page's script loads them from `/graphql`, which the shop's robots.txt allows. Every request
of the storefront carries an `Api-Key` header made from the current time and a constant in its
script. The adapter makes the same header; it reads the constant from the script at the start of
each run and never stores it. See docs/decisions/0011-reading-tsum-outlet.md.
"""

import base64
import hashlib
import hmac
import logging
import re
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from decimal import Decimal
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from salevault.domain.discounts import to_minor
from salevault.domain.models import (
    BrandRef,
    CategoryRef,
    Gender,
    ImageRef,
    ProductRecord,
    SizeRecord,
)
from salevault.scraper.base import (
    DEFAULT_COVERAGE,
    Coverage,
    Facets,
    HttpResponse,
    PageResult,
    Segment,
    SiteInfo,
    Transport,
    TransportMode,
)
from salevault.scraper.errors import ContractError, ScrapeError
from salevault.scraper.sites.common import (
    ItemNormalizer,
    check_start_status,
    raise_for_status,
    short,
)

log = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class TsumSection:
    """A top-level category of the outlet's menu, e.g. women (692)."""

    category_id: int
    gender: Gender


@dataclass(frozen=True, slots=True)
class TsumOutletConfig:
    code: str
    display_name: str
    origin: str
    store: str
    """The store view the storefront names in its requests, e.g. "outlet_ua" (Ukrainian)."""
    sections: Mapping[str, TsumSection]
    """Together they hold everything the outlet's menu leads to."""
    currency: str = "UAH"
    concurrency: int = 1
    delay_range_s: tuple[float, float] = (1.0, 1.6)
    coverage: Coverage = DEFAULT_COVERAGE
    headless: bool = False
    transport: TransportMode = "auto"
    image_host: str = "https://cdn.tsum.ua"
    thumb_width: int = 560

    def image_urls(self, name: str, version: str) -> tuple[str, str]:
        """`name` is the picture's path in the shop's media folder, e.g. "0/0/00123_1_1.jpg"."""
        url = f"{self.image_host}{_MEDIA}{name}"
        return f"{url}?width={self.thumb_width}", url

    @property
    def site_info(self) -> SiteInfo:
        return SiteInfo(
            code=self.code, name=self.display_name, origin=self.origin, currency=self.currency
        )


_MEDIA = "/media/catalog/product/"

_FIELDS = """
    total_count
    page_info { current_page page_size }
    items {
      sku name url_key url_suffix canonical_category_path
      brand_eav { label }
      small_image { url }
      media_gallery { url }
      available_to_buy { is_available }
      variations { attribute_code values { label uid is_last_item_qty out_of_stock_label } }
      price_range {
        minimum_price { regular_price { value currency } final_price { value currency } }
      }
    }
"""
_QUERY = (
    "query GetCategoryProducts($id: Int!, $filter: ProductAttributeFilterInput, "
    "$pageSize: Int!, $page: Int!) {\n"
    "  products(categoryId: $id, filter: $filter, pageSize: $pageSize, currentPage: $page) {"
    f"{_FIELDS}  }}\n}}"
)


class _Raw(BaseModel):
    model_config = ConfigDict(extra="ignore", frozen=True)


class RawMoney(_Raw):
    value: Decimal
    currency: str


class RawPrice(_Raw):
    regular_price: RawMoney
    final_price: RawMoney


class RawPriceRange(_Raw):
    minimum_price: RawPrice


class RawLabel(_Raw):
    label: str = Field(min_length=1)


class RawImage(_Raw):
    url: str


class RawSize(_Raw):
    label: str = Field(min_length=1)
    uid: str
    is_last_item_qty: bool | None = None
    out_of_stock_label: str | None = None
    """Set for a size that is sold out."""


class RawVariation(_Raw):
    attribute_code: str
    values: list[RawSize]


class RawAvailability(_Raw):
    is_available: bool


class RawItem(_Raw):
    sku: str = Field(min_length=1, max_length=64)
    name: str = Field(min_length=1)
    url_key: str = Field(min_length=1)
    url_suffix: str | None = None
    canonical_category_path: list[str] | None = None
    brand_eav: RawLabel
    small_image: RawImage | None = None
    media_gallery: list[RawImage] | None = None
    available_to_buy: RawAvailability
    variations: list[RawVariation] | None = None
    price_range: RawPriceRange


class RawPageInfo(_Raw):
    current_page: int
    page_size: int


class RawProducts(_Raw):
    total_count: int
    page_info: RawPageInfo
    items: list[dict[str, Any]]


class RawData(_Raw):
    products: RawProducts


class RawAnswer(_Raw):
    """GraphQL reports errors with status 200, next to `data: null`."""

    data: RawData


_CLIENT_SCRIPT = re.compile(r'<script[^>]+src="(/client\.[0-9a-f]+\.js)"')
_KEY_CONSTANT = re.compile(
    r'\("([0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12})"\)\s*return\s*\{\s*headers:'
)


def request_key(constant: str, now: float) -> str:
    """The storefront's `Api-Key` header: the time and its keyed hash, in base64."""
    seconds = str(int(now))
    digest = hmac.new(constant.encode(), seconds.encode(), hashlib.sha256).hexdigest()
    return base64.b64encode(f"{seconds}:{digest}".encode()).decode()


class TsumOutletAdapter:
    page_size = 60
    max_pages = 500
    """No cap known; the biggest section has about 32 pages. Guards against a runaway plan."""

    def __init__(
        self,
        config: TsumOutletConfig,
        transport: Transport,
        *,
        clock: Callable[[], float] = time.time,
    ) -> None:
        self.config = config
        self.code = config.code
        self._transport = transport
        self._clock = clock
        self._normalize_items = ItemNormalizer()
        self._constant: str | None = None

    async def warm_up(self) -> None:
        """Open the home page and its script, like a visitor's browser does."""
        if self._constant is not None:
            return
        home = f"{self.config.origin}/"
        page = await self._open(home)
        script = _CLIENT_SCRIPT.search(page.text)
        if script is None:
            raise ContractError("The home page does not name its script", raw=page.text)
        code = await self._open(self.config.origin + script[1])
        constant = _KEY_CONSTANT.search(code.text)
        if constant is None:
            raise ContractError("The storefront makes its request header in another way")
        self._constant = constant[1]

    async def _open(self, url: str) -> HttpResponse:
        try:
            response = await self._transport.get(url)
        except Exception as exc:  # navigation timeouts, DNS, browser errors
            raise ScrapeError(f"Could not open {url}: {exc}") from exc
        check_start_status(response.status, url)
        return response

    def variables(self, segment: Segment, page: int) -> dict[str, object]:
        """A section by its category; without one, all sections together (for the total: an item
        that is in two of them counts once)."""
        if segment.price is not None:
            raise ValueError("TSUM Outlet segments are not filtered by price")
        sections = self.config.sections
        chosen: dict[str, object] = {"pageSize": self.page_size, "page": page}
        if segment.sex is not None:
            return {"id": sections[segment.sex].category_id, "filter": {}, **chosen}
        ids = [str(section.category_id) for section in sections.values()]
        return {"id": int(ids[0]), "filter": {"category_id": {"in": ids}}, **chosen}

    async def fetch_page(self, segment: Segment, page: int) -> PageResult:
        await self.warm_up()
        assert self._constant is not None  # noqa: S101 (warm_up sets it or raises)
        response = await self._transport.post_json(
            "/graphql",
            {"query": _QUERY, "variables": self.variables(segment, page)},
            {
                "store": self.config.store,
                "Api-Key": request_key(self._constant, self._clock()),
            },
        )
        return self.parse_page(response, page)

    def parse_page(self, response: HttpResponse, page: int = 1) -> PageResult:
        raise_for_status(response)
        text = response.text
        try:
            products = RawAnswer.model_validate_json(text).data.products
        except ValidationError as exc:
            raise ContractError(f"Unexpected answer: {short(text)}", raw=text) from exc
        info = products.page_info
        if (info.current_page, info.page_size) != (page, self.page_size):
            raise ContractError(
                f"Asked for page {page} of {self.page_size} items, got page {info.current_page} "
                f"of {info.page_size}",
                raw=text,
            )
        items, invalid = self._normalize_items(
            products.items,
            lambda item: self.normalize(RawItem.model_validate(item)),
            raw=text,
        )
        return PageResult(
            count=products.total_count,
            items=items,
            facets=Facets(),
            raw=text,
            invalid_items=invalid,
        )

    def root_segments(self, root: PageResult) -> list[Segment]:
        return [Segment(sex=code) for code in self.config.sections]

    def gender_of(self, segment: Segment) -> Gender:
        if segment.sex is None:
            return Gender(0)
        return self.config.sections[segment.sex].gender

    def normalize(self, item: RawItem) -> ProductRecord:
        price = item.price_range.minimum_price
        for money in (price.regular_price, price.final_price):
            if money.currency != self.config.currency:
                raise ValueError(f"Unexpected currency {money.currency}")
        if price.final_price.value <= 0:
            raise ValueError("The item has no price")
        brand = " ".join(item.brand_eav.label.split())
        images = _images(item, self.config.image_host + _MEDIA)
        sizes = _sizes(item.variations or [])
        available = item.available_to_buy.is_available
        # The shop rounds its percent to steps of 5 (a third off is shown as 35%), so the percent
        # is the exact one here, truncated like the default.
        return ProductRecord.create(
            site=self.code,
            external_id=item.sku,
            url=f"{self.config.origin}/{item.url_key}{item.url_suffix or ''}",
            name=" ".join(item.name.split()),
            subtitle=None,
            brand=BrandRef(external_id=brand, name=brand),
            color=None,  # the API has only the color's number
            image=images[0] if images else None,
            gallery=images,
            categories=_categories(item.canonical_category_path or []),
            price_minor=to_minor(price.final_price.value),
            price_regular_minor=to_minor(price.regular_price.value),
            price_min30_minor=None,
            available_for_buy=available and (not sizes or any(s.in_stock for s in sizes)),
            sizes=sizes,
        )


def _categories(path: list[str]) -> tuple[CategoryRef, ...]:
    """The item's path in the menu. It has names only, so a category's id is its whole path."""
    names = [" ".join(name.split()) for name in path]
    return tuple(
        CategoryRef(external_id="/".join(names[: depth + 1]), name=name)
        for depth, name in enumerate(names)
    )


def _images(item: RawItem, base: str) -> tuple[ImageRef, ...]:
    pictures = [item.small_image] if item.small_image else []
    refs: list[ImageRef] = []
    for picture in [*pictures, *(item.media_gallery or [])]:
        url = picture.url.partition("?")[0]
        if not url.startswith(base):
            log.debug("Ignoring an image URL of an unknown shape: %s", picture.url)
            continue
        ref = ImageRef(name=url.removeprefix(base), version="")
        if ref not in refs:
            refs.append(ref)
    return tuple(refs)


def _sizes(variations: list[RawVariation]) -> tuple[SizeRecord, ...]:
    sizes: list[SizeRecord] = []
    for variation in variations:
        if not variation.attribute_code.startswith("size"):
            continue
        for value in variation.values:
            if value.out_of_stock_label:
                availability = "OUT_OF_STOCK"
            else:
                availability = "LAST" if value.is_last_item_qty else "IN_STOCK"
            sizes.append(
                SizeRecord(
                    external_id=value.uid,
                    label=value.label.strip(),
                    variation_id=value.uid,
                    ean=None,
                    availability=availability,
                    in_stock=availability != "OUT_OF_STOCK",
                )
            )
    return tuple(sizes)
