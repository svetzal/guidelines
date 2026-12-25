import pytest

from adherence.memory_disk import workspace_of
from adherence.test_shapes import check_outcomes, check_shared_fixtures, check_test_tasks

FIXTURE = "import pytest\n@pytest.fixture\ndef boat():\n    return Boat()\n"


class DescribeSharedFixtures:
    def should_refute_a_fixture_that_two_files_have(self):
        text = "from boats import Boat\n" + FIXTURE

        verdict = check_shared_fixtures(workspace_of({"a_spec.py": text, "b_spec.py": text}), {})

        assert [place["path"] for place in verdict["locations"]] == ["a_spec.py", "b_spec.py"]

    def should_tell_apart_what_the_same_name_stands_for(self):
        files = {
            "a_spec.py": "from boats import Boat\n" + FIXTURE,
            "b_spec.py": "from ships import Boat\n" + FIXTURE,
            "c_spec.py": "class Boat: ...\n" + FIXTURE,
            "d_spec.py": "class Boat: ...\n" + FIXTURE,
        }

        assert check_shared_fixtures(workspace_of(files), {})["followed"] is None


class DescribeOutcomes:
    @pytest.fixture
    def verdict_on(self):
        def _verdict_on(test, helper="", code=""):
            files = {"app_spec.py": test, "conftest.py": helper, "app.py": code}
            return check_outcomes(workspace_of(files), {})

        return _verdict_on

    @pytest.mark.parametrize("body", ["go()", "print(go())", "found = go()"])
    def should_refute_a_test_that_only_runs_the_code(self, verdict_on, body):
        verdict = verdict_on(f"def should_go():\n    {body}")

        assert verdict["locations"] == [{"path": "app_spec.py", "line": 1}]

    @pytest.mark.parametrize(
        "body",
        [
            "assert go()",
            "self.assertEqual(go(), 1)",
            "gateway.send.assert_called_once()",
            "with pytest.raises(ValueError):\n        go()",
            "check_that(go())",
        ],
    )
    def should_find_nothing_wrong_with_a_test_that_an_outcome_can_fail(self, verdict_on, body):
        helper = "def check_that(found):\n    assert found"

        verdict = verdict_on(f"def should_go():\n    {body}", helper)

        assert verdict["followed"] is None
        assert "to_judge" not in verdict

    def should_ask_about_a_test_of_code_that_can_refuse(self, verdict_on):
        code = "def validate(boat):\n    if not boat:\n        raise ValueError(boat)"

        verdict = verdict_on("def should_accept():\n    validate(1)", code=code)

        assert verdict["followed"] is None
        assert len(verdict["to_judge"]) == 1

    def should_leave_a_skipped_test_alone(self, verdict_on):
        test = "import pytest\n@pytest.mark.skip\ndef should_go():\n    go()"

        assert verdict_on(test)["followed"] is None


class DescribeTestTasks:
    @pytest.mark.parametrize(
        ("body", "followed"),
        [
            ("asyncio.create_task(go())", False),
            ("task = asyncio.create_task(go())\n    task.cancel()", False),
            ("task = asyncio.create_task(go())\n    await task", None),
            ("tasks = [asyncio.create_task(go())]\n    await asyncio.gather(*tasks)", None),
        ],
    )
    def should_refute_a_task_that_can_outlive_its_test(self, body, followed):
        test = f"import asyncio\nasync def should_go():\n    {body}"

        verdict = check_test_tasks(workspace_of({"app_spec.py": test}), {})

        assert verdict["followed"] is followed
