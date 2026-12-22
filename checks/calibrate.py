#!/usr/bin/env python3
"""Calibration gate for the validators of every pack, and those under checks/.

A validator that cannot fail measures nothing. Every validator ships with
workspace fixtures it is expected to pass and to not pass, and this gate runs
each one exactly the way the verifier does — the entry point's absolute path,
`--workspace <fixture> --config <json-file>`, from the repository root — and
asserts the verdict `expected.json` records. Each run happens twice and the two
stdouts must be byte-identical, which is where the determinism rule is enforced.

    python3 checks/calibrate.py

Exit 0 when every row is green; 1 on any mismatch, crash, non-deterministic
output, validator without fixtures, or validator whose fixtures do not expect both
a good arm (followed, or nothing found wrong) and a refuted one. Standard library
only.
"""

import json
import os
import pathlib
import subprocess
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parent.parent
CHECKS = ROOT / "checks"
PACKS = ROOT / "packs"
NOT_LANGUAGES = {"fixtures", "lib"}


def entry_points(directory):
    """`{slug: path}` for every executable file directly in the folder."""
    if not directory.is_dir():
        return {}
    return {
        path.stem: path
        for path in sorted(directory.iterdir())
        if path.is_file() and os.access(path, os.X_OK)
    }


def homes():
    """`{language: (folder of entry points, folder of fixture sets)}`: those of the
    packs, and those of the languages under checks/ that have no pack yet."""
    found = {
        pack.name: (pack / "checks", pack / "fixtures")
        for pack in PACKS.iterdir()
        if (pack / "checks").is_dir()
    }
    for directory in CHECKS.iterdir():
        if directory.name in NOT_LANGUAGES or not entry_points(directory):
            continue
        if directory.name in found:
            sys.exit(f"{directory} has checks, and so does the pack of {directory.name}")
        found[directory.name] = (directory, CHECKS / "fixtures" / directory.name)
    return dict(sorted(found.items()))


def validators():
    """`{language: {slug: entry point}}` for every executable among the entry points."""
    found = {language: entry_points(folder) for language, (folder, _) in homes().items()}
    return {language: entries for language, entries in found.items() if entries}


def fixture_sets(language):
    """Every fixture set of the language: a folder holding an expected.json."""
    base = homes()[language][1]
    if not base.is_dir():
        return []
    sets = []
    for directory in sorted(base.iterdir()):
        expected = directory / "expected.json"
        if expected.is_file():
            sets.append((directory, json.loads(expected.read_text(encoding="utf-8"))))
    return sets


def invoke(entry, workspace, config_path):
    """One validator run, exactly as the verifier performs it."""
    return subprocess.run(
        [str(entry), "--workspace", str(workspace), "--config", str(config_path)],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
    )


def state(verdict):
    """The four-state reading of a verdict, matching the verifier's table."""
    if not verdict.get("applicable", False):
        return "n/a"
    if verdict.get("followed", False) is None:
        return "unproven"
    return "pass" if verdict.get("followed") else "fail"


# An arm in one of these states is the good one of its set.
GOOD = {"pass", "unproven"}


def malformed(verdict):
    """What breaks the rules of an unproven verdict, or None."""
    if state(verdict) != "unproven":
        return "to_judge without null" if "to_judge" in verdict else None
    for question in verdict.get("to_judge", []):
        if not question["text"].strip() or not question["locations"]:
            return "to_judge without text or places"
    if not any(line.strip() for line in verdict.get("evidence", [])):
        return "null without evidence"
    if verdict.get("locations") != []:
        return "null with locations"
    return None


def describe(expectation):
    if "unchecked" in expectation:
        return "unchecked"
    return state(expectation) if "applicable" in expectation else "?"


def calibrate_unchecked(entry, workspace, config_path, reason):
    """A row for a validator that must refuse: nonzero exit, `reason` as the
    first line of stderr, and no verdict on stdout."""
    runs = [invoke(entry, workspace, config_path) for _ in range(2)]
    deterministic = runs[0].stderr == runs[1].stderr and runs[0].returncode == runs[1].returncode
    first = runs[0]
    said = next(iter(first.stderr.splitlines()), "no stderr")
    refused = first.returncode != 0 and first.stdout == ""
    actual = "unchecked" if refused and said == reason else f"exit {first.returncode}: {said}"
    green = actual == "unchecked" and deterministic
    return "unchecked", actual, "yes" if deterministic else "NO", green


def calibrate_one(entry, workspace, config_path, expectation):
    """A row: expected, actual, deterministic, and whether it is green."""
    if "unchecked" in expectation:
        return calibrate_unchecked(entry, workspace, config_path, expectation["unchecked"])
    first = invoke(entry, workspace, config_path)
    if first.returncode != 0:
        reason = next(
            (line for line in first.stderr.splitlines() if line.strip()), "no stderr"
        )
        return describe(expectation), f"exit {first.returncode}: {reason}", "-", False
    try:
        verdict = json.loads(first.stdout)
    except json.JSONDecodeError as error:
        return describe(expectation), f"unparseable stdout: {error}", "-", False

    second = invoke(entry, workspace, config_path)
    deterministic = second.returncode == 0 and second.stdout == first.stdout
    # A missing key is not a null, so an expected null needs the key to be there.
    matched = all(
        key in verdict and verdict[key] == value for key, value in expectation.items()
    )
    fault = malformed(verdict)
    green = matched and deterministic and fault is None
    return describe(expectation), fault or state(verdict), "yes" if deterministic else "NO", green


def main():
    rows = []
    for language, entries in validators().items():
        seen = {slug: set() for slug in entries}
        for directory, expected in fixture_sets(language):
            config = expected.get("check_config", {})
            with tempfile.TemporaryDirectory() as scratch:
                config_path = pathlib.Path(scratch) / "config.json"
                config_path.write_text(json.dumps(config), encoding="utf-8")
                for slug, arms in sorted(expected.get("validators", {}).items()):
                    entry = entries.get(slug)
                    name = f"{language}/{slug}"
                    if entry is None:
                        rows.append(
                            (name, directory.name, "-", "?", "no such validator", "-", False)
                        )
                        continue
                    for arm, expectation in sorted(arms.items()):
                        workspace = directory / arm
                        if not workspace.is_dir():
                            wanted = describe(expectation)
                            missing = "fixture dir missing"
                            rows.append((name, directory.name, arm, wanted, missing, "-", False))
                            continue
                        wanted, got, deterministic, ok = calibrate_one(
                            entry, workspace, config_path, expectation
                        )
                        seen[slug].add(wanted)
                        rows.append((name, directory.name, arm, wanted, got, deterministic, ok))
        for slug, outcomes in sorted(seen.items()):
            if not outcomes:
                rows.append((f"{language}/{slug}", "-", "-", "-", "no fixtures", "-", False))
            elif not (outcomes & GOOD and "fail" in outcomes):
                reason = "fixtures do not expect both a good arm and a refuted one"
                rows.append((f"{language}/{slug}", "-", "-", "-", reason, "-", False))

    print_table(rows)
    failures = [row for row in rows if not row[-1]]
    print()
    print(f"{len(rows) - len(failures)} of {len(rows)} rows green")
    return 1 if failures else 0


def print_table(rows):
    header = ("validator", "fixture", "arm", "expected", "actual", "deterministic", "result")
    table = [header] + [tuple(row[:-1]) + ("ok" if row[-1] else "MISMATCH",) for row in rows]
    widths = [max(len(str(line[column])) for line in table) for column in range(len(header))]
    for index, line in enumerate(table):
        cells = zip(line, widths, strict=True)
        print("  ".join(str(cell).ljust(width) for cell, width in cells).rstrip())
        if index == 0:
            print("  ".join("-" * width for width in widths))


if __name__ == "__main__":
    sys.exit(main())
