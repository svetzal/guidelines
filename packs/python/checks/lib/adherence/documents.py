"""The Markdown files of a project, and the commands in them."""

import re
from typing import NamedTuple

from .shell import Shell, commands_of
from .yaml_text import Unreadable

FENCE = re.compile(r"\s*(?:`{3,}|~{3,})\s*([\w-]*)")
SHELL_NAMES = {"", "bash", "console", "sh", "shell", "shell-session", "zsh"}


class Written(NamedTuple):
    """A command in a block of a document."""

    path: str
    line: int
    words: list[str]
    #: Every command of the block that it is in.
    block: int


def markdown_of(project) -> list[tuple[str, str]]:
    """The path in the project and the text of each Markdown file."""
    workspace = project.workspace
    return [(path, workspace.read(path) or "") for path in workspace.files if path.endswith(".md")]


def commands_in(path: str, text: str) -> list[Written]:
    """The commands in the blocks of code of a shell, or of no language."""
    found: list[Written] = []
    is_open = is_shell = False
    block = 0
    for number, line in enumerate(text.splitlines(), start=1):
        fence = FENCE.match(line)
        if fence:
            is_open = not is_open
            is_shell = is_open and fence[1].lower() in SHELL_NAMES
            block += 1
        elif is_shell:
            found.extend(
                Written(path, number, words, block) for words in _commands_on(line.strip())
            )
    return found


def _commands_on(line: str) -> list[list[str]]:
    try:
        commands = commands_of(re.sub(r"^[$%>]\s+", "", line), "", Shell())
    except Unreadable:
        return []
    return [command.words for command in commands]
