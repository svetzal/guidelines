import pytest

from adherence.programs import read_program


class DescribeReadProgram:
    @pytest.mark.parametrize(
        ("command", "words", "starters"),
        [
            ("ruff check .", ["ruff", "check", "."], ()),
            ("uv run ruff check .", ["ruff", "check", "."], ("uv run",)),
            ("uv run --group lint ruff check", ["ruff", "check"], ("uv run",)),
            ("uvx ruff@0.9 check", ["ruff", "check"], ("uvx",)),
            ("uv run python -m pytest -q", ["pytest", "-q"], ("uv run",)),
            (".venv/bin/pytest -q", ["pytest", "-q"], ()),
            ("CI=1 pytest", ["pytest"], ()),
        ],
    )
    def should_find_the_tool_behind_what_starts_it(self, command, words, starters):
        program = read_program(command.split())

        assert (program.kind, program.words) == ("tool", words)
        assert program.starters[: len(starters)] == starters

    @pytest.mark.parametrize("command", ["make test", "tox", "uv run nox", "npm run lint"])
    def should_say_what_it_cannot_look_into(self, command):
        assert read_program(command.split()).kind == "obstacle"

    def should_hand_on_the_script_of_a_shell(self):
        program = read_program(["bash", "-c", "ruff check ."])

        assert (program.kind, program.script) == ("shell", "ruff check .")
