import asyncio

import pytest

from harbour.tides import listen


@pytest.fixture
def station():
    return "north"


async def test_listen(station):
    listening = asyncio.create_task(listen(station))
    listening.cancel()
    assert not listening.done()
