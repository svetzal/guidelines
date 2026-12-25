import json

import pytest

from adherence import uv_commands
from adherence.memory_disk import workspace_of

PYPROJECT = '[project]\nname = "boats"\nversion = "1"\n'


def verdict_of(check, command=None, readme=""):
    gates = {"gates": [{"name": "gate", "command": command}]} if command else {"gates": []}
    files = {
        "pyproject.toml": PYPROJECT,
        "uv.lock": "version = 1\n",
        "app.py": "",
        ".hone-gates.json": json.dumps(gates),
        "AGENTS.md": readme,
    }
    return check(workspace_of(files), {})


class DescribeToolsThroughUv:
    @pytest.mark.parametrize("command", ["pytest", "python -m pytest", ".venv/bin/ruff check ."])
    def should_refute_a_tool_that_is_started_directly(self, command):
        assert verdict_of(uv_commands.check_tools_through_uv, command)["followed"] is False

    @pytest.mark.parametrize("command", ["uv run pytest", "uvx ruff check .", "git status"])
    def should_find_nothing_wrong_with_uv(self, command):
        assert verdict_of(uv_commands.check_tools_through_uv, command)["followed"] is None

    def should_read_what_the_documents_tell_people_to_run(self):
        readme = "Start:\n\n```bash\nsource .venv/bin/activate\n```\n"

        verdict = verdict_of(uv_commands.check_tools_through_uv, readme=readme)

        assert verdict["locations"] == [{"path": "AGENTS.md", "line": 4}]

    def should_not_take_another_file_for_an_environment(self):
        readme = "```bash\nsource ~/.settings.sh\n```\n"

        verdict = verdict_of(uv_commands.check_tools_through_uv, readme=readme)

        assert verdict["followed"] is not False


class DescribeCentralizedManagement:
    def should_refute_another_manager(self):
        verdict = verdict_of(uv_commands.check_centralized_management, "pip install -r needs.txt")

        assert verdict["followed"] is False
