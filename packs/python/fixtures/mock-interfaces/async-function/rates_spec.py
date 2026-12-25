from unittest.mock import AsyncMock, Mock

from rates import RateSource, doubled


async def should_double_the_rate_of_the_zone():
    source = Mock(spec=RateSource)
    source.rate = AsyncMock(return_value=21)

    assert await doubled("domestic", source) == 42
