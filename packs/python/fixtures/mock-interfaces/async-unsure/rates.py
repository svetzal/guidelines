"""Reads the rate for a zone from whatever holds it."""

from typing import Protocol


class RateSource(Protocol):
    async def rate(self, zone: str) -> int: ...


async def doubled(zone: str, source: RateSource) -> int:
    return 2 * await source.rate(zone)
