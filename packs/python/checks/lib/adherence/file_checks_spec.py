import pytest

from adherence import file_checks
from adherence.memory_disk import workspace_of

LOCK = 'version = 1\nrequires-python = ">=3.12"\n\n[[package]]\nname = "boats"\nversion = "1"\n'


def pyproject(more="", dependencies="[]"):
    return (
        '[project]\nname = "boats"\nversion = "1"\nrequires-python = ">=3.12"\n'
        f"dependencies = {dependencies}\n{more}"
    )


def verdict_of(check, files):
    return check(workspace_of({"pyproject.toml": pyproject()} | files), {})


class DescribeLockfile:
    def should_accept_a_lock_that_fits(self):
        lock = LOCK + 'source = { virtual = "." }\n'

        verdict = verdict_of(file_checks.check_lockfile, {"uv.lock": lock})

        assert verdict["followed"] is not False

    @pytest.mark.parametrize(
        "files",
        [
            {},
            {"uv.lock": LOCK, ".gitignore": "uv.lock\n"},
            {
                "uv.lock": LOCK + 'source = { virtual = "." }\n',
                "pyproject.toml": pyproject(dependencies='["httpx>=0.28"]'),
            },
        ],
    )
    def should_refute_a_lock_that_is_absent_ignored_or_old(self, files):
        assert verdict_of(file_checks.check_lockfile, files)["followed"] is False


class DescribePinnedPython:
    @pytest.mark.parametrize(
        ("files", "is_wrong"),
        [
            ({".python-version": "3.12\n"}, False),
            ({".python-version": "3.11\n"}, True),
            ({}, True),
        ],
    )
    def should_compare_the_pin_with_the_project(self, files, is_wrong):
        verdict = verdict_of(file_checks.check_pinned_python, files | {"uv.lock": LOCK})

        assert (verdict["followed"] is False) is is_wrong


class DescribeDependencyRoles:
    def should_refute_a_test_tool_that_users_have_to_install(self):
        files = {"pyproject.toml": pyproject(dependencies='["pytest>=8"]'), "a.py": ""}

        assert verdict_of(file_checks.check_dependency_roles, files)["followed"] is False

    def should_accept_it_in_a_group(self):
        files = {"pyproject.toml": pyproject('[dependency-groups]\ndev = ["pytest>=8"]\n')}

        verdict = verdict_of(file_checks.check_dependency_roles, files | {"a.py": ""})

        assert verdict["followed"] is not False


class DescribeSrcLayout:
    def should_tell_a_package_at_the_top_from_one_in_src(self):
        build = '[build-system]\nrequires = ["hatchling"]\nbuild-backend = "hatchling.build"\n'
        files = {"pyproject.toml": pyproject(build), "README.md": "# Boats"}

        at_top = verdict_of(file_checks.check_src_layout, files | {"boats/__init__.py": ""})
        inside = verdict_of(file_checks.check_src_layout, files | {"src/boats/__init__.py": ""})

        assert at_top["followed"] is False
        assert inside["followed"] is not False
