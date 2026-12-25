"""Has faults of which Ruff refuses the common form, and passes over this one."""

import json
import typing
from collections.abc import Sequence


def total(rates: Sequence[int] = []) -> int:
    return sum(rates)


def read(name: str) -> "Rates":
    return json.load(open(name))


def read_again(name: str, before: typing.Optional["Rates"] = None) -> "Rates":
    try:
        return before or read(name)
    except:
        print(f"no rates in {name}")
        raise


class Rates(dict): ...
