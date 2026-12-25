"""Does the same without the faults."""

import json
from collections.abc import Sequence


def total(rates: Sequence[int] = ()) -> int:
    return sum(rates)


def read(name: str) -> "Rates":
    with open(name) as stream:
        return json.load(stream)


def read_again(name: str, before: "Rates | None" = None) -> "Rates":
    try:
        return before or read(name)
    except OSError:
        print(f"no rates in {name}")
        raise


class Rates(dict): ...
