"""Which tasks a function waits for one at a time.

When `await first` fails, a second task that has started goes on with nobody that waits for it.
`gather` and `wait` wait for all of them. What is given to any other function is not looked at here.
"""

import ast
from collections.abc import Iterator
from typing import NamedTuple

from .names import Names, chain_of, inside, scope_of, values_of
from .predicates import unparse

# These wait for one task, as `await task` does.
WAITS_FOR_ONE = {"asyncio.shield", "asyncio.wait_for"}


WAITS_FOR_ALL = {"asyncio.gather", "asyncio.wait"}


class _Held(NamedTuple):
    """The tasks behind one name: a task, or a list or dict with several."""

    name: str
    starts: list[ast.Call]
    has_several: bool


class _Wait(NamedTuple):
    held: _Held
    node: ast.Await
    #: The loop that waits for one after the other, when a list or dict holds them.
    loop: ast.AST | None


def waited_for_one_at_a_time(module, names: Names, starts: list[ast.Call]) -> list[ast.Call]:
    """Those of the calls that start a task which a failure of another can leave behind."""
    by_function: dict[ast.AST, list[ast.Call]] = {}
    for start in starts:
        by_function.setdefault(scope_of(module, start), []).append(start)
    left = {
        id(start)
        for function, calls in by_function.items()
        for held in _left_in(module, names, function, calls)
        for start in held.starts
    }
    return [start for start in starts if id(start) in left]


def is_waited_for_with_the_others(module, names: Names, start: ast.Call) -> bool:
    """Whether all that happens to a task is that `gather` or `wait` gets it."""
    held = _holder_of(module, start)
    if held is None:
        return _is_given_to_all(module, names, start)
    function = scope_of(module, start)
    uses = [
        node
        for node in ast.walk(function)
        if isinstance(node, ast.Name) and node.id == held.name and isinstance(node.ctx, ast.Load)
    ]
    rest = [node for node in uses if not _is_harmless(module, node)]
    return bool(rest) and all(_is_given_to_all(module, names, node) for node in rest)


def _is_given_to_all(module, names: Names, node: ast.AST) -> bool:
    """`gather(task)`, `gather(*tasks)` and `wait([task])`, awaited in place.

    A `wait` that can end before all tasks do is not one of these.
    """
    parent = module.parents.get(node)
    while isinstance(
        parent, (ast.Starred, ast.List, ast.Set, ast.Tuple, ast.ListComp, ast.SetComp)
    ):
        parent = module.parents.get(parent)
    if not isinstance(parent, ast.Call) or names.of_call(parent) not in WAITS_FOR_ALL:
        return False
    ends_early = {"return_when", "timeout"} & {one.arg for one in parent.keywords}
    return not ends_early and isinstance(module.parents.get(parent), ast.Await)


def _left_in(module, names: Names, function: ast.AST, starts: list[ast.Call]) -> list[_Held]:
    waits = [
        wait
        for held in _held_in(module, function, starts)
        for wait in _waits_for(module, names, function, held)
    ]
    several = [one.held for one in waits if one.loop and not _is_handled(module, names, one)]
    pairs = [
        held
        for first in waits
        for second in waits
        if _can_leave(module, names, first, second)
        for held in (first.held, second.held)
    ]
    return several + pairs


def _can_leave(module, names: Names, first: _Wait, second: _Wait) -> bool:
    """Both have started when the first wait begins, and the second wait comes after it."""
    if first.loop or second.loop or first.held.name == second.held.name:
        return False
    started = max(_at(call) for call in first.held.starts + second.held.starts)
    return (
        started < _at(first.node) < _at(second.node)
        and not _are_alternatives(module, first.node, second.node)
        and not _is_handled(module, names, first, second.node)
    )


def _at(node: ast.AST) -> tuple[int, int]:
    return node.lineno, node.col_offset


# --- What holds the tasks -----------------------------------------------------------------


def _held_in(module, function: ast.AST, starts: list[ast.Call]) -> list[_Held]:
    found: dict[str, _Held] = {}
    for start in starts:
        held = _holder_of(module, start)
        if held is None:
            continue
        before = found.get(held.name)
        found[held.name] = (
            _Held(held.name, before.starts + [start], True) if before is not None else held
        )
    return [held for held in found.values() if len(values_of(function, held.name)) == 1]


def _holder_of(module, start: ast.Call) -> _Held | None:
    held = _first_holder_of(module, start)
    return held and (_list_with(module, start, held.name) or held)


def _list_with(module, start: ast.Call, name: str) -> _Held | None:
    """The list of `tasks.append(task)`."""
    for node in inside(scope_of(module, start)):
        if not isinstance(node, ast.Call) or not _is_append(node):
            continue
        if node.args and isinstance(node.args[0], ast.Name) and node.args[0].id == name:
            return _Held(node.func.value.id, [start], _is_in_loop(module, node))
    return None


def _first_holder_of(module, start: ast.Call) -> _Held | None:
    """The name that the task, or the list or dict with it, is given."""
    value: ast.AST = start
    parent = module.parents.get(value)
    has_several = False
    if isinstance(parent, (ast.ListComp, ast.DictComp, ast.List, ast.Tuple, ast.Dict)):
        inner = parent.elts if isinstance(parent, (ast.List, ast.Tuple)) else []
        has_several = isinstance(parent, (ast.ListComp, ast.DictComp, ast.Dict)) or len(inner) > 1
        value, parent = parent, module.parents.get(parent)
    if isinstance(parent, ast.Assign) and isinstance(parent.targets[0], ast.Name):
        return _Held(parent.targets[0].id, [start], has_several)
    if isinstance(parent, ast.Call) and _is_append(parent):
        return _Held(parent.func.value.id, [start], _is_in_loop(module, parent))
    return None


def _is_append(call: ast.Call) -> bool:
    function = call.func
    return (
        isinstance(function, ast.Attribute)
        and function.attr == "append"
        and isinstance(function.value, ast.Name)
    )


def _is_in_loop(module, node: ast.AST) -> bool:
    function = scope_of(module, node)
    for one in chain_of(module, node):
        if one is function:
            return False
        if isinstance(one, (ast.For, ast.AsyncFor, ast.While)):
            return True
    return False


# --- What waits for them ------------------------------------------------------------------


def _waits_for(module, names: Names, function: ast.AST, held: _Held) -> list[_Wait]:
    """Each wait for one task, or none when other code has the tasks or something cancels them."""
    waits = []
    for node in inside(function):
        if not isinstance(node, ast.Name) or node.id != held.name:
            continue
        if not isinstance(node.ctx, ast.Load) or _is_harmless(module, node):
            continue
        wait = _loop_wait(module, names, held, node) or _direct_wait(module, names, held, node)
        if wait is None:
            return []
        waits.append(wait)
    is_read_deeper = any(
        isinstance(node, ast.Name) and node.id == held.name for node in _deeper(function)
    )
    return [] if is_read_deeper else waits


def _deeper(function: ast.AST) -> Iterator[ast.AST]:
    """What is in the functions inside this one."""
    shallow = {id(node) for node in inside(function)}
    return (node for node in ast.walk(function) if id(node) not in shallow and node is not function)


def _is_harmless(module, node: ast.Name) -> bool:
    """`task.done()`, `tasks.append(task)` and `if tasks` neither wait nor hand on."""
    parent = module.parents.get(node)
    if isinstance(parent, ast.Attribute):
        return parent.attr in {"append", "done", "result", "exception", "set_name", "get_name"}
    return isinstance(parent, (ast.If, ast.While, ast.UnaryOp, ast.BoolOp))


def _direct_wait(module, names: Names, held: _Held, node: ast.Name) -> _Wait | None:
    """`await task`, or `await asyncio.wait_for(task, 5)`."""
    waits = None if held.has_several else _await_of(module, names, node)
    return _Wait(held, waits, None) if waits is not None else None


def _await_of(module, names: Names, node: ast.Name) -> ast.Await | None:
    parent = module.parents.get(node)
    if isinstance(parent, ast.Call) and names.of_call(parent) in WAITS_FOR_ONE:
        parent = module.parents.get(parent)
    return parent if isinstance(parent, ast.Await) else None


def _loop_wait(module, names: Names, held: _Held, node: ast.Name) -> _Wait | None:
    """`for task in tasks: await task`, also over `tasks.values()` and in a comprehension."""
    if not held.has_several:
        return None
    source: ast.AST = node
    parent = module.parents.get(source)
    if isinstance(parent, ast.Attribute) and parent.attr in {"values", "items"}:
        source = module.parents.get(parent)
        parent = module.parents.get(source)
    if not isinstance(parent, (ast.For, ast.comprehension)) or parent.iter is not source:
        return None
    loop = parent if isinstance(parent, ast.For) else module.parents.get(parent)
    targets = {one.id for one in ast.walk(parent.target) if isinstance(one, ast.Name)}
    for one in inside(loop):
        if isinstance(one, ast.Name) and one.id in targets and isinstance(one.ctx, ast.Load):
            waits = _await_of(module, names, one)
            if waits is not None:
                return _Wait(held, waits, loop)
    return None


# --- When a failure does not get out ------------------------------------------------------


def _is_handled(module, names: Names, wait: _Wait, other: ast.AST | None = None) -> bool:
    """Whether something between the waits catches the failure, so that the next one comes."""
    inner: ast.AST = wait.node
    for around in chain_of(module, wait.node):
        if around is wait.loop or (other is not None and _holds(around, other)):
            return False
        if isinstance(around, ast.Try) and inner in around.body and _catches(around):
            return True
        if isinstance(around, ast.With) and any(
            names.of_call(item.context_expr) == "contextlib.suppress" for item in around.items
        ):
            return True
        inner = around
    return False


def _holds(node: ast.AST, other: ast.AST) -> bool:
    return any(one is other for one in ast.walk(node))


def _catches(node: ast.Try) -> bool:
    """A clause for one kind of failure counts too, because it can be all that there are."""
    return any(
        not any(isinstance(one, ast.Raise) for one in inside(clause)) for clause in node.handlers
    )


def _are_alternatives(module, first: ast.AST, second: ast.AST) -> bool:
    """In different branches of one `if` or `match`, so that only one of them comes."""
    branches = {id(around): around for around in chain_of(module, first)}
    for around in chain_of(module, second):
        if id(around) in branches:
            is_choice = isinstance(around, (ast.If, ast.Match, ast.IfExp))
            return is_choice and unparse(first) != unparse(second)
    return False
