import httpx
import pytest

from harbour.tides import tide_at

pytestmark = pytest.mark.integration


class DescribeTideAt:
    async def should_read_the_height_of_the_water(self):
        async with httpx.AsyncClient(timeout=5) as client:
            tide = await tide_at(client, "north")

        assert -20 < tide.height < 20
