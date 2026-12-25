import json

import pytest

from adherence import gate_checks
from adherence.memory_disk import workspace_of

PROJECT = {
    "pyproject.toml": '[project]\nname = "boats"\nversion = "1"\ndependencies = ["httpx>=0.28"]\n',
    "src/boats/__init__.py": "import httpx",
    "src/boats/boat_spec.py": "def should_float():\n    assert True",
}


def gates(*commands):
    listed = [{"name": "gate", "command": command} for command in commands]
    return {".hone-gates.json": json.dumps({"gates": listed}, indent=2)}


def workflow(steps, on="push"):
    return {
        ".github/workflows/ci.yml": (
            f"on: {on}\njobs:\n  test:\n    runs-on: ubuntu-latest\n    steps:\n{steps}"
        )
    }


def verdict_of(check, files, project=""):
    return check(workspace_of(PROJECT | files, project), {})


class DescribeLintGate:
    @pytest.mark.parametrize(
        "files",
        [
            gates("uv run ruff check ."),
            gates("uvx ruff check src"),
            workflow("      - run: uv run ruff check .\n"),
            workflow("      - run: |\n          uv sync\n          uv run ruff check\n"),
            workflow("      - run: >\n          uv run\n          ruff check\n          .\n"),
        ],
    )
    def should_find_ruff_in_a_gate(self, files):
        assert verdict_of(gate_checks.check_lint_gate, files)["followed"] is not False

    @pytest.mark.parametrize(
        "files",
        [
            {},
            gates("uv run pytest"),
            gates("uv run ruff check . || true"),
            gates("uv run ruff check --exit-zero ."),
            workflow("      - run: uv run ruff check .\n        continue-on-error: true\n"),
            workflow("      - run: uv run ruff check .\n", on="workflow_dispatch"),
        ],
    )
    def should_refute_gates_that_no_warning_can_stop(self, files):
        assert verdict_of(gate_checks.check_lint_gate, files)["followed"] is False

    @pytest.mark.parametrize(
        "files",
        [
            gates("make lint"),
            gates("uv run nox"),
            workflow("      - uses: ./.github/actions/lint\n"),
            {".github/workflows/ci.yml": "on: &a push\njobs: *a\n"},
        ],
    )
    def should_ask_about_what_it_cannot_follow(self, files):
        verdict = verdict_of(gate_checks.check_lint_gate, files)

        assert verdict["followed"] is None
        assert verdict["to_judge"]

    def should_read_the_gates_above_the_project(self):
        inside = {f"app/{path}": text for path, text in PROJECT.items()}
        files = inside | gates("cd app && uv run ruff check .")

        verdict = gate_checks.check_lint_gate(workspace_of(files, "app"), {})

        assert verdict["followed"] is not False

    def should_leave_a_gate_of_another_project_alone(self):
        inside = {f"app/{path}": text for path, text in PROJECT.items()}
        files = inside | gates("cd other && uv run ruff check .") | {"other/a.py": ""}

        verdict = gate_checks.check_lint_gate(workspace_of(files, "app"), {})

        assert verdict["followed"] is False


class DescribeFormatGate:
    def should_tell_a_look_from_a_repair(self):
        looks = verdict_of(gate_checks.check_format_gate, gates("uv run ruff format --check ."))
        repairs = verdict_of(gate_checks.check_format_gate, gates("uv run ruff format ."))

        assert looks["followed"] is not False
        assert repairs["followed"] is False


class DescribePassingTests:
    def should_ask_for_the_tests_in_a_gate(self):
        runs = verdict_of(gate_checks.check_passing_tests, gates("uv run pytest"))
        does_not = verdict_of(gate_checks.check_passing_tests, gates("uv run ruff check ."))

        assert runs["followed"] is not False
        assert does_not["followed"] is False


class DescribeCoverage:
    @pytest.mark.parametrize(
        "files",
        [
            gates("uv run pytest --cov --cov-fail-under=90"),
            gates("uv run pytest --cov")
            | {
                "pyproject.toml": PROJECT["pyproject.toml"]
                + "[tool.coverage.report]\nfail_under = 90\n"
            },
        ],
    )
    def should_find_a_floor(self, files):
        assert verdict_of(gate_checks.check_coverage, files)["followed"] is not False

    @pytest.mark.parametrize(
        "command",
        ["uv run pytest", "uv run pytest --cov", "uv run pytest --cov --cov-fail-under=0"],
    )
    def should_refute_coverage_that_nothing_holds_up(self, command):
        assert verdict_of(gate_checks.check_coverage, gates(command))["followed"] is False


class DescribeAudit:
    def should_refute_an_audit_of_the_auditor(self):
        assert verdict_of(gate_checks.check_audit, gates("uvx pip-audit"))["followed"] is False

    def should_accept_an_audit_of_what_the_project_exports(self):
        command = (
            "uv export --format requirements-txt --no-emit-project"
            " | uvx pip-audit -r /dev/stdin --disable-pip"
        )

        assert verdict_of(gate_checks.check_audit, gates(command))["followed"] is not False


class DescribeDistributions:
    def should_refute_another_builder(self):
        files = gates("uv run python -m build")

        assert verdict_of(gate_checks.check_distributions, files)["followed"] is False
