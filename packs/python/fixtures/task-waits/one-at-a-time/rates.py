"""Reads two rates at the same time."""

import asyncio


async def read(zone: str) -> int:
    await asyncio.sleep(0)
    return len(zone)


async def both() -> int:
    near = asyncio.create_task(read("domestic"))
    far = asyncio.create_task(read("overseas"))
    return await near + await far


async def total(zones: list[str]) -> int:
    tasks = [asyncio.create_task(read(zone)) for zone in zones]
    found = 0
    for task in tasks:
        found += await task
    return found
