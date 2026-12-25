"""The checks on asyncio: what blocks it, how long it waits, and who waits for its tasks."""

import ast
from collections.abc import Iterator
from typing import NamedTuple

from .names import Names, chain_of, dotted, inside, scope_of, values_of
from .predicates import (
    call_name,
    guarded_by_call,
    judged,
    keyword_map,
    location,
    matches_symbol,
    not_applicable,
    question,
    unparse,
)
from .task_waits import is_waited_for_with_the_others, waited_for_one_at_a_time
from .test_shapes import is_left_behind

EXECUTORS = {"run_in_executor", "run_in_threadpool", "run_sync", "submit", "to_thread"}

# Ruff refuses these when an async function calls them itself (ASYNC210, ASYNC221, ASYNC230,
# ASYNC250 and ASYNC251), so this check looks only for a function between them.
SEEN_BY_RUFF = {
    "httpx.delete",
    "httpx.get",
    "httpx.head",
    "httpx.patch",
    "httpx.post",
    "httpx.put",
    "httpx.request",
    "input",
    "os.system",
    "requests.delete",
    "requests.get",
    "requests.head",
    "requests.patch",
    "requests.post",
    "requests.put",
    "requests.request",
    "subprocess.call",
    "subprocess.check_call",
    "subprocess.check_output",
    "subprocess.run",
    "time.sleep",
    "urllib.request.urlopen",
}
# These wait for something outside the process, and stop the whole loop while they do.
BLOCKS = SEEN_BY_RUFF | {"socket.create_connection", "urllib.request.urlretrieve"}
# These wait for a disk, and block just the same.
USES_DISK = {"shutil.copy", "shutil.copyfile", "shutil.copytree", "shutil.rmtree"}
USES_DISK_OF_PATH = {"read_bytes", "read_text", "write_bytes", "write_text"}


class _Call(NamedTuple):
    name: str
    place: dict


def _async_functions(workspace) -> list[tuple[object, ast.AsyncFunctionDef]]:
    return [
        (module, node)
        for module in workspace.production
        for node in module.functions()
        if isinstance(node, ast.AsyncFunctionDef)
    ]


def _shown(calls: list[_Call]) -> list[dict]:
    return [
        {"where": f"{one.place['path']}:{one.place['line']}", "call": one.name} for one in calls
    ]


# --- What blocks --------------------------------------------------------------------------


def check_nonblocking_async_io(workspace, config):
    """nonblocking-async-io and uv/keep-blocking-io-out-of-async"""
    more = set(config.get("blocking_symbols", []))
    functions = _async_functions(workspace)
    blocking: list[_Call] = []
    for module, function in functions:
        names = Names(module)
        helpers = _helpers_that_block(module, names, more)
        for call in _calls_that_wait_here(module, function):
            place = location(module.relative, call.lineno)
            if names.of_call(call) in SEEN_BY_RUFF:
                continue
            if _blocks(names, call, more) or _uses_disk(names, call):
                blocking.append(_Call(unparse(call.func), place))
            elif _own_name(call) in helpers:
                name = f"{unparse(call.func)}, which calls {helpers[_own_name(call)]}"
                blocking.append(_Call(name, place))
    signals = {
        "async_functions": len(functions),
        "blocking_calls_in_async": _shown(blocking),
    }
    if not functions:
        return not_applicable(signals, ["no async functions in production code"])
    faults = []
    if blocking:
        text = (
            f"{len(blocking)} blocking call(s) inside async functions: "
            f"{'; '.join(sorted({one.name for one in blocking})[:6])}"
        )
        faults.append((text, [one.place for one in blocking]))
    said = [
        f"none of the {len(functions)} async function(s) makes a call that this check knows to "
        "block",
        "A check knows the common calls. The setting blocking_symbols names more, such as those "
        "of a database driver.",
    ]
    return judged(signals, faults, [], said)


def _calls_that_wait_here(module, function: ast.AST) -> Iterator[ast.Call]:
    """The calls that run in the loop: not awaited, and not handed to a thread."""
    for node in inside(function):
        if not isinstance(node, ast.Call) or isinstance(module.parents.get(node), ast.Await):
            continue
        around = [one for one in chain_of(module, node) if isinstance(one, ast.Call)]
        if not any(call_name(one).rsplit(".", 1)[-1] in EXECUTORS for one in around):
            yield node


def _blocks(names: Names, call: ast.Call, more: set[str]) -> bool:
    return names.of_call(call) in BLOCKS or matches_symbol(call_name(call), more)


def _uses_disk(names: Names, call: ast.Call) -> bool:
    if isinstance(call.func, ast.Attribute) and call.func.attr in USES_DISK_OF_PATH:
        return True
    return names.of_call(call) in USES_DISK


def _own_name(call: ast.Call) -> str:
    """`load` for `load()`, and `self.load` for `self.load()`."""
    name = dotted(call.func)
    return name if name.count(".") == name.startswith("self.") else ""


def _helpers_that_block(module, names: Names, more: set[str]) -> dict[str, str]:
    """The plain functions of this module that block, with a call that does."""
    found = {}
    for node in ast.walk(module.tree):
        if not isinstance(node, ast.FunctionDef):
            continue
        parent = module.parents.get(node)
        if not isinstance(parent, (ast.Module, ast.ClassDef)):
            continue
        for call in inside(node):
            if isinstance(call, ast.Call) and _blocks(names, call, more):
                prefix = "self." if isinstance(parent, ast.ClassDef) else ""
                found[prefix + node.name] = unparse(call.func)
                break
    return found


# --- Who waits for a task -----------------------------------------------------------------

GROUPS = {"asyncio.TaskGroup", "anyio.create_task_group", "trio.open_nursery"}
STARTS = {"asyncio.create_task", "asyncio.ensure_future"}
# Work beside the caller that asyncio does not know of.
STARTS_OTHERWISE = {
    "ProcessPoolExecutor",
    "Thread",
    "ThreadPoolExecutor",
    "run_coroutine_threadsafe",
    "start_soon",
}
LOOPS = {"asyncio.get_event_loop", "asyncio.get_running_loop", "asyncio.new_event_loop"}


def _tasks_in(workspace) -> tuple[dict[str, int], dict[str, list[_Call]]]:
    """How much work starts beside the code, and what becomes of each task outside a group."""
    counts = {
        "groups_and_gathers": 0,
        "threads_and_pools": 0,
        "tasks_without_a_name": 0,
        "tasks_waited_for_together": 0,
    }
    found: dict[str, list[_Call]] = {"lost": [], "one at a time": [], "kept": []}
    for module in workspace.production:
        names = Names(module)
        loose = []
        for call in module.calls():
            if names.of_call(call) in GROUPS | {"asyncio.gather"}:
                counts["groups_and_gathers"] += 1
            elif _is_seen_by_ruff(module, names, call):
                counts["tasks_without_a_name"] += 1
            elif _starts_a_loose_task(names, call):
                loose.append(call)
            elif call_name(call).rsplit(".", 1)[-1] in STARTS_OTHERWISE:
                counts["threads_and_pools"] += 1
        for call, kind in _fates_of(module, names, loose):
            if kind == "with the others":
                counts["tasks_waited_for_together"] += 1
                continue
            place = location(module.relative, call.lineno)
            found[kind].append(_Call(unparse(call.func), place))
    return counts, found


def check_structured_concurrency(workspace, config):
    """structured-concurrent-lifetimes and uv/structure-concurrent-task-lifetimes"""
    counts, found = _tasks_in(workspace)
    lost, alone, kept = found.values()
    signals = counts | {
        "tasks_that_nothing_waits_for": _shown(lost),
        "tasks_waited_for_one_at_a_time": _shown(alone),
        "tasks_outside_a_group": _shown(kept),
    }
    if not (any(counts.values()) or any(found.values())):
        return not_applicable(signals, ["production code starts nothing that runs beside it"])
    faults = []
    if lost:
        text = f"{len(lost)} task(s) are started outside a group, and nothing waits for them"
        faults.append((text, [one.place for one in lost]))
    if alone:
        text = (
            f"{len(alone)} place(s) start tasks outside a group and wait for them one at a time, "
            "so when one fails, the others are left behind"
        )
        faults.append((text, [one.place for one in alone]))
    questions = []
    if kept:
        text = (
            f"{len(kept)} task(s) are started outside a group and kept. Look whether each is "
            "awaited or cancelled on every path, also when another one fails."
        )
        questions.append(question(text, [one.place for one in kept]))
    said = [
        f"{counts['groups_and_gathers']} task group(s) or gather(s), and no task with a name that "
        "nothing waits for, or that another one can leave behind",
        "A check cannot tell whether every task ends before the code that needs it goes on. It "
        "does not look at who waits for a thread or a pool.",
    ]
    return judged(signals, faults, questions, said)


def _fates_of(module, names: Names, starts: list[ast.Call]) -> list[tuple[ast.Call, str]]:
    alone = {id(call) for call in waited_for_one_at_a_time(module, names, starts)}
    fates = []
    for call in starts:
        if is_left_behind(module, call) and not _is_cancelled(module, call):
            fates.append((call, "lost"))
        elif id(call) in alone:
            fates.append((call, "one at a time"))
        elif is_waited_for_with_the_others(module, names, call):
            fates.append((call, "with the others"))
        else:
            fates.append((call, "kept"))
    return fates


def _is_cancelled(module, call: ast.Call) -> bool:
    """`task.cancel()` ends a task too. Whether that comes on every path is for a person."""
    parent = module.parents.get(call)
    targets = parent.targets if isinstance(parent, ast.Assign) else []
    names = {unparse(target) for target in targets}
    return any(
        isinstance(node, ast.Attribute) and node.attr == "cancel" and unparse(node.value) in names
        for node in ast.walk(scope_of(module, call))
    )


def _is_seen_by_ruff(module, names: Names, call: ast.Call) -> bool:
    """RUF006 refuses a task that is not even given a name."""
    if not isinstance(module.parents.get(call), ast.Expr):
        return False
    function = call.func
    owner = function.value if isinstance(function, ast.Attribute) else None
    values = values_of(scope_of(module, call), owner.id) if isinstance(owner, ast.Name) else []
    return names.of_call(call) in STARTS or any(names.of_call(one) in LOOPS for one in values)


def _starts_a_loose_task(names: Names, call: ast.Call) -> bool:
    if names.of_call(call) in STARTS:
        return True
    function = call.func
    if not isinstance(function, ast.Attribute) or function.attr != "create_task":
        return False
    is_loop = isinstance(function.value, ast.Call) and names.of_call(function.value) in LOOPS
    return is_loop or dotted(function.value).rsplit(".", 1)[-1] in {"loop", "_loop"}


# --- Cancelling ---------------------------------------------------------------------------

LETS_THROUGH = {"anyio.get_cancelled_exc_class", "asyncio.CancelledError", "CancelledError"}


def swallowed(workspace) -> tuple[list[dict], list[dict]]:
    """Where a task hides that it was cancelled, and where only a person can tell."""
    helpers = {
        node.name
        for module in workspace.production
        for node in module.functions()
        if any(isinstance(one, ast.Raise) for one in inside(node))
    }
    faults: list[dict] = []
    unsure: list[dict] = []
    for module, function in _async_functions(workspace):
        names = Names(module)
        for node in inside(function):
            hides_at = _hides_cancellation(names, function, node)
            if hides_at is None or _is_after_cancel(function, node):
                continue
            place = location(module.relative, hides_at.lineno)
            can_raise = _raises_later(function, node) or _calls_one_of(hides_at, helpers)
            (unsure if can_raise else faults).append(place)
    return faults, unsure


def _hides_cancellation(names: Names, function: ast.AST, node: ast.AST) -> ast.AST | None:
    """The handler or `suppress` that ends a cancellation, when what is in it can be cancelled."""
    if isinstance(node, (ast.With, ast.AsyncWith)):
        for item in node.items:
            call = item.context_expr
            hides = names.of_call(call) == "contextlib.suppress" and any(
                _is_cancellation(names, one) for one in call.args
            )
            if hides and _waits(node.body):
                return call
        return None
    if not isinstance(node, ast.Try) or not _waits(node.body):
        return None
    for handler in node.handlers:
        kind = handler.type
        parts = kind.elts if isinstance(kind, ast.Tuple) else [kind]
        if kind is None or any(_is_cancellation(names, one) for one in parts):
            raises = any(isinstance(one, ast.Raise) for one in inside(handler))
            return None if raises else handler
    return None


def _is_cancellation(names: Names, node: ast.AST) -> bool:
    return names.of(node) in LETS_THROUGH | {"BaseException"}


def _waits(body: list[ast.stmt]) -> bool:
    kinds = (ast.Await, ast.AsyncFor, ast.AsyncWith)
    return any(
        isinstance(node, kinds) for statement in body for node in [statement, *inside(statement)]
    )


def _is_after_cancel(function: ast.AST, node: ast.AST) -> bool:
    """`task.cancel()` and then a wait for that task, which ends by being cancelled."""
    return any(
        isinstance(one, ast.Call)
        and isinstance(one.func, ast.Attribute)
        and one.func.attr == "cancel"
        and one.lineno <= node.end_lineno
        for one in inside(function)
    )


def _raises_later(function: ast.AST, node: ast.AST) -> bool:
    return any(
        isinstance(one, ast.Raise) and one.lineno > node.end_lineno for one in inside(function)
    )


def _calls_one_of(node: ast.AST, names: set[str]) -> bool:
    return any(
        isinstance(one, ast.Call) and call_name(one).rsplit(".", 1)[-1] in names
        for one in ast.walk(node)
    )


HIDDEN = "handler(s) end a cancellation without raising it again, so the caller never hears of it"
UNSURE = (
    "handler(s) catch a cancellation, and code further on can raise it again. Look whether it does."
)


def _cancellation_findings(workspace) -> tuple[list, list]:
    faults, unsure = swallowed(workspace)
    return (
        [(f"{len(faults)} {HIDDEN}", faults)] if faults else [],
        [question(f"{len(unsure)} {UNSURE}", unsure)] if unsure else [],
    )


def check_cancellation(workspace, config):
    """uv/handle-task-cancellation"""
    functions = _async_functions(workspace)
    faults, questions = _cancellation_findings(workspace)
    signals = {
        "async_functions": len(functions),
        "cancellation_swallowed": [
            f"{place['path']}:{place['line']}" for _, places in faults for place in places
        ],
    }
    if not functions:
        return not_applicable(signals, ["no async functions in production code"])
    said = [
        f"no handler in the {len(functions)} async function(s) ends a cancellation",
        "A check cannot tell whether a cancelled operation leaves something half done.",
    ]
    return judged(signals, faults, questions, said)


# --- How long to wait ---------------------------------------------------------------------

SCOPES = {
    "anyio.fail_after",
    "anyio.move_on_after",
    "async_timeout.timeout",
    "asyncio.timeout",
    "asyncio.timeout_at",
    "asyncio.wait_for",
}
# These have a limit of their own, which None takes away.
HAS_LIMIT = {"aiohttp.ClientTimeout", "httpx.AsyncClient", "httpx.Timeout"}


def check_async_timeouts(workspace, config):
    """graceful-async-timeouts-and-cancellation and uv/time-bound-async-operations"""
    functions = _async_functions(workspace)
    listed = set(config.get("bounded_operations", []))
    limits = 0
    unlimited: list[_Call] = []
    for module in workspace.production:
        names = Names(module)
        for call in module.calls():
            limits += names.of_call(call) in SCOPES or "timeout" in keyword_map(call)
            if _waits_forever(module, names, call, listed):
                unlimited.append(_Call(unparse(call.func), location(module.relative, call.lineno)))
    faults, questions = _cancellation_findings(workspace)
    if unlimited:
        shown = ", ".join(sorted({one.name for one in unlimited}))
        text = f"{len(unlimited)} operation(s) can wait for ever: {shown}"
        faults.insert(0, (text, [one.place for one in unlimited]))
    signals = {
        "async_functions": len(functions),
        "timeouts": limits,
        "operations_without_a_timeout": _shown(unlimited),
    }
    if not functions:
        return not_applicable(signals, ["no async functions in production code"])
    said = [
        f"{limits} timeout(s) in code with {len(functions)} async function(s), and no operation "
        "that this check knows to have none",
        "A check cannot tell which operations can stall. The setting bounded_operations lists the "
        "calls that need a timeout.",
    ]
    return judged(signals, faults, questions, said)


def _waits_forever(module, names: Names, call: ast.Call, listed: set[str]) -> bool:
    name = names.of_call(call)
    if name in HAS_LIMIT:
        return _is_none(call, "timeout" if name != "aiohttp.ClientTimeout" else "total")
    if name == "asyncio.wait_for":
        return _is_none(call, "timeout") or (len(call.args) > 1 and _is_nothing(call.args[1]))
    needs_one = name == "asyncio.open_connection" or matches_symbol(call_name(call), listed)
    return needs_one and not _is_limited(module, names, call)


def _is_none(call: ast.Call, keyword: str) -> bool:
    given = [one.value for one in call.keywords if one.arg == keyword]
    if call_name(call).endswith("Timeout") and not call.keywords:
        given = call.args[:1]
    return any(_is_nothing(value) for value in given)


def _is_nothing(node: ast.AST) -> bool:
    return isinstance(node, ast.Constant) and node.value is None


def _is_limited(module, names: Names, call: ast.Call) -> bool:
    if "timeout" in keyword_map(call) or guarded_by_call(module, call, SCOPES):
        return True
    if any(names.of_call(one) in SCOPES for one in chain_of(module, call)):
        return True
    # The call can be made first and waited for later: `opening = open_connection(..)`.
    parent = module.parents.get(call)
    if not isinstance(parent, ast.Assign) or not isinstance(parent.targets[0], ast.Name):
        return False
    name = parent.targets[0].id
    return any(
        names.of_call(one) in SCOPES and any(dotted(given) == name for given in one.args)
        for one in ast.walk(scope_of(module, call))
        if isinstance(one, ast.Call)
    )
