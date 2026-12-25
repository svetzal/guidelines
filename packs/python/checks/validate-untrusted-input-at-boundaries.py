#!/usr/bin/env python3
"""The program of the check `validate-untrusted-input-at-boundaries`.

No decoded JSON, YAML or TOML gets a type from `cast` or an annotation, or fills a
dataclass or `model_construct`, none of which check it. Decoded data that is used with no
model and no check is a question.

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
