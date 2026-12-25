"""The repository around a project, because the gates of a project are often above its folder."""

import posixpath
import re
from typing import NamedTuple

from .disk import Disk, is_own_folder

HONE = ".hone-gates.json"
WORKFLOWS = ".github/workflows"

OTHER_GATE_FILES = (
    ".buildkite/pipeline.yml",
    ".circleci/config.yml",
    ".gitlab-ci.yml",
    ".lefthook.yml",
    ".pre-commit-config.yaml",
    ".travis.yml",
    ".woodpecker.yml",
    "Jenkinsfile",
    "azure-pipelines.yml",
    "bitbucket-pipelines.yml",
    "buildspec.yml",
    "lefthook.yml",
)
HOOK_FOLDERS = (".githooks", ".husky")


class Repository(NamedTuple):
    """Paths are relative to the folder of the repository, which is `root` on the disk."""

    disk: Disk
    root: str
    #: The folder of the project, which is "" when that is the repository.
    project: str
    #: The files that say what gates run, and that the checks read.
    gate_files: list[str]
    #: Files that can start commands too, and that no check reads.
    other_gate_files: list[str]

    def read(self, path: str) -> str | None:
        return self.disk.read(posixpath.join(self.root, path))

    def exists(self, path: str) -> bool:
        return self.disk.exists(posixpath.join(self.root, path))

    def in_project(self, path: str) -> str:
        return path_from(self.project, path)

    def nearest(self, name: str) -> str | None:
        """The file with this name in the project, or in the closest folder above it."""
        for folder in reversed(folders_down(self.project)):
            path = path_from(folder, name)
            if self.exists(path):
                return path
        return None


def path_from(folder: str, path: str) -> str:
    """A path from a folder. Both are from the same root, which is ""."""
    joined = posixpath.normpath(posixpath.join(folder, path))
    return "" if joined == "." else joined


def is_inside(path: str, folder: str) -> bool:
    return folder == "" or path == folder or path.startswith(f"{folder}/")


def folders_down(project: str) -> list[str]:
    """The folders from the root down to the project, both included."""
    parts = [part for part in project.split("/") if part]
    return ["", *("/".join(parts[: count + 1]) for count in range(len(parts)))]


def find_repository(disk: Disk, workspace: str) -> Repository:
    """Without a `.git` around it, the folder of the project is all there is."""
    root, is_git = _root_of(disk, workspace)
    project = path_from("", posixpath.relpath(workspace, root))
    folders = folders_down(project)

    def has(path: str) -> bool:
        return disk.exists(posixpath.join(root, path))

    others = [path_from(folder, name) for folder in folders for name in OTHER_GATE_FILES]
    hone = [path_from(folder, HONE) for folder in folders]
    return Repository(
        disk,
        root,
        project,
        [path for path in hone if has(path)]
        + _workflows_of(disk, root, folders[:1] if is_git else folders),
        [path for path in others if has(path)] + _hooks_of(disk, root, folders),
    )


def _root_of(disk: Disk, workspace: str) -> tuple[str, bool]:
    """The nearest folder with `.git`.

    A project in a folder such as `fixtures` is not a part of the code around it, so the
    gates of that code are not its own.
    """
    folder = workspace
    while True:
        if disk.exists(posixpath.join(folder, ".git")):
            return folder, True
        parent = posixpath.dirname(folder)
        if parent == folder:
            return workspace, False
        if parent != "/" and not is_own_folder(posixpath.basename(parent).lstrip(".")):
            return folder, False
        folder = parent


def _workflows_of(disk: Disk, root: str, folders: list[str]) -> list[str]:
    """GitHub reads only the workflows at the root of a repository."""
    for folder in folders:
        place = path_from(folder, WORKFLOWS)
        names = disk.names(posixpath.join(root, place))
        found = [f"{place}/{name}" for name in names if name.endswith((".yml", ".yaml"))]
        if found:
            return found
    return []


def _hooks_of(disk: Disk, root: str, folders: list[str]) -> list[str]:
    places = [path_from(folder, name) for folder in folders for name in HOOK_FOLDERS]
    return [
        f"{place}/{name}"
        for place in places
        for name in disk.names(posixpath.join(root, place))
        if re.fullmatch(r"[a-z-]+", name)
    ]
