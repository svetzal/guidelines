"""A finished workspace, partitioned into the modules the checks read."""

import functools
import pathlib
import posixpath
from collections.abc import Iterator

from .disk import Disk, is_own_folder
from .predicates import Module
from .repository import Repository, find_repository


class Workspace:
    """A finished workspace, partitioned into production and test modules.

    Paths are relative to its folder, with `/`. The code is parsed when a check asks for
    it, because the checks of gates and files do without.
    """

    def __init__(self, root: pathlib.PurePath, disk: Disk | None = None):
        self.root = root
        self.disk = disk or Disk()

    @functools.cached_property
    def files(self) -> list[str]:
        """Every file of the project's own, in the order of their paths."""
        return sorted(self._files_in(""), key=lambda path: path.split("/"))

    def _files_in(self, folder: str) -> Iterator[str]:
        for name in self.disk.names(self.absolute(folder)):
            path = posixpath.join(folder, name)
            if not self.disk.is_folder(self.absolute(path)):
                yield path
            elif is_own_folder(name) and not self.disk.exists(self.absolute(f"{path}/.git")):
                yield from self._files_in(path)

    def absolute(self, path: str) -> str:
        return posixpath.join(self.root.as_posix(), path).rstrip("/")

    def read(self, path: str) -> str | None:
        """The text of a file, or None when there is none."""
        return self.disk.read(self.absolute(path))

    @functools.cached_property
    def modules(self) -> list[Module]:
        return [Module(path, self.read(path) or "") for path in self.files if path.endswith(".py")]

    @functools.cached_property
    def production(self) -> list[Module]:
        return [module for module in self.modules if not module.is_test]

    @functools.cached_property
    def tests(self) -> list[Module]:
        return [module for module in self.modules if module.is_test]

    @functools.cached_property
    def repository(self) -> Repository:
        """The repository around the project, because its gates are often above its folder."""
        return find_repository(self.disk, self.root.as_posix())
