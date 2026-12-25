#!/usr/bin/env python3
"""The program of the check `nonblocking-async-io`.

No async function calls a function of its own module that sleeps, sends a request or runs
a process, or itself reads or writes with a `Path`, copies files or opens a socket, in a
way that stops the event loop. A call that goes to a thread does not count.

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
