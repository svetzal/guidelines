import pytest

from adherence.memory_disk import workspace_of
from adherence.suppressions import check_suppressions


def verdict_on(line):
    return check_suppressions(workspace_of({"app.py": line}), {})


class DescribeSuppressions:
    @pytest.mark.parametrize("line", ["import os  # noqa: F401", "import os  # ruff: noqa: F401"])
    def should_refute_one_that_does_not_say_why(self, line):
        assert verdict_on(line)["followed"] is False

    def should_accept_one_with_a_rule_and_a_reason(self):
        verdict = verdict_on("import os  # noqa: F401 - the plugin needs it at import")

        assert verdict["followed"] is not False

    def should_leave_to_ruff_one_that_names_no_rule(self):
        assert verdict_on("import os  # noqa")["followed"] is not False

    def should_not_take_text_for_a_comment(self):
        assert verdict_on("text = '# noqa'")["followed"] is not False
