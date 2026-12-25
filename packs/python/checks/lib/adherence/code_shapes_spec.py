import pytest

from adherence.code_shapes import check_comprehensions, check_data_models, check_typed_contracts
from adherence.memory_disk import workspace_of


def verdict_of(check, code):
    return check(workspace_of({"app.py": code}), {})


class DescribeTypedContracts:
    @pytest.mark.parametrize(
        "code",
        [
            "def go(name) -> None: ...",
            "def go(name: str): ...",
            "class A:\n    def go(self, *names) -> None: ...",
            "class A:\n    def __init__(self, name): ...",
        ],
    )
    def should_refute_a_public_function_without_a_type(self, code):
        assert verdict_of(check_typed_contracts, code)["followed"] is False

    @pytest.mark.parametrize(
        "code",
        [
            "def go(name: str) -> None: ...",
            "def go() -> None:\n    def inner(name): ...",
            "class A:\n    def __init__(self, name: str): ...\n    def _own(self, name): ...",
            "from typing import Any\ndef go(name: Any) -> None: ...",
            "def go() -> None: ...\nclass _A:\n    def show(self, name): ...",
        ],
    )
    def should_look_only_at_what_others_can_call(self, code):
        assert verdict_of(check_typed_contracts, code)["followed"] is None

    def should_ask_about_any_inside_a_type(self):
        code = "from typing import Any\ndef go(name: dict[str, Any]) -> None: ..."

        verdict = verdict_of(check_typed_contracts, code)

        assert verdict["followed"] is None
        assert len(verdict["to_judge"]) == 1


class DescribeDataModels:
    @pytest.mark.parametrize(
        "code",
        [
            "from dataclasses import dataclass\n@dataclass(frozen=True)\nclass A:\n    name: str",
            "import dataclasses\n@dataclasses.dataclass\nclass A:\n    name: str",
            "from attrs import define\n@define\nclass A:\n    name: str",
            "from pydantic.v1 import BaseModel\nclass A(BaseModel):\n    name: str",
        ],
    )
    def should_refute_another_kind_of_container(self, code):
        assert verdict_of(check_data_models, code)["followed"] is False

    def should_ask_about_a_dataclass_that_does_something(self):
        code = (
            "from dataclasses import dataclass\n"
            "@dataclass\n"
            "class Sender:\n"
            "    gateway: Gateway\n"
            "    def send(self): ...\n"
        )

        verdict = verdict_of(check_data_models, code)

        assert verdict["followed"] is None
        assert len(verdict["to_judge"]) == 1

    @pytest.mark.parametrize(
        "code",
        [
            "from pydantic import BaseModel\nclass A(BaseModel):\n    name: str",
            "from pydantic import BaseModel\nfrom pydantic.dataclasses import dataclass\n"
            "class A(BaseModel): ...\n@dataclass\nclass B:\n    name: str",
        ],
    )
    def should_find_nothing_wrong_with_models_that_validate(self, code):
        assert verdict_of(check_data_models, code)["followed"] is None


class DescribeComprehensions:
    @pytest.mark.parametrize(
        "code",
        [
            "x = [d for a in b for c in a for d in c]",
            "x = [[d for c in a for d in c] for a in b]",
            "x = {k: [sum(i for i in j) for j in v] for k, v in b}",
        ],
    )
    def should_refute_more_than_two_levels(self, code):
        assert len(verdict_of(check_comprehensions, code)["locations"]) == 1

    @pytest.mark.parametrize(
        "code",
        [
            "x = [c for a in b for c in a]",
            "x = [[c for c in a] for a in b]",
            "x = sorted(a for a in [c for c in [e for e in f]])",
        ],
    )
    def should_find_nothing_wrong_with_two(self, code):
        assert verdict_of(check_comprehensions, code)["followed"] is None
