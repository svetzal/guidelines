import asyncio

import pytest

from harbour.tides import listen, render


@pytest.fixture
def station():
    return "north"


class DescribeListen:
    async def should_end_when_it_is_cancelled(self, station):
        listening = asyncio.create_task(listen(station))
        await asyncio.sleep(0)

        listening.cancel()

        with pytest.raises(asyncio.CancelledError):
            await listening


class DescribeRender:
    def should_give_one_digit(self):
        assert render(2.34) == "2.3 m"
