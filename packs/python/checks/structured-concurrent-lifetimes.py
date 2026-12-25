#!/usr/bin/env python3
"""The program of the check `structured-concurrent-lifetimes`.

No task is started with `create_task` or `ensure_future` and given a name that nothing
waits for. No function starts two or more outside a task group and waits for them one at a
time, because a failure of one leaves the others behind. A single task, and one that is
kept on an object or returned, is a question. Tasks that `gather` or `wait` gets are
sound.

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
