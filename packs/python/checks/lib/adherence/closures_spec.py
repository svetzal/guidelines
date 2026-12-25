import pytest

from adherence.closures import check_closure_bindings
from adherence.memory_disk import workspace_of


def verdict_on(code):
    return check_closure_bindings(workspace_of({"app.py": code}), {})


class DescribeClosureBindings:
    @pytest.mark.parametrize(
        "code",
        [
            "made = [lambda: n for n in range(3)]",
            "made = {n: lambda: n for n in range(3)}",
            "made = []\nfor n in range(3):\n    made.append(lambda: n)",
            "made = {}\nfor n in range(3):\n    made[n] = lambda: n",
            "made = []\nfor n in range(3):\n    def show():\n        return n\n"
            "    made.append(show)",
            "for n in range(3):\n    button.clicked.connect(lambda: show(n))",
            "for n in range(3):\n    Button(command=lambda: show(n))",
        ],
    )
    def should_refute_a_function_that_is_kept_and_reads_the_loop(self, code):
        verdict = verdict_on(code)

        assert verdict["followed"] is False
        assert [place["path"] for place in verdict["locations"]] == ["app.py"]

    @pytest.mark.parametrize(
        "code",
        [
            "made = [lambda n=n: n for n in range(3)]",
            "for n in range(3):\n    best = max(rows, key=lambda row: row[n])",
            "for n in range(3):\n    rows.sort(key=lambda row: row[n])",
            "for n in range(3):\n    found = []\n    found.append(lambda: n)",
        ],
    )
    def should_find_nothing_wrong_with_a_function_that_ends_with_its_round(self, code):
        assert verdict_on(code)["followed"] is None

    def should_ask_about_a_function_that_is_called_later(self):
        verdict = verdict_on("for n in range(3):\n    loop.call_soon(lambda: show(n))")

        assert verdict["followed"] is None
        assert verdict["to_judge"][0]["locations"] == [{"path": "app.py", "line": 2}]

    def should_not_apply_without_such_a_function(self):
        assert verdict_on("made = [n for n in range(3)]")["applicable"] is False
