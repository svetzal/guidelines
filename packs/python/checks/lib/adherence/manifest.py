"""What the files of a project say about its packages: pyproject.toml, uv.lock and their like."""

import functools
import re
import tomllib
from typing import NamedTuple

from .predicates import pyproject


class Requirement(NamedTuple):
    #: As it is compared: small letters, with `-` between the parts.
    name: str
    #: The versions that are good, such as `<3,>=2.31`, in one order and without spaces.
    versions: str
    #: The text in the file, or what stands for it.
    text: str
    #: The table that has it, such as `project.dependencies`.
    table: str

    @property
    def is_exact(self) -> bool:
        return re.fullmatch(r"={2,3}[^*,]+", self.versions) is not None


def normal(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name).lower()


REQUIREMENT = re.compile(r"\s*([A-Za-z0-9][\w.-]*)\s*(?:\[[^\]]*\])?\s*\(?([^;@)]*)\)?(@?)[^;]*")


def read_requirement(text: str, table: str) -> Requirement | None:
    match = REQUIREMENT.match(text)
    if match is None:
        return None
    versions = "" if match[3] else in_one_order(match[2])
    return Requirement(normal(match[1]), versions, text.strip(), table)


def in_one_order(versions: str) -> str:
    return ",".join(sorted(filter(None, re.sub(r"\s", "", versions).split(","))))


class Manifest:
    """What pyproject.toml says. Without one, or with one that cannot be read, it is empty."""

    def __init__(self, workspace):
        self.workspace = workspace
        self.document = pyproject(workspace)
        self.project = _table(self.document, "project")
        self.uv = _table(self.document, "tool", "uv")

    @property
    def exists(self) -> bool:
        return self.workspace.read("pyproject.toml") is not None

    @functools.cached_property
    def runtime(self) -> list[Requirement]:
        return _requirements(self.project.get("dependencies"), "project.dependencies")

    @functools.cached_property
    def extras(self) -> list[Requirement]:
        return _of_tables(self.project, "optional-dependencies", "project.optional-dependencies")

    @functools.cached_property
    def groups(self) -> list[Requirement]:
        old = _requirements(self.uv.get("dev-dependencies"), "tool.uv.dev-dependencies")
        return _of_tables(self.document, "dependency-groups", "dependency-groups") + old

    @property
    def requirements(self) -> list[Requirement]:
        return self.runtime + self.extras + self.groups

    @property
    def names(self) -> set[str]:
        return {requirement.name for requirement in self.requirements}

    @property
    def is_package(self) -> bool:
        """Whether a build turns the project into something that can be installed."""
        return "build-system" in self.document and self.uv.get("package") is not False

    @property
    def has_commands(self) -> bool:
        return bool(self.project.get("scripts") or self.project.get("gui-scripts"))

    def line_of(self, text: str) -> int | None:
        """The line of pyproject.toml with this text, or None."""
        lines = (self.workspace.read("pyproject.toml") or "").splitlines()
        return next((at for at, line in enumerate(lines, start=1) if text in line), None)


def _table(document: dict, *keys: str) -> dict:
    for key in keys:
        document = document.get(key, {}) if isinstance(document, dict) else {}
    return document if isinstance(document, dict) else {}


def _requirements(texts: object, table: str) -> list[Requirement]:
    texts = texts if isinstance(texts, list) else []
    read = [read_requirement(text, table) for text in texts if isinstance(text, str)]
    return [requirement for requirement in read if requirement is not None]


def _of_tables(document: dict, key: str, table: str) -> list[Requirement]:
    return [
        requirement
        for name, texts in _table(document, key).items()
        for requirement in _requirements(texts, f"{table}.{name}")
    ]


class Lock(NamedTuple):
    """What uv.lock says of the project itself."""

    requires_python: str | None
    #: The names of every package in it.
    packages: set[str]
    #: What it was made for, as pairs of a name and its versions, or None when it does not say.
    made_for: set[tuple[str, str]] | None


def read_lock(text: str, project_name: str | None) -> Lock | None:
    """None when the text is no lock that these checks can read."""
    try:
        document = tomllib.loads(text)
    except tomllib.TOMLDecodeError:
        return None
    packages = [one for one in document.get("package", []) if isinstance(one, dict)]
    own = [
        one
        for one in packages
        if normal(str(one.get("name", ""))) == normal(project_name or "")
        and {"editable", "virtual"} & set(_table(one, "source"))
    ]
    return Lock(
        document.get("requires-python"),
        {normal(str(one.get("name", ""))) for one in packages},
        _made_for(own[0]) if own else None,
    )


def _made_for(own: dict) -> set[tuple[str, str]]:
    metadata = _table(own, "metadata")
    wanted = list(metadata.get("requires-dist", []))
    for requirements in _table(metadata, "requires-dev").values():
        wanted.extend(requirements)
    return {
        (normal(one["name"]), in_one_order(one.get("specifier", "")))
        for one in wanted
        if isinstance(one, dict) and "name" in one
    }


VERSION = re.compile(r"(\d+)\.(\d+)")


def lowest_python(requires: str | None) -> tuple[int, int] | None:
    """The oldest minor version of Python that is good, or None when there is no lower end."""
    lowest = None
    for part in (requires or "").split(","):
        match = re.match(r"\s*(>=|>|==|~=|\^)\s*(\d+)(?:\.(\d+))?", part)
        if match:
            found = (int(match[2]), int(match[3] or 0))
            lowest = max(lowest, found) if lowest else found
    return lowest
