import pytest

from adherence.memory_disk import workspace_of
from adherence.prechecks import check_prechecks


def verdict_on(code):
    return check_prechecks(workspace_of({"app.py": code}), {})


class DescribePrechecks:
    @pytest.mark.parametrize(
        "code",
        [
            "if path.exists():\n    path.unlink()",
            "import os\nif os.path.exists(name):\n    os.remove(name)",
            "from os.path import exists\nif exists(name):\n    text = open(name).read()",
            "if not folder.exists():\n    folder.mkdir()",
            "def read(path):\n    if not path.exists():\n        return ''\n"
            "    return path.read_text()",
        ],
    )
    def should_refute_a_question_whose_answer_can_be_old(self, code):
        assert verdict_on(code)["followed"] is False

    @pytest.mark.parametrize(
        "code",
        [
            "for path in folder.iterdir():\n    if path.is_file():\n        path.unlink()",
            "if path.exists():\n    print('it is there')",
            "if path.exists():\n    other.unlink()",
            "try:\n    if path.exists():\n        path.unlink()\nexcept OSError:\n    retry()",
        ],
    )
    def should_find_nothing_wrong_with_a_question_of_its_own_value(self, code):
        assert verdict_on(code)["followed"] is None

    def should_ask_about_a_message_of_its_own(self):
        code = (
            "def read(path):\n"
            "    if not path.exists():\n"
            "        raise NoSettings(path)\n"
            "    return path.read_text()\n"
        )

        verdict = verdict_on(code)

        assert verdict["followed"] is None
        assert verdict["to_judge"][0]["locations"] == [{"path": "app.py", "line": 2}]
