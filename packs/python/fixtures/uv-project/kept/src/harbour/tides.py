"""How high the water is."""

import asyncio

import httpx
from pydantic import BaseModel, ConfigDict


class Tide(BaseModel):
    model_config = ConfigDict(frozen=True)

    height: float


async def tide_at(client: httpx.AsyncClient, station: str) -> Tide:
    async with asyncio.timeout(5):
        response = await client.get(f"https://tides.example/{station}")
    return Tide.model_validate(response.json())


async def tides(stations: list[str]) -> list[Tide]:
    async with httpx.AsyncClient(timeout=5) as client, asyncio.TaskGroup() as group:
        tasks = [group.create_task(tide_at(client, station)) for station in stations]
    return [task.result() for task in tasks]


async def listen(station: str) -> None:
    try:
        await asyncio.sleep(60)
    except asyncio.CancelledError:
        print(f"no longer listening to {station}")
        raise


def render(height: float) -> str:
    return f"{height:.1f} m"  # noqa: UP032 the older form is in the documents of the port
