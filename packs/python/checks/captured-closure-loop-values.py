#!/usr/bin/env python3
"""The program of the check `captured-closure-loop-values`.

No function that is made in a loop or comprehension is kept while it reads a value that
the loop changes: put in a list, in a dict or on an object, or given as a callback. One
that is handed on and called later is a question.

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
