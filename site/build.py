#!/usr/bin/env python3
"""Build the static intent atlas site from every craftsperson intent record.

Stdlib only (requires Python 3.11+ for tomllib). Reads every intent record,
distills the fields the atlas presents, injects them into site/template.html,
and writes the finished page to _site/index.html for GitHub Pages.

Usage: python site/build.py [--out DIR]
"""

import argparse
import datetime
import json
import re
import sys
import tomllib
from pathlib import Path

from claims import words

ROOT = Path(__file__).resolve().parent.parent
INTENTS_DIR = ROOT / "intents"
PACKS_DIR = ROOT / "packs"
TEMPLATE = ROOT / "site" / "template.html"

ECOSYSTEM_RE = re.compile(r"plugins/([a-z-]+)-ecosystem/")


def load_intent(path: Path) -> dict:
    with path.open("rb") as f:
        record = tomllib.load(f)
    ecosystems = sorted(
        {
            m.group(1)
            for p in record.get("scope", {}).get("paths", [])
            if (m := ECOSYSTEM_RE.match(p))
        }
    )
    collection = path.parent.relative_to(INTENTS_DIR).as_posix()
    return {
        "key": f"{collection}/{path.stem}",
        "slug": path.stem,
        "id": record["id"],
        "collection": collection,
        "kind": "general" if collection == "craftsperson" else "specialization",
        "title": record["title"],
        "category": record["category"],
        "tags": record.get("tags", []),
        "relations": [
            {
                "type": relation.get("type", "related-to"),
                "target": relation["target"],
            }
            for relation in record.get("relations", [])
        ],
        "confidence": record.get("confidence"),
        "status": record.get("status"),
        "capability": record.get("capability", ""),
        "threat": words(record, "threat"),
        "expectation": words(record, "expectation"),
        "strategy": record.get("strategy", ""),
        "tradeoff": words(record, "tradeoff"),
        "evidence": [evidence_entry(entry) for entry in record.get("evidence", [])],
        "ecosystems": ecosystems,
        "examples": {
            lang: {"good": ex.get("good", ""), "bad": ex.get("bad", "")}
            for lang, ex in record.get("examples", {}).items()
        },
    }


def evidence_entry(entry: dict) -> dict:
    return {
        "type": entry.get("type", ""),
        "description": entry.get("description", ""),
        "required": bool(entry.get("required")),
    }


def add_pack_checks(intents: list[dict]) -> None:
    """Show what each language pack checks of a general intent as evidence of it."""
    by_key = {intent["key"]: intent for intent in intents}
    for path in sorted(PACKS_DIR.glob("*/pack.toml")):
        for check in tomllib.loads(path.read_text())["checks"]:
            if check["intent"] not in by_key:
                sys.exit(f"{path} checks an unknown intent: {check['intent']}")
            by_key[check["intent"]]["evidence"].append(evidence_entry(check))


def build(out_dir: Path) -> Path:
    paths = sorted(INTENTS_DIR.rglob("*.toml"))
    intents = [load_intent(path) for path in paths]
    if not intents:
        sys.exit(f"no intent records found in {INTENTS_DIR}")
    add_pack_checks(intents)
    keys = {intent["key"] for intent in intents}
    dangling = [
        f"{intent['key']} -> {relation['target']}"
        for intent in intents
        for relation in intent["relations"]
        if relation["target"] not in keys
    ]
    if dangling:
        sys.exit("dangling intent relationships:\n" + "\n".join(dangling))

    # `</` would terminate the inline <script> early if it ever appeared in data
    data = json.dumps(intents, separators=(",", ":")).replace("</", "<\\/")
    hljs = "\n".join(
        (ROOT / "site" / "vendor" / name).read_text()
        for name in ("highlight.min.js", "clojure.min.js", "elixir.min.js")
    )
    d3 = (ROOT / "site" / "vendor" / "d3.min.js").read_text()
    if "</script" in hljs.lower():
        sys.exit("vendored highlight.js would terminate the inline script tag")
    if "</script" in d3.lower():
        sys.exit("vendored D3 would terminate the inline script tag")
    template = TEMPLATE.read_text()
    for marker in ("/*__DATA__*/", "/*__HLJS__*/", "/*__D3__*/", "__BUILT__"):
        if marker not in template:
            sys.exit(f"template is missing the {marker} marker")
    page = (
        template.replace("/*__DATA__*/", data)
        .replace("/*__HLJS__*/", hljs)
        .replace("/*__D3__*/", d3)
        .replace("__BUILT__", datetime.date.today().isoformat())
    )

    out_dir.mkdir(parents=True, exist_ok=True)
    out = out_dir / "index.html"
    out.write_text(page)
    print(f"{len(intents)} intents -> {out}")
    return out


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=ROOT / "_site")
    build(parser.parse_args().out)
