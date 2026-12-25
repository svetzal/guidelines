"""Reads two rates at the same time."""

import asyncio


async def read(zone: str) -> int:
    await asyncio.sleep(0)
    return len(zone)


async def both() -> int:
    near = asyncio.create_task(read("domestic"))
    far = asyncio.create_task(read("overseas"))
    return sum(await asyncio.gather(near, far))


async def total(zones: list[str]) -> int:
    async with asyncio.TaskGroup() as group:
        tasks = [group.create_task(read(zone)) for zone in zones]
    return sum(task.result() for task in tasks)
