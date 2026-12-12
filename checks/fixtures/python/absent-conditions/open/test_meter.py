import asyncio

import pytest
from meter import Meter, cost


class FakeLine:
    name = "hall"


def test_refuses_a_negative_count():
    with pytest.raises(ValueError):
        cost(-1)


def test_gives_the_label_of_the_line():
    asyncio.run(Meter(FakeLine()).label())
