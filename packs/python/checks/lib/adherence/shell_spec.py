import pytest

from adherence.shell import Shell, commands_of
from adherence.yaml_text import Unreadable


def read(script, shell=None):
    return commands_of(script, "", shell or Shell())


class DescribeCommandsOf:
    def should_take_a_script_apart(self):
        commands = read("uv sync && uv run pytest -q  # the tests\ncd docs\nmkdocs build")

        assert [(one.words, one.line, one.folder) for one in commands if one.words[0] != "cd"] == [
            (["uv", "sync"], 0, ""),
            (["uv", "run", "pytest", "-q"], 0, ""),
            (["mkdocs", "build"], 2, "docs"),
        ]

    @pytest.mark.parametrize(
        ("script", "effect"),
        [
            ("ruff check .", "stops"),
            ("ruff check . && true", "stops"),
            ("ruff check . || exit 1", "stops"),
            ("ruff check . || true", "ignored"),
            ("ruff check .; true", "ignored"),
            ("ruff check . | tee log", "ignored"),
        ],
    )
    def should_say_what_becomes_of_a_failure(self, script, effect):
        assert read(script)[0].effect.kind == effect

    @pytest.mark.parametrize(
        ("script", "shell"),
        [
            ("ruff check .\ntrue", Shell(stops_at_failure=True)),
            ("set -e\nruff check .\ntrue", Shell()),
            ("ruff check . | tee log", Shell(True, stops_in_pipes=True)),
            ("set -eo pipefail\nruff check . | tee log", Shell()),
        ],
    )
    def should_know_what_the_shell_is_told(self, script, shell):
        found = next(one for one in read(script, shell) if one.words[0] == "ruff")

        assert found.effect.kind == "stops"

    def should_keep_quoted_text_together(self):
        assert read("pytest -m 'not integration'")[0].words == ["pytest", "-m", "not integration"]

    def should_refuse_what_it_cannot_take_apart(self):
        with pytest.raises(Unreadable):
            read("if true; then ruff check .")
