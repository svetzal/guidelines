#!/usr/bin/env python3
"""The program of the check `eafp-failure-handling`.

No `if` asks whether a file or folder is there when the next statement uses or makes it.
One that stops with a message of its own first is a question. Look-ups in mappings are not
looked at.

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
