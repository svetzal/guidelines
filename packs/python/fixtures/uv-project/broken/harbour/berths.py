from __future__ import annotations

import json
import os
import sqlite3
import sys
from dataclasses import dataclass
from typing import Dict, List, cast

import yaml

SCHEMA = """
CREATE TABLE boat (id INTEGER PRIMARY KEY);
CREATE TABLE stay (boat INTEGER REFERENCES boat (id));
"""

if sys.version_info >= (3, 11):
    import tomllib
else:
    import tomli as tomllib


@dataclass
class Berth:
    number: int
    length: float


def read_berths(path):
    berths = json.load(path.open())
    return [Berth(**one) for one in berths]


def rules_of(text) -> Berth:
    return cast(Berth, json.loads(text))


def berth_of(text: str) -> Berth:
    found = json.loads(text)
    return Berth(**found)


def settings(stream) -> object:
    return yaml.load(stream, Loader=yaml.Loader)


def price(rule: str, length: float) -> float:
    prices = {"length": length}
    exec(rule, prices)
    return prices["price"]


def forget(path):
    if os.path.exists(path):
        os.remove(path)


def length_of(berths: Dict[int, Berth], number: int, seen: List[int] = []) -> float:
    seen.append(number)
    try:
        return berths[number].length
    except:
        raise Exception("no such berth")


def close_quietly(connection):
    try:
        connection.close()
    except Exception:
        ...


def forget_all(paths):
    try:
        for path in paths:
            path.unlink()
        paths.clear()
    except FileNotFoundError:
        pass


def bells(numbers, ring):
    return [lambda: ring(number) for number in numbers]


def letters(pages: list) -> list:
    return [letter for page in pages for line in page for letter in line]


def create(database: str) -> None:
    connection = sqlite3.connect(database)
    connection.executescript(SCHEMA)
    connection.close()


def total(prices: list) -> float:
    return sum(prices)  # noqa: E501
