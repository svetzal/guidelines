"""A disk in memory, for the specs."""

import pathlib

from .workspace import Workspace


class MemoryDisk:
    """Stands in for `Disk`, with the texts of files by their absolute path."""

    def __init__(self, files: dict[str, str]):
        self.files = files

    def read(self, path: str) -> str | None:
        return self.files.get(path)

    def names(self, folder: str) -> list[str]:
        start = folder.rstrip("/") + "/"
        inside = (path[len(start) :] for path in self.files if path.startswith(start))
        return sorted({path.split("/")[0] for path in inside})

    def exists(self, path: str) -> bool:
        return path in self.files or self.is_folder(path)

    def is_folder(self, path: str) -> bool:
        return any(name.startswith(path.rstrip("/") + "/") for name in self.files)


def workspace_of(files: dict[str, str], project: str = "") -> Workspace:
    """A project in a repository. The paths are from the root of the repository."""
    disk = MemoryDisk({f"/repo/{path}": text for path, text in files.items()} | {"/repo/.git": ""})
    root = pathlib.PurePosixPath("/repo", project)
    return Workspace(root, disk)
