from unittest.mock import AsyncMock

import pytest
from rates import doubled


@pytest.fixture
def source():
    return AsyncMock()


async def should_double_the_rate_of_the_zone(source):
    source.rate.return_value = 21

    assert await doubled("domestic", source) == 42


async def should_ask_for_the_zone():
    source = AsyncMock()

    await doubled("domestic", source)

    source.rate.assert_awaited_once_with("domestic")
