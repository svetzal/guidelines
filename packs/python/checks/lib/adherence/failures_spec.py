import pytest

from adherence.failures import check_caught, check_domain_errors, check_suppressed
from adherence.memory_disk import workspace_of


def handler(clause, body):
    return f"try:\n    work()\n{clause}\n    {body}\n"


def verdict_of(check, code):
    return check(workspace_of({"app.py": code}), {})


class DescribeCaught:
    @pytest.mark.parametrize(
        ("clause", "body"),
        [
            ("except:", "raise"),
            ("except BaseException:", "tell()"),
            ("except Exception:", "..."),
            ("except (ValueError, Exception):", "'''nothing to do'''"),
        ],
    )
    def should_refute_a_clause_that_hides_what_it_does_not_know(self, clause, body):
        assert verdict_of(check_caught, handler(clause, body))["followed"] is False

    def should_ask_about_a_clause_that_catches_everything_and_goes_on(self):
        verdict = verdict_of(check_caught, handler("except Exception:", "tell()"))

        assert verdict["followed"] is None
        assert verdict["to_judge"][0]["locations"] == [{"path": "app.py", "line": 3}]

    @pytest.mark.parametrize(
        ("clause", "body"),
        [
            ("except ValueError:", "tell()"),
            ("except BaseException:", "raise"),
            ("except Exception as error:", "raise Failed() from error"),
            ("except:", "tell()"),
            ("except Exception:", "pass"),
        ],
    )
    def should_find_nothing_wrong_with_a_clause_that_knows_or_raises_or_is_for_ruff(
        self, clause, body
    ):
        verdict = verdict_of(check_caught, handler(clause, body))

        assert verdict["followed"] is None
        assert "to_judge" not in verdict


class DescribeSuppressed:
    @pytest.mark.parametrize(
        "code",
        [
            "try:\n    work()\n    rest()\nexcept FileNotFoundError:\n    pass",
            "from contextlib import suppress\nwith suppress(Exception):\n    work()",
        ],
    )
    def should_refute_an_empty_clause_and_a_wide_suppression(self, code):
        assert verdict_of(check_suppressed, code)["followed"] is False

    @pytest.mark.parametrize(
        "code",
        [
            "import contextlib\nwith contextlib.suppress(FileNotFoundError):\n    work()",
            handler("except FileNotFoundError:", "pass"),
            "import contextlib\nwith contextlib.suppress(OSError):\n    pass\n"
            + handler("except OSError:", "pass\nelse:\n    tell()"),
        ],
    )
    def should_find_nothing_wrong_with_a_named_one_or_one_for_ruff(self, code):
        assert verdict_of(check_suppressed, code)["followed"] is not False


class DescribeDomainErrors:
    def should_refute_a_bare_clause_that_ruff_passes_over(self):
        verdict = verdict_of(check_domain_errors, handler("except:", "raise"))

        assert verdict["locations"] == [{"path": "app.py", "line": 3}]

    def should_refute_a_generic_raise(self):
        verdict = verdict_of(check_domain_errors, "raise Exception('no')")

        assert verdict["locations"] == [{"path": "app.py", "line": 1}]

    def should_find_the_exceptions_of_the_project_through_each_other(self):
        code = "class A(ValueError): ...\nclass B(A): ...\nclass C: ...\nraise B()"

        verdict = verdict_of(check_domain_errors, code)

        assert verdict["followed"] is None
        assert verdict["signals"]["domain_exceptions"] == ["app.py::A", "app.py::B"]
