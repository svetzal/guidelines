import asyncio
import time

import httpx


def rest():
    time.sleep(1)


async def tide_at(station: str) -> dict:
    client = httpx.AsyncClient(timeout=None)
    rest()
    response = await client.get(f"https://tides.example/{station}")
    return response.json()


async def tides(stations: list) -> None:
    for station in stations:
        task = asyncio.create_task(tide_at(station))
        print(task.get_name())


async def listen(station: str) -> None:
    try:
        await asyncio.sleep(60)
    except asyncio.CancelledError:
        print(f"no longer listening to {station}")
