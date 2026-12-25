import pytest

from adherence import test_style
from adherence.memory_disk import workspace_of


def verdict_of(check, test):
    return check(workspace_of({"boat.py": "", "boat_spec.py": test}), {})


class DescribeInterfaceCheckedMocks:
    @pytest.mark.parametrize(
        ("made", "followed"),
        [("Mock()", False), ("MagicMock()", False), ("Mock(spec=Gateway)", True)],
    )
    def should_ask_for_the_interface(self, made, followed):
        test = (
            "from unittest.mock import MagicMock, Mock\n"
            f"def should_go():\n    gateway = {made}\n    assert gateway"
        )

        verdict = verdict_of(test_style.check_interface_checked_mocks, test)

        assert verdict["followed"] is followed


class DescribeNativeAssertions:
    def should_refute_a_unittest_case(self):
        test = (
            "import unittest\n"
            "class BoatTest(unittest.TestCase):\n"
            "    def test_go(self):\n"
            "        self.assertEqual(1, 1)\n"
        )

        assert verdict_of(test_style.check_native_assertions, test)["followed"] is False

    def should_not_take_mocks_for_unittest(self):
        test = "from unittest import mock\ndef should_go():\n    assert mock"

        assert verdict_of(test_style.check_native_assertions, test)["followed"] is not False


class DescribeColocatedSpecs:
    def should_tell_a_folder_of_tests_from_a_spec_beside_its_module(self):
        test = "def should_go():\n    assert True"
        settings = '[tool.pytest.ini_options]\npython_files = ["*_spec.py"]\n'
        files = {"pyproject.toml": settings, "src/a/boat.py": ""}
        beside = workspace_of(files | {"src/a/boat_spec.py": test})
        apart = workspace_of(files | {"tests/boat_spec.py": test})

        assert test_style.check_colocated_specs(beside, {})["followed"] is not False
        assert test_style.check_colocated_specs(apart, {})["followed"] is False


class DescribeParametrizedCases:
    def should_refute_a_procedure_that_is_written_again(self):
        test = "\n".join(
            f"def should_add_{n}():\n    found = add({n}, 1)\n\n    assert found == {n + 1}\n"
            for n in range(5)
        )

        assert verdict_of(test_style.check_parametrized_cases, test)["followed"] is False
