"""What the gates of a project run.

A gate is what stops work that is not good enough: the commands in `.hone-gates.json` and
those in the workflows of GitHub. What a check cannot follow is listed too, because a check
cannot tell what is in it.
"""

import json
import re
from typing import NamedTuple

from .programs import PYTHON, Program, read_program
from .repository import HONE, Repository, is_inside, path_from
from .shell import STOPS, Command, Effect, Shell, both, commands_of, ignored
from .workflows import Workflow, read_workflow
from .yaml_text import Unreadable

# How a Python file starts another program, or loads code that might. An import from a module of
# the project counts too, because the start can be there.
STARTS_A_PROGRAM = re.compile(
    r"\b(?:subprocess|os\.system|os\.exec\w*|os\.spawn\w*|popen|runpy|importlib|pytest|ruff)\b"
    r"|sys\.path|^\s*from \.|^\s*(?:from|import) (?:scripts|tools|src)\b",
    re.IGNORECASE | re.MULTILINE,
)


class Source(NamedTuple):
    path: str
    line: int | None = None

    def __str__(self) -> str:
        return self.path if self.line is None else f"{self.path}:{self.line}"


class Run(NamedTuple):
    #: The program, behind what only starts it, and its arguments.
    words: list[str]
    #: What it is started with, such as `uv run`.
    starters: tuple[str, ...]
    #: From the root of the repository, or None when a script works it out.
    folder: str | None
    effect: Effect
    source: Source
    #: The command as the gate has it.
    shown: str

    @property
    def name(self) -> str:
        return self.words[0]

    @property
    def counts(self) -> bool:
        """Whether a gate can fail because of it."""
        return self.effect.kind != "ignored"

    def __str__(self) -> str:
        but = "" if self.effect.kind == "stops" else f", but {self.effect.why}"
        return f"{self.source} runs `{self.shown}`{but}"


class Obstacle(NamedTuple):
    """`what` is a command as the gate has it, or the path of a file."""

    source: Source
    what: str
    folder: str | None = ""

    def __str__(self) -> str:
        return self.what if self.what == self.source.path else f"{self.what} ({self.source})"


class Gates(NamedTuple):
    #: Each command that can be about the project, also those that stop nothing.
    runs: list[Run]
    obstacles: list[Obstacle]
    #: The files that say what the gates run.
    files: list[str]
    versions: list[tuple[Source, str]]


class _Context(NamedTuple):
    source: Source
    folder: str | None
    effect: Effect
    shown: str = ""


def gates_of(repository: Repository) -> Gates:
    reader = _Reader(repository)
    for path in repository.gate_files:
        reader.read(path)
    others = [Obstacle(Source(path), path) for path in repository.other_gate_files]
    project = repository.project
    return Gates(
        [run for run in reader.runs if _is_about(project, run.folder)],
        others + [one for one in reader.obstacles if _is_about(project, one.folder)],
        repository.gate_files,
        reader.versions,
    )


def _is_about(project: str, folder: str | None) -> bool:
    """Whether a command in this folder can be about the project: it is in it, or above it."""
    return folder is None or is_inside(folder, project) or is_inside(project, folder)


class _Reader:
    def __init__(self, repository: Repository):
        self.repository = repository
        self.runs: list[Run] = []
        self.obstacles: list[Obstacle] = []
        self.versions: list[tuple[Source, str]] = []

    def read(self, path: str) -> None:
        text = self.repository.read(path) or ""
        try:
            if path_from("", path).endswith(HONE):
                self._hone(path, text)
            else:
                self._workflow(path, read_workflow(text))
        except (Unreadable, ValueError):
            self.obstacles.append(Obstacle(Source(path), path))

    def _hone(self, path: str, text: str) -> None:
        document = json.loads(text)
        gates = document.get("gates") if isinstance(document, dict) else None
        if not isinstance(gates, list):
            raise Unreadable("this has no list of gates")
        folder = path_from(path, "..")
        start = 0
        for gate in gates:
            command = gate.get("command") if isinstance(gate, dict) else None
            if not isinstance(command, str):
                continue
            at = text.find(json.dumps(command, ensure_ascii=False), start)
            start = max(start, at + 1)
            line = text.count("\n", 0, at) + 1 if at >= 0 else None
            is_required = gate.get("required") is not False
            effect = STOPS if is_required else ignored("the gate is not required")
            self._follow(command, Shell(), _Context(Source(path, line), folder, effect))

    def _workflow(self, path: str, workflow: Workflow) -> None:
        """A workflow runs in the folder that has `.github`."""
        top = path_from(path, "../../..")
        for blocked in workflow.blocked:
            self.obstacles.append(Obstacle(Source(path, blocked.line), blocked.what, None))
        self.versions.extend(
            (Source(path, version.line), version.text) for version in workflow.versions
        )
        for script in workflow.scripts:
            folder = None if script.folder is None else path_from(top, script.folder)
            context = _Context(Source(path, script.line), folder, script.effect)
            self._follow(script.text, script.shell, context)

    def _follow(self, script: str, shell: Shell, context: _Context) -> None:
        try:
            commands = commands_of(script, context.folder, shell)
        except Unreadable:
            self._block(context, context.shown or script.splitlines()[0], context.folder)
            return
        for command in commands:
            self._command(command, context)

    def _command(self, command: Command, context: _Context) -> None:
        path, line = context.source
        is_at_gate = context.shown == ""
        inside = _Context(
            Source(path, line + command.line if line is not None and is_at_gate else line),
            command.folder,
            both(context.effect, command.effect),
            context.shown or " ".join(command.words),
        )
        program = read_program(command.words)
        folder = None if inside.folder is None else path_from(inside.folder, program.folder)
        if program.kind == "shell":
            self._follow(program.script, Shell(), inside._replace(folder=folder))
            return
        if program.kind == "obstacle" and not self._starts_nothing(program, folder):
            self._block(inside, inside.shown, folder)
        self._run(program, inside, folder)

    def _starts_nothing(self, program: Program, folder: str | None) -> bool:
        """Whether it runs a Python file of the repository that starts no other program."""
        if folder is None or not PYTHON.fullmatch(program.words[0]):
            return False
        given = [word for word in program.words[1:] if word.endswith(".py")]
        text = self.repository.read(path_from(folder, given[0])) if given else None
        return text is not None and STARTS_A_PROGRAM.search(text) is None

    def _block(self, context: _Context, shown: str, folder: str | None) -> None:
        """Whatever is in it, it stops nothing when its own failure does not."""
        if context.effect.kind != "ignored":
            self.obstacles.append(Obstacle(context.source, f"`{shown}`", folder))

    def _run(self, program: Program, context: _Context, folder: str | None) -> None:
        self.runs.append(
            Run(
                program.words,
                program.starters,
                folder,
                context.effect,
                context.source,
                context.shown,
            )
        )
