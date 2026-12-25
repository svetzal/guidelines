"""Where the boats lie."""

import json
import sqlite3
from collections.abc import Callable, Iterable, Iterator
from contextlib import closing, suppress
from pathlib import Path

from pydantic import BaseModel, ConfigDict

SCHEMA = """
CREATE TABLE boat (id INTEGER PRIMARY KEY);
CREATE TABLE stay (boat INTEGER REFERENCES boat (id));
"""


class UnknownBerth(LookupError):
    """There is no berth with this number."""


class Berth(BaseModel):
    model_config = ConfigDict(frozen=True)

    number: int
    length: float


def read_berths(path: Path) -> list[Berth]:
    """The berths in a file.

    Raises:
        OSError: when the file cannot be read.
    """
    with path.open(encoding="utf-8") as stream:
        return [Berth.model_validate(one) for one in json.load(stream)]


def names_in(folder: Path, seen: set[str] | None = None) -> list[str]:
    if not folder.exists():
        print(f"{folder} is not there yet")
    known = seen or set()
    return [path.name for path in folder.glob("*.json") if path.name not in known]


def forget(path: Path) -> None:
    with suppress(FileNotFoundError):
        path.unlink()


def length_of(berths: dict[int, Berth], number: int) -> float:
    try:
        return berths[number].length
    except KeyError as error:
        raise UnknownBerth(number) from error


def free(lengths: Iterable[float], needed: float) -> Iterator[float]:
    return (length for length in lengths if length >= needed)


def bells(numbers: Iterable[int], ring: Callable[[int], None]) -> list[Callable[[], None]]:
    return [lambda number=number: ring(number) for number in numbers]


def create(database: Path) -> None:
    with closing(sqlite3.connect(database)) as connection:
        connection.execute("PRAGMA foreign_keys = ON")
        connection.executescript(SCHEMA)
