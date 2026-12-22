"""Print the names that a list of files would have in lower case."""

import sys


def lowered(names):
    return [name.lower() for name in names]


print("\n".join(lowered(sys.argv[1:])))
