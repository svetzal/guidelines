from contextlib import suppress
from pathlib import Path


def names(path: Path) -> list[str]:
    try:
        return path.read_text().splitlines()
    except BaseException:
        return []


def forget(path: Path) -> None:
    with suppress(Exception):
        path.unlink()


def count(boats: list[str]) -> int:
    return len(boats)  # noqa: FURB123
