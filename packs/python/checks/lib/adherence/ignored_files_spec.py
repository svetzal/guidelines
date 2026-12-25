import pytest

from adherence.ignored_files import is_ignored
from adherence.memory_disk import workspace_of


class DescribeIsIgnored:
    @pytest.mark.parametrize(
        ("patterns", "answer"),
        [
            ("uv.lock", True),
            ("*.lock", True),
            ("/uv.lock", False),
            ("/app/uv.lock", True),
            ("app/", True),
            ("**/uv.lock", True),
            ("*.lock\n!uv.lock", False),
            ("# uv.lock", False),
            ("other.lock", False),
        ],
    )
    def should_read_the_patterns_as_git_does(self, patterns, answer):
        workspace = workspace_of({".gitignore": patterns, "app/uv.lock": ""}, "app")

        assert is_ignored(workspace.repository, "app/uv.lock") is answer

    def should_let_the_nearest_file_decide(self):
        workspace = workspace_of({".gitignore": "*.lock", "app/.gitignore": "!uv.lock"}, "app")

        assert is_ignored(workspace.repository, "app/uv.lock") is False
