"""What a workflow of GitHub Actions runs, and what becomes of it when that fails."""

import re
import shlex
from typing import NamedTuple

from .repository import path_from
from .shell import STOPS, Effect, Shell, both, ignored, maybe
from .yaml_text import Node, Unreadable, parse_yaml


class Script(NamedTuple):
    text: str
    line: int
    #: From the root of the repository, or None when the workflow works it out.
    folder: str | None
    shell: Shell
    effect: Effect


class Blocked(NamedTuple):
    """Something that a gate starts and that a check cannot look into."""

    line: int
    what: str
    folder: str | None


class PythonVersion(NamedTuple):
    """A version that a workflow asks for, or an expression that these checks cannot follow."""

    line: int
    text: str


class Workflow(NamedTuple):
    scripts: list[Script]
    blocked: list[Blocked]
    versions: list[PythonVersion]


class _Job(NamedTuple):
    node: Node
    effect: Effect
    folder: str | None
    is_checked_out_at_root: bool
    shell: str | None


CHANGES = {"merge_group", "pull_request", "pull_request_target", "push", "release"}
NO_CHANGES = {"schedule", "workflow_dispatch"}

# An action with one of these words in its name can be what an intent asks for.
MAY_CHECK = re.compile(
    r"\b(?:audit|bandit|black|build|check|checks|codecov|coverage|coveralls|flake8|format|lint"
    r"|linter|mkdocs|mypy|osv|osv-scanner|pre-commit|pyright|pytest|quality|safety|scan|scanner"
    r"|security|snyk|sonarcloud|sonarqube|super-linter|test|tests|tox|trivy|typecheck)\b"
)

# These only carry files or a report away, and check nothing themselves.
CARRIES = re.compile(r"codecov/|coverallsapp/|/upload-|/download-|docker/")

EXPRESSION = re.compile(r"\$\{\{(.*)\}\}", re.DOTALL)


def read_workflow(source: str) -> Workflow:
    document = parse_yaml(source)
    on = document.at("on")
    jobs = document.at("jobs")
    if on is None or jobs is None or not isinstance(jobs.value, dict):
        raise Unreadable("this is no workflow")
    found = Workflow([], [], [])
    for node in jobs.value.values():
        if not isinstance(node.value, dict):
            raise Unreadable("this is no workflow")
        if not _is_off(node):
            _read_job(document, node, _started_by(on), found)
    return found


def _read_job(document: Node, node: Node, started: Effect, found: Workflow) -> None:
    called = node.at("uses")
    if called is not None and both(started, _effect_of(node)).kind != "ignored":
        found.blocked.append(Blocked(called.line, f"the workflow {called.value}", None))
    steps = node.items("steps")
    job = _Job(
        node,
        both(started, _effect_of(node)),
        _run_default(node, "working-directory") or _run_default(document, "working-directory"),
        not any(_is_checked_out_elsewhere(step) for step in steps),
        _run_default(node, "shell") or _run_default(document, "shell"),
    )
    for step in steps:
        if not _is_off(step):
            _read_step(step, job, found)


def _read_step(step: Node, job: _Job, found: Workflow) -> None:
    found.versions.extend(_versions_of(step, job.node))
    effect = both(job.effect, _effect_of(step))
    action = step.at("uses")
    if action is not None and isinstance(action.value, str):
        script = _known_action(action.value, step)
        if script is not None:
            folder = _folder_of(step.text("with", "working-directory"))
            found.scripts.append(Script(script, action.line, folder, Shell(True, True), effect))
        elif _may_check(action.value) and effect.kind != "ignored":
            found.blocked.append(Blocked(action.line, f"the action {action.value}", None))
    run = step.at("run")
    if run is None or not isinstance(run.value, str):
        return
    where = step.text("working-directory") or job.folder
    folder = _folder_of(where) if job.is_checked_out_at_root else None
    name = step.text("shell") or job.shell
    if name not in {None, "sh", "bash"}:
        found.blocked.append(Blocked(run.line, f"a script for {name}", folder))
        return
    found.scripts.append(Script(run.value, run.line, folder, Shell(True, name == "bash"), effect))


def _known_action(action: str, step: Node) -> str | None:
    """The command that a well-known action runs, or None."""
    name = action.split("@")[0]
    if name in {"astral-sh/ruff-action", "chartboost/ruff-action"}:
        arguments = step.text("with", "args") or "check"
        source = step.text("with", "src") or ""
        return f"uvx ruff {arguments} {source}"
    if name == "pypa/gh-action-pip-audit":
        inputs = step.text("with", "inputs")
        local = "--local" if step.text("with", "local") == "true" else ""
        words = [word for one in (inputs or "").split() for word in ("-r", shlex.quote(one))]
        return " ".join(["uvx pip-audit", local, *words])
    return "uvx twine upload dist/*" if name == "pypa/gh-action-pypi-publish" else None


def _may_check(action: str) -> bool:
    name = action.split("@")[0]
    if CARRIES.search(name):
        return False
    return name.startswith("./") or MAY_CHECK.search(name.replace("_", "-")) is not None


def _is_checked_out_elsewhere(step: Node) -> bool:
    """Whether a step puts the code of this repository in a folder of its own."""
    return (
        (step.text("uses") or "").startswith("actions/checkout@")
        and step.at("with", "path") is not None
        and step.at("with", "repository") is None
    )


def _started_by(on: Node) -> Effect:
    events = set(on.value) if isinstance(on.value, dict) else set(on.texts())
    if events & CHANGES:
        return STOPS
    if events <= NO_CHANGES:
        return ignored("its workflow starts only by hand or on a schedule")
    return maybe("another workflow or event starts it")


def _effect_of(node: Node) -> Effect:
    """What a job or a step says about when it runs, and about its failure."""
    goes_on = node.text("continue-on-error")
    if goes_on == "true":
        return ignored("`continue-on-error` hides its failure")
    if goes_on not in {None, "false"}:
        return maybe("`continue-on-error` has a condition")
    condition = _condition_of(node)
    if condition is None or re.fullmatch(
        r"always\(\)|success\(\)|!\s*cancelled\(\)|true", condition
    ):
        return STOPS
    return maybe(f"it runs only if {condition}")


def _condition_of(node: Node) -> str | None:
    text = node.text("if")
    if text is None:
        return None
    match = EXPRESSION.fullmatch(text)
    return (match[1] if match else text).strip()


def _is_off(node: Node) -> bool:
    return _condition_of(node) == "false"


def _run_default(node: Node, key: str) -> str | None:
    return node.text("defaults", "run", key)


def _folder_of(text: str | None) -> str | None:
    if text is None:
        return ""
    return None if re.search(r"^/|\$", text) else path_from("", text)


def _versions_of(step: Node, job: Node) -> list[PythonVersion]:
    """The versions of Python that a step sets up, with those of a matrix filled in."""
    node = step.at("with", "python-version")
    if node is None:
        return []
    texts = [line.strip() for text in node.texts() for line in text.splitlines()]
    return [
        PythonVersion(node.line, version)
        for text in texts
        if text
        for version in _filled_in(text, job)
    ]


def _filled_in(text: str, job: Node) -> list[str]:
    match = re.fullmatch(r"\$\{\{\s*matrix\.([\w-]+)\s*\}\}", text)
    if match is None:
        return [text]
    matrix = job.at("strategy", "matrix")
    if matrix is None:
        return [text]
    values = list(matrix.items(match[1]))
    values += [node.at(match[1]) for node in matrix.items("include")]
    return [text for node in values if node is not None for text in node.texts()] or [text]
