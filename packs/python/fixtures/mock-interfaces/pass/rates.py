"""Reads the rate for a zone from whatever holds it."""

from typing import Protocol


class RateSource(Protocol):
    def rate(self, zone: str) -> int: ...


def doubled(zone: str, source: RateSource) -> int:
    return 2 * source.rate(zone)
