"""Reads two rates at the same time."""

import asyncio


async def read(zone: str) -> int:
    await asyncio.sleep(0)
    return len(zone)


class Reader:
    def start(self) -> None:
        self.near = asyncio.create_task(read("domestic"))
        self.far = asyncio.create_task(read("overseas"))

    async def total(self) -> int:
        return await self.near + await self.far


async def first() -> int:
    near = asyncio.create_task(read("domestic"))
    far = asyncio.create_task(read("overseas"))
    try:
        return await near
    finally:
        far.cancel()
