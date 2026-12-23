"""Run with: uv run --no-project --with pytest pytest -q -p no:cacheprovider test_starter.py"""

import pytest

from starter import UserError, shopping_total


def test_the_total_counts_every_item_and_its_quantity():
    result = shopping_total([{"name": "Flour", "price": 4.25, "quantity": 2}, {"name": "Salt", "price": 1.5}])
    assert result["total"] == 10.0
    assert result["items"][1] == {"name": "Salt", "price": 1.5, "quantity": 1}


@pytest.mark.parametrize("entries", [None, [], "Flour", ["Flour"], [{"price": 1}]])
def test_a_list_without_named_items_is_refused(entries):
    with pytest.raises(UserError):
        shopping_total(entries)


@pytest.mark.parametrize("price", [None, "4.25", -1, True, float("nan"), float("inf")])
def test_a_price_that_is_not_an_amount_is_refused_by_name(price):
    with pytest.raises(UserError, match="Flour"):
        shopping_total([{"name": "Flour", "price": price}])
