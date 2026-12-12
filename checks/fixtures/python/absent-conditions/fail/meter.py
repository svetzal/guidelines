"""Reads meters, and has one fault for each check."""

import asyncio
import time
from dataclasses import dataclass
from typing import List

import httpx

LOW, HIGH = 0.12, 0.31


@dataclass
class Reading:
    units: int


def cost(units, seen=[]):
    seen.append(units)
    if units < 0:
        raise Exception("a meter does not count down")
    return units * (LOW if units < 100 else HIGH)


async def read(url) -> List[Reading]:
    client = httpx.AsyncClient()
    time.sleep(1)
    try:
        response = await client.get(url)
    except:
        return []
    return [Reading(units) for units in response.json()]


async def read_soon(url):
    asyncio.create_task(read(url))
