#!/usr/bin/env python3
"""Validator for craftsperson/python/native-pytest-assertions.

Test modules use plain `assert` statements, import nothing from `unittest`, and
call no `self.assert*` method.

A thin entry point: the check itself lives in lib/adherence/checks.py and
the invocation protocol in ../../../checks/README.md.
"""

import pathlib
import sys

INTENT = "craftsperson/python/native-pytest-assertions"


def main():
    # Never write bytecode into the knowledge-base tree: a verifier may run
    # this from a scratch copy of a pinned revision.
    sys.dont_write_bytecode = True
    sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent / "lib"))
    from adherence import runner

    return runner.main(INTENT)


if __name__ == "__main__":
    sys.exit(main())
