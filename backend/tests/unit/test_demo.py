from xml.etree import ElementTree

import pytest

from demo.catalog import KINDS, SHOP_SIZES, make_item
from demo.drawings import IMAGE_CODE, draw, image_code
from salevault.domain.taxonomy import categorize


def test_every_kind_has_a_category_of_its_own() -> None:
    leaves = {
        name: categorize([*reversed(kind.category), "Women"], [f"{kind.styles[0]} {kind.name}"])
        for name, kind in KINDS.items()
    }

    assert not [name for name, leaf in leaves.items() if leaf.endswith("other")]
    assert len(set(leaves.values())) == len(KINDS)


@pytest.mark.parametrize("kind", KINDS)
def test_every_kind_is_drawn_from_three_sides(kind: str) -> None:
    pictures = {draw(image_code(kind, 0, 7, view)) for view in range(3)}

    assert len(pictures) == 3
    for picture in pictures:
        assert ElementTree.fromstring(picture).tag.endswith("svg")  # noqa: S314 (our own)


@pytest.mark.parametrize("shop", SHOP_SIZES)
def test_an_item_is_the_same_every_time(shop: str) -> None:
    item = make_item(shop, 11, 0)

    assert item == make_item(shop, 11, 0)
    if item and item.record.image:
        assert IMAGE_CODE.search(item.record.image.name)
