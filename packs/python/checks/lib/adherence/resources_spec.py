import pytest

from adherence.memory_disk import workspace_of
from adherence.resources import check_resource_cleanup


def verdict_on(code, config=None):
    return check_resource_cleanup(workspace_of({"app.py": code}), config or {})


class DescribeResourceCleanup:
    @pytest.mark.parametrize(
        "code",
        [
            "text = path.open().read()",
            "import json\ndef read(name):\n    return json.load(open(name))",
            "def read(name):\n    return open(name).read()",
            "def read(name):\n    return Path(name).open().read()",
            "import json\ndata = json.load(path.open())",
            "for line in path.open():\n    print(line)",
            "def read(path):\n    stream = path.open()\n    return stream.read()",
            "def read(path):\n    stream = path.open()\n    text = stream.read()\n"
            "    stream.close()\n    return text",
            "import httpx\nanswer = httpx.Client().get(url)",
        ],
    )
    def should_refute_what_is_left_open_when_something_fails(self, code):
        assert verdict_on(code)["followed"] is False

    @pytest.mark.parametrize(
        "code",
        [
            "with path.open() as stream:\n    print(stream.read())",
            "def read(path):\n    stream = path.open()\n    try:\n        return stream.read()\n"
            "    finally:\n        stream.close()",
            "from contextlib import closing\nwith closing(path.open()) as stream:\n    pass",
            "def read(stack):\n    stream = stack.enter_context(path.open())\n"
            "    return stream.read()",
            "from contextlib import contextmanager\n@contextmanager\ndef opened(name):\n"
            "    stream = path.open()\n    yield stream",
        ],
    )
    def should_find_nothing_wrong_with_what_is_closed_on_every_path(self, code):
        verdict = verdict_on(code)

        assert verdict["followed"] is None
        assert "to_judge" not in verdict

    @pytest.mark.parametrize(
        "code",
        [
            "class Log:\n    def __init__(self, path):\n        self.stream = path.open('w')",
            "def opened(path):\n    return path.open()",
            "def opened(name):\n    return open(name)",
            "class Log:\n    def __enter__(self):\n        self.stream = open('log')",
            "def start(path):\n    stream = path.open()\n    return Reader(stream)",
        ],
    )
    def should_ask_about_what_is_handed_to_other_code(self, code):
        verdict = verdict_on(code)

        assert verdict["followed"] is None
        assert len(verdict["to_judge"]) == 1

    @pytest.mark.parametrize(
        "code",
        [
            "gateway.open(name)",
            "text = open(name).read()",
            "from PIL import Image\npicture = Image.open(name)",
            "from twilio.rest import Client\nclient = Client(account)",
            "import webbrowser\nwebbrowser.open(url)",
        ],
    )
    def should_leave_alone_other_functions_and_those_that_ruff_looks_at(self, code):
        assert verdict_on(code)["applicable"] is False

    def should_take_more_from_the_settings(self):
        config = {"resource_symbols": ["driver.connect"]}

        assert verdict_on("driver.connect(url).ping()", config)["followed"] is False
