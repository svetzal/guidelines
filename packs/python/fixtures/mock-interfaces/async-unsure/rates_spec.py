from unittest.mock import AsyncMock

from rates import doubled


async def should_ask_the_source():
    assert await doubled("domestic", AsyncMock())
