#!/usr/bin/env python3
"""Validator for craftsperson/cover-edge-cases-and-failure-paths.

A test of a failure says which failure it expects, rather than accepting any.

A thin entry point: the check itself lives in ../lib/adherence/elixir_checks.py and
the invocation protocol in ../README.md.
"""

import pathlib
import sys

INTENT = "craftsperson/cover-edge-cases-and-failure-paths"
LANGUAGE = "elixir"


def main():
    # Never write bytecode into the knowledge-base tree: a verifier may run
    # this from a scratch copy of a pinned revision.
    sys.dont_write_bytecode = True
    sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent / "lib"))
    from adherence import runner

    return runner.main(INTENT, LANGUAGE)


if __name__ == "__main__":
    sys.exit(main())
