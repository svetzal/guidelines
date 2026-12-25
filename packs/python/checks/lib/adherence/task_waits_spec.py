import pytest

from adherence.concurrency import check_structured_concurrency
from adherence.memory_disk import workspace_of

TWO = "a = asyncio.create_task(x())\n    b = asyncio.create_task(y())\n    "
MANY = "tasks = [asyncio.create_task(x(n)) for n in many]\n    "


def verdict_on(body):
    code = f"import asyncio\nfrom contextlib import suppress\nasync def go(many):\n    {body}\n"
    return check_structured_concurrency(workspace_of({"app.py": code}), {})


class DescribeTasksThatAreWaitedForOneAtATime:
    @pytest.mark.parametrize(
        "body",
        [
            TWO + "await a\n    await b",
            TWO + "return await a, await b",
            TWO + "first = await asyncio.wait_for(a, 5)\n    return first, await b",
            TWO + "try:\n        await a\n        await b\n    except OSError:\n        tell()",
            MANY + "for task in tasks:\n        await task",
            MANY + "return [await task for task in tasks]",
            "tasks = {n: asyncio.create_task(x(n)) for n in many}\n"
            "    return {n: await task for n, task in tasks.items()}",
            "tasks = []\n    for n in many:\n        tasks.append(asyncio.create_task(x(n)))\n"
            "    for task in tasks:\n        await task",
            "tasks = []\n    for n in many:\n        task = asyncio.create_task(x(n))\n"
            "        tasks.append(task)\n    for task in tasks:\n        await task",
            "tasks = [asyncio.ensure_future(x()), asyncio.ensure_future(y())]\n"
            "    for task in tasks:\n        await task",
        ],
    )
    def should_be_refuted(self, body):
        verdict = verdict_on(body)

        assert verdict["followed"] is False
        assert verdict["signals"]["tasks_that_nothing_waits_for"] == []

    @pytest.mark.parametrize(
        "body",
        [
            TWO + "await asyncio.gather(a, b)",
            TWO + "await asyncio.wait({a, b})\n    return a.result(), b.result()",
            TWO + "try:\n        await a\n        await b\n    finally:\n        b.cancel()",
            TWO + "try:\n        await a\n    except OSError:\n        tell()\n    await b",
            TWO + "with suppress(OSError):\n        await a\n    await b",
            TWO + "if many:\n        await a\n    else:\n        await b",
            "a = asyncio.create_task(x())\n    await a\n    b = asyncio.create_task(y())\n"
            "    await b",
            "a = asyncio.create_task(x())\n    await y()\n    await a",
            MANY + "await asyncio.gather(*tasks)",
            MANY + "for task in tasks:\n        try:\n            await task\n"
            "        except OSError:\n            tell()",
            MANY + "try:\n        for task in tasks:\n            await task\n    finally:\n"
            "        for task in tasks:\n            task.cancel()",
            "for n in many:\n        task = asyncio.create_task(x(n))\n        await task",
            TWO + "return a, b",
            "a = asyncio.create_task(x())\n    try:\n        await y()\n    finally:\n"
            "        a.cancel()",
            "self.a = asyncio.create_task(x())\n    self.b = asyncio.create_task(y())\n"
            "    await self.a\n    await self.b",
        ],
    )
    def should_not_be_refuted_when_the_others_are_not_left_behind(self, body):
        verdict = verdict_on(body)

        assert verdict["followed"] is None


class DescribeTasksThatAreWaitedForTogether:
    @pytest.mark.parametrize(
        "body",
        [
            TWO + "return await asyncio.gather(a, b)",
            TWO + "await asyncio.wait([a, b])",
            MANY + "if tasks:\n        await asyncio.gather(*tasks, return_exceptions=True)",
            "await asyncio.gather(*[asyncio.create_task(x(n)) for n in many])",
        ],
    )
    def should_be_sound(self, body):
        verdict = verdict_on(body)

        assert verdict["followed"] is None
        assert "to_judge" not in verdict

    @pytest.mark.parametrize(
        "body",
        [
            TWO + "await asyncio.wait([a, b], return_when=asyncio.FIRST_COMPLETED)",
            TWO + "await asyncio.wait([a, b], timeout=5)",
            TWO + "both = asyncio.gather(a, b)\n    return both",
            TWO + "keep(a)\n    await asyncio.gather(a, b)",
        ],
    )
    def should_be_a_question_when_one_can_go_on(self, body):
        assert len(verdict_on(body)["to_judge"]) == 1
