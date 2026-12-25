#!/usr/bin/env python3
"""The program of the check `interface-checked-mocks`.

Every `Mock` and `MagicMock` in the tests names an interface with `spec`, and so does
every `AsyncMock` that stands for an object: one of which a test sets or reads an
attribute that is not of the mock itself. One that stands for a single async function
needs none. One that shows neither is a question.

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
