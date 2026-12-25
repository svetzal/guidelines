#!/usr/bin/env python3
"""The program of the check `protect-persistent-data-integrity`.

When a schema for SQLite has references between tables, the code sets `PRAGMA
foreign_keys`, without which SQLite does not look at them. Other stores and transactions
are not looked at.

A thin entry point: lib/adherence/checks.py names the function that does the check, and
../../../checks/README.md describes how it is called.
"""

import pathlib
import sys


def main():
    # Never write bytecode into the knowledge-base tree: a verifier may run
    # this from a scratch copy of a pinned revision.
    sys.dont_write_bytecode = True
    here = pathlib.Path(__file__).resolve()
    sys.path.insert(0, str(here.parent / "lib"))
    from adherence import runner

    return runner.main(here.stem)


if __name__ == "__main__":
    sys.exit(main())
