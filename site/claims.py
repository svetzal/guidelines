"""What an intent record says, with the words of the claims it shares.

A record's threat, expectation or tradeoff is its own text, or names a file
under claims/ as `{ claim = "<folder>/<slug>" }`. intents/README.md has the format.
"""

import tomllib
from pathlib import Path

CLAIMS_DIR = Path(__file__).resolve().parent.parent / "claims"


def _claim(key: str) -> dict:
    with (CLAIMS_DIR / f"{key}.toml").open("rb") as handle:
        return tomllib.load(handle)


def words(record: dict, field: str) -> str:
    """The text of a threat, an expectation or a tradeoff, shared or not."""
    value = record.get(field, "")
    return value if isinstance(value, str) else _claim(value["claim"])["text"]


def own_words(record: dict, field: str, key: str) -> str:
    """The same, in the words the record had before it shared a claim.

    They are closer to the record's own subject. `key` is the key of the record.
    """
    value = record.get(field, "")
    if isinstance(value, str):
        return value
    claim = _claim(value["claim"])
    return next(
        (entry["was"] for entry in claim.get("reworded", []) if entry["intent"] == key),
        claim["text"],
    )
