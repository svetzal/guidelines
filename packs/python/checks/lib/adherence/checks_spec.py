import pytest

from adherence import checks
from adherence.memory_disk import workspace_of


def verdict_of(check, code, config=None):
    return check(workspace_of({"app.py": code}), config or {})


class DescribeModernTypeSyntax:
    @pytest.mark.parametrize(
        ("code", "followed"),
        [
            ("from typing import List\nx: List[int] = []", None),
            ('from typing import Optional\nx: Optional["Boat"] = None', False),
            ('import typing\nx: typing.Union["Boat", int] = 1', False),
            ("from __future__ import annotations\nx: int = 1", False),
            ("def go(x: list[int] | None) -> None: ...", None),
        ],
    )
    def should_refute_annotations_that_are_put_off(self, code, followed):
        assert verdict_of(checks.check_modern_type_syntax, code)["followed"] is followed

    @pytest.mark.parametrize(("oldest", "followed"), [("3.9", False), ("3.10", None)])
    def should_refute_the_aliases_when_ruff_leaves_them_for_an_older_python(self, oldest, followed):
        files = {
            "pyproject.toml": f'[project]\nname = "boats"\nrequires-python = ">={oldest}"\n',
            "app.py": "from typing import Optional\nx: Optional[int] = None",
        }

        assert checks.check_modern_type_syntax(workspace_of(files), {})["followed"] is followed


class DescribeImmutableModels:
    @pytest.mark.parametrize(
        ("body", "is_wrong"),
        [("name: str", True), ("model_config = ConfigDict(frozen=True)", False)],
    )
    def should_ask_for_a_frozen_model(self, body, is_wrong):
        code = f"from pydantic import BaseModel, ConfigDict\nclass Boat(BaseModel):\n    {body}"

        verdict = verdict_of(checks.check_immutable_models, code)

        assert (verdict["followed"] is False) is is_wrong

    def should_tell_apart_models_with_one_name(self):
        frozen = "from dataclasses import dataclass\n@dataclass(frozen=True)\nclass Boat: ..."
        files = {"a.py": frozen, "b.py": frozen.replace("(frozen=True)", "")}

        verdict = checks.check_immutable_models(workspace_of(files), {})

        assert verdict["locations"] == [{"path": "b.py", "line": 3}]

    def should_find_a_frozen_base_in_another_module(self):
        files = {
            "a.py": "from pydantic import BaseModel\nclass Base(BaseModel, frozen=True): ...",
            "b.py": "from a import Base\nclass Boat(Base): ...",
        }

        assert checks.check_immutable_models(workspace_of(files), {})["followed"] is True


class DescribeMutableDefaults:
    @pytest.mark.parametrize(
        ("parameter", "followed"),
        [
            ("x=bytearray()", False),
            ("x: Sequence[int] = []", False),
            ("*, x: Mapping[str, int] | None = {}", False),
            ("x=[]", None),
            ("x: list[int] = []", None),
            ("x: Sequence[int] = ()", None),
            ("a, b=1, c: Sequence[int] = None", None),
        ],
    )
    def should_refute_only_what_ruff_passes_over(self, parameter, followed):
        verdict = verdict_of(checks.check_mutable_defaults, f"def go({parameter}): ...")

        assert verdict["followed"] is followed
