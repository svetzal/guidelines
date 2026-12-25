"""The checks on which tools the gates and the documents of a project use beside uv."""

import re
from collections.abc import Callable
from typing import NamedTuple

from .documents import Written, commands_in, markdown_of
from .gate_checks import TYPE_CHECKERS
from .gate_verdict import Fault, Findings, Project, judge, project_of
from .manifest import Manifest
from .predicates import location, not_applicable
from .programs import arguments_of, is_activation, read_program

MANAGERS = {"conda", "mamba", "pdm", "pip-compile", "pip-sync", "pipenv", "poetry", "rye"}
MANAGES = {"add", "create", "env", "install", "lock", "remove", "sync", "update"}

# Tools that look at the code of a project, or run it.
PROJECT_TOOLS = TYPE_CHECKERS | {
    "bandit",
    "black",
    "coverage",
    "flake8",
    "isort",
    "mkdocs",
    "pylint",
    "pytest",
    "ruff",
    "sphinx-build",
}
# Tools that need nothing of a project. `uvx` runs them without installing them in it.
STANDALONE = {"bandit", "black", "build", "flake8", "isort", "pre-commit", "ruff", "twine"}

THROUGH_UV = {"uv run", "uvx"}


class Use(NamedTuple):
    """A command in a gate or in a document."""

    words: list[str]
    starters: tuple[str, ...]
    shown: str
    places: list[dict]
    is_written: bool = False
    #: Whether a block of a document tells how to install a finished program.
    is_for_users: bool = False


def _uses_in_gates(project: Project) -> list[Use]:
    return [
        Use(
            run.words,
            run.starters,
            f"{run.source} runs `{run.shown}`",
            project.places([run.source]),
        )
        for run in project.gates.runs
    ]


def _uses_in_documents(project: Project) -> list[Use]:
    uses = []
    for path, text in markdown_of(project):
        written = commands_in(path, text)
        for_users = {one.block for one in written if _installs_a_package(one.words)}
        uses.extend(_use_of(one, one.block in for_users) for one in written)
    return uses


def _use_of(written: Written, is_for_users: bool) -> Use:
    program = read_program(written.words)
    shown = f"{written.path}:{written.line} has `{' '.join(written.words)}`"
    place = location(written.path, written.line)
    return Use(program.words or [""], program.starters, shown, [place], True, is_for_users)


PIP_WITH_VALUE = {"--constraint", "--extra-index-url", "--index-url", "--target", "-c", "-i", "-t"}


def _pip_arguments(words: list[str]) -> list[str] | None:
    """What a `pip install` installs, or None for any other command."""
    if words[:1] in (["pip"], ["pip3"]) and words[1:2] == ["install"]:
        return arguments_of(words[2:], PIP_WITH_VALUE)
    return None


def _installs_a_package(words: list[str]) -> bool:
    given = _pip_arguments(read_program(words).words) or []
    return any(re.match(r"[A-Za-z][\w.-]*(?:\[|[=<>~!]|$)", word) for word in given) and not (
        {"-e", "--editable", "-r", "--requirement"} & set(words)
    )


def _is_for_uv_itself(words: list[str]) -> bool:
    given = _pip_arguments(words) or []
    return bool(given) and all(re.match(r"(?:uv|pip)\b", word) for word in given)


def _manages_otherwise(use: Use) -> bool:
    """Whether another tool than uv installs packages, or makes an environment."""
    words = use.words
    if use.is_for_users:
        return False
    if words[0] in MANAGERS:
        return not words[1:] or bool(set(words[1:3]) & MANAGES)
    if words[0] == "pyenv" or words[0] == "virtualenv":
        return True
    if words[0] == "venv":
        return "python -m" in use.starters
    return _pip_arguments(words) is not None and not _is_for_uv_itself(words)


def _starts_directly(use: Use) -> bool:
    """Whether a tool of the project starts without uv, from whatever environment is there."""
    if THROUGH_UV & set(use.starters):
        return False
    if use.words[0] == "source":
        return not use.is_for_users and is_activation("".join(use.words[1:2]))
    if use.words[0] in PROJECT_TOOLS:
        return True
    is_python_file = use.words[0].startswith("python") and len(use.words) > 1
    return is_python_file and not use.is_written and use.words[1].endswith(".py")


def _installs_a_tool(use: Use) -> bool:
    """Whether a tool that uvx could run by itself is installed first."""
    given = _pip_arguments(use.words)
    if use.words[:3] in (["uv", "pip", "install"], ["uv", "tool", "install"]):
        given = arguments_of(use.words[3:], PIP_WITH_VALUE)
    elif use.words[:2] == ["pipx", "install"]:
        given = arguments_of(use.words[2:], set())
    return any(re.split(r"[\[=<>~!@]", word)[0] in STANDALONE for word in given or [])


def _fills_without_the_lock(use: Use) -> bool:
    """Whether the environment is filled by something that does not read uv.lock."""
    words = use.words
    if words[:3] == ["uv", "pip", "install"]:
        return "--system" not in words
    return _pip_arguments(words) is not None and not _is_for_uv_itself(words)


def _fault(text: str, uses: list[Use]) -> list[Fault]:
    if not uses:
        return []
    shown = list(dict.fromkeys(use.shown for use in uses))
    more = f"; and {len(shown) - 4} more" if len(shown) > 4 else ""
    places = [place for use in uses for place in use.places]
    return [Fault(f"{text}: {'; '.join(shown[:4])}{more}", places)]


LIMIT = "A check cannot tell how people work on their own computers."


def _judge_uses(
    workspace, is_wrong: Callable[[Use], bool], text: str, nothing: str, reads_documents: bool
) -> dict:
    project = project_of(workspace)
    uses = _uses_in_gates(project) + (_uses_in_documents(project) if reads_documents else [])
    if not uses:
        return not_applicable({}, ["no gate and no document has a command to look at"])
    faults = _fault(text, [use for use in uses if is_wrong(use)])
    unread = [str(one) for one in project.gates.obstacles]
    notes = [f"This check cannot look into {'; '.join(unread[:5])}"] if unread else []
    said = [] if faults else [nothing]
    return judge(project, Findings([], [], LIMIT, faults, said + notes))


def check_centralized_management(workspace, config):
    """uv/centralize-project-management-in-uv"""
    return _judge_uses(
        workspace,
        lambda use: _manages_otherwise(use),
        "another tool than uv manages packages, environments or interpreters",
        "no gate and no document manages packages, environments or interpreters without uv",
        reads_documents=True,
    )


def check_tools_through_uv(workspace, config):
    """uv/execute-project-tools-through-uv"""
    return _judge_uses(
        workspace,
        _starts_directly,
        "a tool of the project starts without `uv run`, from whatever environment is active",
        "each tool that a gate or a document names starts through uv",
        reads_documents=True,
    )


def check_ephemeral_tools(workspace, config):
    """uv/isolate-ephemeral-tools-with-uvx"""
    return _judge_uses(
        workspace,
        _installs_a_tool,
        "a standalone tool is installed before it runs, where `uvx` runs it by itself",
        "no gate installs a standalone tool before it runs it",
        reads_documents=False,
    )


def check_synchronized_environment(workspace, config):
    """uv/sync-environment-to-lockfile"""
    return _judge_uses(
        workspace,
        _fills_without_the_lock,
        "the environment of a gate is filled by a command that does not read uv.lock",
        "no gate fills its environment without uv.lock",
        reads_documents=False,
    )


OTHER_LOCKS = ("Pipfile", "Pipfile.lock", "pdm.lock", "poetry.lock")


def check_one_resolver(workspace, config):
    """reliable-uv-dependency-management"""
    manifest = Manifest(workspace)
    listed = [path for path in workspace.files if re.fullmatch(r"requirements[^/]*\.txt", path)]
    if not manifest.requirements and not listed:
        return not_applicable({}, ["no dependency is declared, so there is none to manage"])
    project = project_of(workspace)
    faults = []
    if project.repository.nearest("uv.lock") is None:
        places = [location("pyproject.toml" if manifest.exists else listed[0])]
        faults.append(Fault("there is no uv.lock, so uv has not resolved the dependencies", places))
    others = [name for name in OTHER_LOCKS if name in workspace.files]
    if others:
        text = f"another tool resolves the dependencies too: {', '.join(others)}"
        faults.append(Fault(text, [location(name) for name in others]))
    wrong = [use for use in _uses_in_gates(project) if _manages_otherwise(use)]
    faults += _fault("a gate manages packages or environments without uv", wrong)
    notes = ["uv.lock is there, and no gate or file is for another tool that resolves packages"]
    limit = "A check cannot tell whether a clean environment can run the checks of the project."
    return judge(project, Findings([], [], limit, faults, [] if faults else notes))
