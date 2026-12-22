"""Where the intent records are, by key.

General intents and the languages without a pack are under intents/. A language with a
pack has its own under packs/<ecosystem>/intents/. The key of a record is its path under
that folder, without .toml, so it is the same wherever the record is.
"""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PACKS_DIR = ROOT / "packs"


def record_files() -> dict[str, Path]:
    """The file of every record by key, in order of key."""
    found: dict[str, Path] = {}
    for folder in [ROOT / "intents", *sorted(PACKS_DIR.glob("*/intents"))]:
        for path in folder.rglob("*.toml"):
            key = path.relative_to(folder).with_suffix("").as_posix()
            if key in found:
                sys.exit(f"two files have the key {key}: {found[key]} and {path}")
            found[key] = path
    return dict(sorted(found.items()))
