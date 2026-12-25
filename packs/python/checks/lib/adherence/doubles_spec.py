import pytest

from adherence.memory_disk import workspace_of
from adherence.test_style import check_interface_checked_mocks

IMPORTS = "import pytest\nfrom unittest.mock import AsyncMock, Mock\n"
FIXTURE = "@pytest.fixture\ndef client():\n    return AsyncMock()\n"


def verdict_on(body, **files):
    """What the check says of the body of a test, or of whole modules."""
    test = f"async def should_go():\n    {body}\n" if body else ""
    texts = {f"{name}.py": IMPORTS + text for name, text in files.items()}
    return check_interface_checked_mocks(workspace_of({"boat_spec.py": IMPORTS + test} | texts), {})


class DescribeAsyncMocks:
    @pytest.mark.parametrize(
        "body",
        [
            "client = AsyncMock()\n    client.fetch.return_value = 1",
            "client = AsyncMock()\n    await go(client)\n    client.fetch.assert_awaited_once()",
            "client = AsyncMock()\n    client.name = 'a'",
            "client = AsyncMock(status=200)",
            "client = AsyncMock(return_value=1)\n    client.fetch.side_effect = OSError",
            "gateway = Mock(spec=Gateway)\n    gateway.session = AsyncMock()\n"
            "    gateway.session.get.return_value = 1",
        ],
    )
    def should_refute_one_that_stands_for_an_object(self, body):
        verdict = verdict_on(body)

        assert verdict["followed"] is False
        assert verdict["signals"]["async_mocks_of_objects"] == 1

    @pytest.mark.parametrize(
        "body",
        [
            "gateway.fetch = AsyncMock(return_value=1)",
            "gateway.fetch = AsyncMock()",
            "self.gateway.fetch = AsyncMock()",
            "fetch = AsyncMock()\n    await fetch(1)",
            "fetch = AsyncMock()\n    await go(fetch)\n    fetch.assert_awaited_once_with(1)",
            "fetch = AsyncMock()\n    fetch.side_effect = OSError",
            "monkeypatch.setattr(gateway, 'fetch', AsyncMock(return_value=1))",
        ],
    )
    def should_find_nothing_wrong_with_one_that_stands_for_a_function(self, body):
        verdict = verdict_on(body)

        assert verdict["followed"] is None
        assert verdict["signals"]["async_mocks_of_functions"] == 1
        assert "to_judge" not in verdict

    @pytest.mark.parametrize(
        "body",
        [
            "await go(AsyncMock())",
            "client = AsyncMock()\n    await go(client)",
            "client = AsyncMock()\n    client.__aenter__.return_value = 1",
            "client = AsyncMock()\n    client = Client()\n    client.fetch.name = 1",
        ],
    )
    def should_ask_about_the_rest(self, body):
        verdict = verdict_on(body)

        assert verdict["followed"] is None
        assert verdict["to_judge"][0]["locations"][0]["path"] == "boat_spec.py"

    def should_accept_one_with_an_interface(self):
        assert verdict_on("client = AsyncMock(spec=Client)")["followed"] is True
        assert verdict_on("client = AsyncMock()\n    client.mock_add_spec(Client)")["followed"]


class DescribeAsyncMocksOfFixtures:
    USE = "async def should_go(client):\n    client.fetch.return_value = 1\n"

    def should_follow_a_fixture_into_the_tests_that_ask_for_it(self):
        verdict = verdict_on("", app_spec=FIXTURE + self.USE)

        assert verdict["locations"] == [{"path": "app_spec.py", "line": 5}]

    def should_follow_one_of_a_conftest(self):
        verdict = verdict_on("", conftest=FIXTURE, app_spec=self.USE)

        assert verdict["locations"] == [{"path": "conftest.py", "line": 5}]

    def should_not_mix_up_fixtures_with_one_name(self):
        own = "@pytest.fixture\ndef client():\n    return Client()\n"

        verdict = verdict_on("", conftest=FIXTURE, app_spec=own + self.USE)

        assert verdict["followed"] is None

    def should_follow_what_a_class_keeps(self):
        test = (
            "class DescribeBoat:\n"
            "    def setup_method(self):\n"
            "        self.client = AsyncMock()\n"
            "    async def should_go(self):\n"
            "        self.client.fetch.assert_awaited_once()\n"
        )

        assert verdict_on("", app_spec=test)["followed"] is False
