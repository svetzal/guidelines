"""What the words of a command start, behind the programs that only start another one."""

import posixpath
import re
from collections.abc import Iterable
from typing import NamedTuple


class Program(NamedTuple):
    """A `tool` with its arguments, a `shell` with a script, or an `obstacle`.

    An obstacle runs what its own files say, and a check cannot look into those.
    """

    kind: str
    #: The first word of a tool is only its name, without a folder or a version.
    words: list[str] = []
    #: What it is started with, such as `uv run` and `uvx`, from the outside in.
    starters: tuple[str, ...] = ()
    #: The folder that a starter goes to first.
    folder: str = ""
    script: str = ""


def _obstacle(name: str, arguments: list[str]) -> Program:
    return Program("obstacle", [name, *arguments])


TASK_RUNNERS = re.compile(
    r"act|bazel|dagger|doit|earthly|gradlew?|hatch|invoke|just|lefthook|make|mise|moon|nox|nx"
    r"|parallel|poe|pre-commit|prek|rake|rush|task|taskipy|tox|turbo|xargs"
)
# `npm test` runs what package.json says. `cargo test` and the like run tests of their own language.
RUNS_ITS_OWN = re.compile(
    r"(?:cargo|deno|dotnet|go|mix|swift|npm|pnpm|yarn|bun) run|(?:npm|pnpm|yarn) test|deno task"
)
SHELLS = {"bash", "sh", "zsh", "dash", "source", ".", "eval"}
PYTHON = re.compile(r"python[\d.]*|pypy[\d.]*")
SCRIPT_RUNNERS = re.compile(r"node|bun|deno|ruby|perl|php|tsx")
SCRIPT_FILE = re.compile(r"\.(?:[cm]?[jt]sx?|sh|bash|py|rb|pl|php)$")
VENV_FOLDER = re.compile(r"(?:^|/)\.?venv/(?:bin|Scripts)/")

UV_WITH_VALUE = {
    "--allow-insecure-host",
    "--cache-dir",
    "--config-file",
    "--color",
    "--default-index",
    "--directory",
    "--env-file",
    "--exclude-newer",
    "--extra",
    "--extra-index-url",
    "--find-links",
    "--from",
    "--group",
    "--index",
    "--index-strategy",
    "--index-url",
    "--link-mode",
    "--no-extra",
    "--no-group",
    "--only-group",
    "--package",
    "--prerelease",
    "--project",
    "--python",
    "--python-platform",
    "--refresh-package",
    "--resolution",
    "--upgrade-package",
    "--with",
    "--with-editable",
    "--with-requirements",
    "-C",
    "-P",
    "-f",
    "-i",
    "-p",
    "-w",
}


def read_program(words: list[str]) -> Program:
    words = _without_starters(words)
    if not words:
        return Program("tool", [""])
    first, *arguments = words
    if VENV_FOLDER.search(first):
        inside = read_program([posixpath.basename(first), *arguments])
        return inside._replace(starters=(".venv/bin", *inside.starters))
    name = _name_of(first)
    if name in {"uv", "uvx"}:
        return _of_uv(name, arguments)
    if name in {"poetry", "pipenv", "pdm", "rye"} and arguments[:1] == ["run"]:
        return _behind(f"{name} run", arguments[1:])
    if name == "pipx" and arguments[:1] == ["run"]:
        return _behind("pipx run", arguments[1:])
    if PYTHON.fullmatch(name):
        return _of_python(name, arguments)
    if name in SHELLS:
        return _of_shell(name, arguments)
    return _of_name(name, arguments)


def _of_name(name: str, arguments: list[str]) -> Program:
    starts_a_task = TASK_RUNNERS.fullmatch(name) or RUNS_ITS_OWN.fullmatch(
        " ".join([name, *arguments[:1]])
    )
    starts_a_script = SCRIPT_RUNNERS.fullmatch(name) and arguments_of(arguments, set())
    is_own_file = not name.startswith("/") and ("/" in name or SCRIPT_FILE.search(name))
    if starts_a_task or starts_a_script or is_own_file or re.match(r"\$(?!\{\{)", name):
        return _obstacle(name, arguments)
    return Program("tool", [name, *arguments])


def _without_starters(words: list[str]) -> list[str]:
    """Without what is put before a command: `CI=1`, `env`, `timeout 60` and the like."""
    while words:
        if re.match(r"\w+=", words[0]):
            words = words[1:]
        elif words[0] in {"command", "env", "exec", "nice", "nohup", "sudo", "time", "xvfb-run"}:
            words = _after_options(words[1:])
        elif words[0] == "timeout":
            words = _after_options(words[1:])[1:]
        else:
            break
    return words


def _after_options(words: list[str], with_value: Iterable[str] = ()) -> list[str]:
    at = 0
    while at < len(words) and words[at].startswith("-"):
        if words[at] == "--":
            return words[at + 1 :]
        at += 2 if words[at] in with_value else 1
    return words[at:]


def _name_of(word: str) -> str:
    """`ruff` for `ruff@0.17.8`, `ruff==0.17.8` and `coverage[toml]`."""
    if "/" in word or word.startswith("$"):
        return word
    return re.sub(r"(?<=.)(?:\[[^\]]*\])?(?:(?:@|[=~<>!]=|[<>]).*)?$", "", word)


def _of_uv(name: str, arguments: list[str]) -> Program:
    if name == "uvx":
        return _of_uvx(arguments)
    options, rest = _split(arguments)
    if rest[:2] == ["tool", "run"]:
        return _of_uvx(rest[2:])
    if rest[:1] == ["run"]:
        own, inside = _split(rest[1:])
        folder = option_of(options + own, "--directory", "-C") or ""
        if "-m" in own or "--module" in own:
            inside = ["python", "-m", *inside]
        return _behind("uv run", inside)._replace(folder=folder)
    return Program("tool", ["uv", *rest], (), option_of(options, "--directory", "-C") or "")


def _split(arguments: list[str]) -> tuple[list[str], list[str]]:
    rest = _after_options(arguments, UV_WITH_VALUE)
    return arguments[: len(arguments) - len(rest)], rest


def _of_uvx(arguments: list[str]) -> Program:
    options, rest = _split(arguments)
    if not rest and (package := option_of(options, "--from")):
        rest = [package]
    return _behind("uvx", rest)


def _behind(starter: str, words: list[str]) -> Program:
    inside = read_program(words)
    return inside._replace(starters=(starter, *inside.starters))


def _of_python(name: str, arguments: list[str]) -> Program:
    rest = arguments
    while rest and rest[0].startswith("-"):
        if rest[0] == "-m" or re.fullmatch(r"-[A-Za-z]*m", rest[0]):
            return _of_module(rest[1:])
        if re.fullmatch(r"-[A-Za-z]*c|--version|-V", rest[0]):
            return Program("tool", [name, *arguments])
        rest = rest[2:] if rest[0] in {"-W", "-X"} else rest[1:]
    return Program("obstacle" if rest else "tool", [name, *arguments])


def _of_module(words: list[str]) -> Program:
    name = " ".join(words[:1]).replace("pip_audit", "pip-audit")
    kind = "obstacle" if not name or TASK_RUNNERS.fullmatch(name) else "tool"
    return Program(kind, [name, *words[1:]], ("python -m",))


def _of_shell(name: str, arguments: list[str]) -> Program:
    if name in {"source", "."} and any(is_activation(word) for word in arguments[:1]):
        return Program("tool", ["source", *arguments])
    for at, argument in enumerate(arguments[:-1]):
        if re.fullmatch(r"-[a-z]*c", argument):
            return Program("shell", script=arguments[at + 1])
    return _obstacle(name, arguments)


def is_activation(word: str) -> bool:
    return re.search(r"(?:^|/)(?:bin|Scripts)/activate", word) is not None


def arguments_of(words: list[str], with_value: set[str]) -> list[str]:
    """The arguments that are no options, and no value of one."""
    return [
        word
        for before, word in zip(["", *words], words, strict=False)
        if not word.startswith("-") and before not in with_value
    ]


def option_of(words: list[str], *names: str) -> str | None:
    """The value of an option: `--level=high` or `--level high`. The last one counts."""
    found = None
    for at, word in enumerate(words):
        name, equals, value = word.partition("=")
        if word in names:
            found = words[at + 1] if at + 1 < len(words) else ""
        elif equals and name in names:
            found = value
    return found
