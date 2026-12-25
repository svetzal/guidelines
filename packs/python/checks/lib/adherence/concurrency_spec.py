import pytest

from adherence.concurrency import (
    check_async_timeouts,
    check_cancellation,
    check_nonblocking_async_io,
    check_structured_concurrency,
)
from adherence.memory_disk import workspace_of


def verdict_of(check, code, config=None):
    return check(workspace_of({"app.py": code}), config or {})


class DescribeNonblockingAsyncIo:
    @pytest.mark.parametrize(
        "code",
        [
            "import shutil\nasync def go():\n    shutil.rmtree(folder)",
            "from socket import create_connection\nasync def go():\n    create_connection(host)",
            "async def go(path):\n    return path.read_text()",
            "import time\ndef rest():\n    time.sleep(1)\nasync def go():\n    rest()",
            "import time\nclass A:\n    def rest(self):\n        time.sleep(1)\n"
            "    async def go(self):\n        self.rest()",
        ],
    )
    def should_refute_a_call_that_stops_the_loop(self, code):
        assert verdict_of(check_nonblocking_async_io, code)["followed"] is False

    @pytest.mark.parametrize(
        "code",
        [
            "from asyncio import sleep\nasync def go():\n    await sleep(1)",
            "import asyncio, time\nasync def go():\n    await asyncio.to_thread(time.sleep, 1)",
            "import asyncio, time\nasync def go():\n"
            "    await asyncio.to_thread(lambda: time.sleep(1))",
            "import time\nasync def go():\n    def later():\n        time.sleep(1)\n"
            "    return later",
        ],
    )
    def should_find_nothing_wrong_with_a_wait_that_lets_others_run(self, code):
        assert verdict_of(check_nonblocking_async_io, code)["followed"] is None

    def should_take_more_from_the_settings(self):
        config = {"blocking_symbols": ["cursor.execute"]}
        code = "async def go(cursor):\n    cursor.execute(text)"

        assert verdict_of(check_nonblocking_async_io, code, config)["followed"] is False

    @pytest.mark.parametrize("call", ["time.sleep(1)", "requests.get(url)", "open(name)"])
    def should_leave_to_ruff_what_an_async_function_calls_itself(self, call):
        code = f"import requests, time\nasync def go():\n    {call}"

        assert verdict_of(check_nonblocking_async_io, code)["followed"] is None


class DescribeStructuredConcurrency:
    @pytest.mark.parametrize(
        "code",
        [
            "import asyncio\nasync def go():\n    task = asyncio.create_task(work())\n"
            "    print(task.done())",
            "import asyncio\nasync def go():\n    asyncio.create_task(work()) if many else None",
            "import asyncio\nasync def go():\n    asyncio.get_running_loop().create_task(work())",
        ],
    )
    def should_refute_a_task_that_nothing_waits_for(self, code):
        assert verdict_of(check_structured_concurrency, code)["followed"] is False

    @pytest.mark.parametrize(
        "code",
        [
            "import asyncio\nasync def go():\n    task = asyncio.create_task(work())\n"
            "    await task",
            "import asyncio\nclass A:\n    def go(self):\n"
            "        self.task = asyncio.create_task(work())",
        ],
    )
    def should_ask_about_a_task_that_is_kept(self, code):
        verdict = verdict_of(check_structured_concurrency, code)

        assert verdict["followed"] is None
        assert len(verdict["to_judge"]) == 1

    @pytest.mark.parametrize(
        "body",
        [
            "asyncio.create_task(work())",
            "loop = asyncio.get_running_loop()\n    loop.create_task(work())",
        ],
    )
    def should_leave_to_ruff_a_task_without_a_name(self, body):
        code = f"import asyncio\nasync def go():\n    {body}"

        assert verdict_of(check_structured_concurrency, code)["followed"] is not False

    def should_find_nothing_wrong_with_a_group(self):
        code = (
            "import asyncio\n"
            "async def go():\n"
            "    async with asyncio.TaskGroup() as group:\n"
            "        group.create_task(work())\n"
        )

        verdict = verdict_of(check_structured_concurrency, code)

        assert verdict["followed"] is None
        assert "to_judge" not in verdict


def cancelled(body, before="", after=""):
    return (
        "import asyncio\n"
        "async def go(task):\n"
        f"    {before or 'pass'}\n"
        "    try:\n"
        "        await task\n"
        "    except asyncio.CancelledError as error:\n"
        f"        {body}\n"
        f"    {after or 'pass'}\n"
    )


class DescribeCancellation:
    @pytest.mark.parametrize(
        "code",
        [
            cancelled("pass"),
            cancelled("print(error)"),
            "import asyncio, contextlib\nasync def go():\n"
            "    with contextlib.suppress(asyncio.CancelledError):\n        await work()",
        ],
    )
    def should_refute_a_handler_that_ends_a_cancellation(self, code):
        assert verdict_of(check_cancellation, code)["followed"] is False

    @pytest.mark.parametrize(
        "code",
        [
            cancelled("raise"),
            cancelled("pass", before="task.cancel()"),
            "async def go():\n    try:\n        work()\n    except BaseException:\n        pass",
        ],
    )
    def should_find_nothing_wrong_when_the_caller_hears_or_asked_for_it(self, code):
        verdict = verdict_of(check_cancellation, code)

        assert verdict["followed"] is None
        assert "to_judge" not in verdict

    def should_ask_when_code_further_on_can_raise_it(self):
        verdict = verdict_of(check_cancellation, cancelled("kept = error", after="raise kept"))

        assert verdict["followed"] is None
        assert len(verdict["to_judge"]) == 1


class DescribeAsyncTimeouts:
    @pytest.mark.parametrize(
        "line",
        [
            "httpx.AsyncClient(timeout=None)",
            "await asyncio.wait_for(work(), None)",
            "await asyncio.open_connection(host, 80)",
            "aiohttp.ClientTimeout(total=None)",
        ],
    )
    def should_refute_a_wait_without_an_end(self, line):
        code = f"import aiohttp, asyncio, httpx\nasync def go():\n    {line}"

        assert verdict_of(check_async_timeouts, code)["followed"] is False

    @pytest.mark.parametrize(
        "body",
        [
            "    await asyncio.wait_for(asyncio.open_connection(host, 80), 5)",
            "    async with asyncio.timeout(5):\n        await asyncio.open_connection(host, 80)",
            "    opening = asyncio.open_connection(host, 80)\n"
            "    await asyncio.wait_for(opening, 5)",
        ],
    )
    def should_find_nothing_wrong_with_a_wait_that_ends(self, body):
        code = f"import asyncio\nasync def go():\n{body}"

        assert verdict_of(check_async_timeouts, code)["followed"] is None
