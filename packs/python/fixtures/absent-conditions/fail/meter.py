"""Reads meters, and has one fault for each check."""

from __future__ import annotations

import asyncio
import time
from dataclasses import dataclass

import httpx

LOW, HIGH = 0.12, 0.31


@dataclass
class Reading:
    units: int


def cost(units):
    if units < 0:
        raise Exception("a meter does not count down")
    return units * (LOW if units < 100 else HIGH)


def rest():
    time.sleep(1)


async def read(url) -> list[Reading]:
    client = httpx.AsyncClient()
    rest()
    try:
        response = await client.get(url)
    except ValueError:
        return []
    return [Reading(units) for units in response.json()]


async def read_soon(url):
    task = asyncio.create_task(read(url))
    print(task.get_name())
