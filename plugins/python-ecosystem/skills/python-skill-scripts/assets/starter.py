#!/usr/bin/env -S uv run --locked --script
# /// script
# requires-python = ">=3.13,<3.14"
# dependencies = ["pyyaml>=6,<7"]
# ///
"""Total a shopping list. Replace this example with your own commands.

  starter.py check list.yaml                 check the list; writes nothing
  starter.py export list.yaml -o total.json  save the items and their total

A list is YAML, one item per entry: {name: Flour, price: 4.25, quantity: 2}
"""

import argparse
import json
import sys
from pathlib import Path


class UserError(Exception):
    """A problem the user can fix; the message says how."""


# Decisions: plain data in, plain data out


def shopping_total(entries) -> dict:
    """Check every item, then add them up."""
    if not isinstance(entries, list) or not entries:
        raise UserError("The list needs at least one item, such as: - {name: Flour, price: 4.25, quantity: 2}")
    items = []
    for position, entry in enumerate(entries, 1):
        if not isinstance(entry, dict) or not isinstance(entry.get("name"), str):
            raise UserError(f"Item {position} needs a name.")
        price, quantity = entry.get("price"), entry.get("quantity", 1)
        if not is_amount(price) or not is_amount(quantity):
            raise UserError(f"{entry['name']} needs a price and quantity that are numbers, 0 or more.")
        items.append({"name": entry["name"], "price": price, "quantity": quantity})
    return {"items": items, "total": round(sum(item["price"] * item["quantity"] for item in items), 2)}


def is_amount(value) -> bool:
    # In Python, True and False are also integers.
    return isinstance(value, (int, float)) and not isinstance(value, bool) and 0 <= value < float("inf")


# Files


def read_list(path: Path):
    import yaml

    try:
        return yaml.safe_load(path.read_text(encoding="utf-8"))
    except OSError as error:
        raise UserError(f"Cannot read {path}: {error.strerror}.") from error
    except UnicodeDecodeError as error:
        raise UserError(f"{path} is not UTF-8 text. Save it again as UTF-8.") from error
    except yaml.YAMLError as error:
        raise UserError(f"{path} is not valid YAML: {error}") from error


def write_json(path: Path, result: dict, force: bool):
    if path.exists() and not force:
        raise UserError(f"{path} already exists. Choose another name, or add --force to replace it.")
    partial = path.with_name(f".{path.name}.partial")
    try:
        partial.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        partial.replace(path)
    except OSError as error:
        raise UserError(f"Cannot write {path}: {error.strerror}.") from error
    finally:
        partial.unlink(missing_ok=True)


# Commands


def say(message: str):
    print(message, file=sys.stderr, flush=True)


def check(args) -> dict:
    result = shopping_total(read_list(args.list))
    say(f"{len(result['items'])} items, total {result['total']:.2f}")
    return result


def export(args) -> dict:
    result = shopping_total(read_list(args.list))
    write_json(args.output, result, args.force)
    say(f"Saved {args.output}")
    return {**result, "file": str(args.output.resolve())}


def parse(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    shared = argparse.ArgumentParser(add_help=False)
    shared.add_argument("list", type=Path, help="YAML file of items")
    shared.add_argument("--json", action="store_true", help="print the result as JSON on standard output")
    commands = parser.add_subparsers(required=True, metavar="COMMAND")

    def add(name, action, help_text):
        command = commands.add_parser(name, help=help_text, description=help_text, parents=[shared])
        command.set_defaults(action=action)
        return command

    add("check", check, "Check a list; writes nothing")
    saving = add("export", export, "[Mutates] Save the items and their total as JSON")
    saving.add_argument("-o", "--output", type=Path, required=True, help="file to write")
    saving.add_argument("--force", action="store_true", help="replace the file if it exists")
    return parser.parse_args(argv)


def main() -> int:
    args = parse()
    try:
        result = args.action(args)
    except UserError as error:
        say(f"Error: {error}")
        return 1
    except KeyboardInterrupt:
        say("Stopped.")
        return 130
    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
