"""Whether git ignores a file, from the `.gitignore` files of the repository."""

import fnmatch
import posixpath

from .repository import Repository, folders_down, path_from


def is_ignored(repository: Repository, path: str) -> bool:
    """The last pattern that matches decides, as in git."""
    found = False
    for folder in folders_down(posixpath.dirname(path)):
        text = repository.read(path_from(folder, ".gitignore")) or ""
        inside = path[len(folder) :].lstrip("/")
        for line in text.splitlines():
            pattern = line.strip()
            if not pattern or pattern.startswith("#"):
                continue
            is_kept = pattern.startswith("!")
            if _matches(pattern.lstrip("!"), inside):
                found = not is_kept
    return found


def _matches(pattern: str, path: str) -> bool:
    """A pattern for a folder matches what is in it, and one without `/` matches anywhere."""
    parts = path.split("/")
    ends = range(1, len(parts) + 1)
    if pattern.endswith("/"):
        ends = range(1, len(parts))
        pattern = pattern.rstrip("/")
    if "/" not in pattern:
        return any(fnmatch.fnmatchcase(parts[end - 1], pattern) for end in ends)
    whole = pattern.lstrip("/").replace("**/", "*")
    return any(fnmatch.fnmatchcase("/".join(parts[:end]), whole) for end in ends)
