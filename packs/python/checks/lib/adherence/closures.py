"""The check on functions that are made in a loop and called after it."""

import ast

from .names import chain_of, dotted
from .predicates import is_function, judged, location, not_applicable, question

LOOPS = (ast.For, ast.AsyncFor, ast.While)
MADE_AT_ONCE = (ast.ListComp, ast.SetComp, ast.DictComp)

# These keep what they are given.
KEEPS = {"add", "append", "appendleft", "connect", "insert", "put", "put_nowait", "setdefault"}
KEEPS_AS = {"callback", "command", "handler", "on_click", "on_change", "target"}
# These call it at some later time, which can be in the same round of the loop.
CALLS_LATER = {"add_done_callback", "after", "call_later", "call_soon", "register", "submit"}


def check_closure_bindings(workspace, config):
    """captured-closure-loop-values and uv/capture-closure-bindings"""
    kept = []
    later = []
    made = 0
    bound = 0
    for module in workspace.modules:
        bound += _count_bound(module)
        for loop, function, names in _made_in_loops(module):
            made += 1
            fate = _fate(module, loop, function)
            record = (", ".join(sorted(names)), location(module.relative, function.lineno))
            if fate == "kept":
                kept.append(record)
            elif fate == "later":
                later.append(record)
    signals = {
        "functions_that_take_the_value_of_their_round": bound,
        "functions_that_read_it_later": made,
        "kept_after_a_round": len(kept),
    }
    if not (made or bound):
        return not_applicable(
            signals, ["no function that is made in a loop uses a value that the loop changes"]
        )
    faults = []
    if kept:
        names = ", ".join(sorted({names for names, _ in kept}))
        text = (
            f"{len(kept)} function(s) are made in a loop and kept, and see only the last value of "
            f"{names}"
        )
        faults.append((text, [place for _, place in kept]))
    questions = []
    if later:
        text = (
            f"{len(later)} function(s) made in a loop are called later. Look whether that is "
            "before the loop goes on."
        )
        questions.append(question(text, [place for _, place in later]))
    said = [
        f"{bound} function(s) made in a loop take its value when they are made. {made} read it "
        "later, and this check saw none of those kept",
        "A check cannot follow a function that is handed on to other code.",
    ]
    return judged(signals, faults, questions, said)


def _made_in_loops(module):
    """Each loop, with a function in it and the changing names that the function reads."""
    for loop in ast.walk(module.tree):
        if not isinstance(loop, LOOPS + MADE_AT_ONCE):
            continue
        for function in _functions_in(loop):
            names = _changing_names(loop) & _free_names(function)
            if names and _loop_around(module, function) is loop:
                yield loop, function, names


def _count_bound(module) -> int:
    """The functions with a default value that the loop around them changes."""
    return sum(
        _loop_around(module, function) is loop
        and any(
            _names_in(value, ast.Load) & _changing_names(loop)
            for value in [*function.args.defaults, *filter(None, function.args.kw_defaults)]
        )
        for loop in ast.walk(module.tree)
        if isinstance(loop, LOOPS + MADE_AT_ONCE)
        for function in _functions_in(loop)
    )


def _functions_in(loop: ast.AST) -> list[ast.AST]:
    return [node for node in ast.walk(loop) if isinstance(node, ast.Lambda) or is_function(node)]


def _loop_around(module, function: ast.AST) -> ast.AST | None:
    """The innermost loop in the same function."""
    for node in chain_of(module, function):
        if isinstance(node, LOOPS + MADE_AT_ONCE):
            return node
        if is_function(node) or isinstance(node, (ast.Lambda, ast.GeneratorExp)):
            return None
    return None


def _names_in(node: ast.AST, context: type) -> set[str]:
    return {
        one.id
        for one in ast.walk(node)
        if isinstance(one, ast.Name) and isinstance(one.ctx, context)
    }


def _changing_names(loop: ast.AST) -> set[str]:
    if isinstance(loop, MADE_AT_ONCE):
        return set().union(*(_names_in(part.target, ast.Store) for part in loop.generators))
    names = (
        _names_in(loop.target, ast.Store) if isinstance(loop, (ast.For, ast.AsyncFor)) else set()
    )
    for statement in loop.body:
        if not is_function(statement):
            names |= _names_in(statement, ast.Store)
    return names


def _free_names(function: ast.AST) -> set[str]:
    """The names that a function reads and does not make, without its default values."""
    arguments = function.args
    given = arguments.posonlyargs + arguments.args + arguments.kwonlyargs
    own = {one.arg for one in given + [arguments.vararg, arguments.kwarg] if one is not None}
    body = function.body if isinstance(function.body, list) else [function.body]
    read = set().union(*(_names_in(statement, ast.Load) for statement in body))
    made = set().union(*(_names_in(statement, ast.Store) for statement in body))
    return read - own - made


def _fate(module, loop: ast.AST, function: ast.AST) -> str:
    if isinstance(function, ast.Lambda):
        return _fate_of_value(module, loop, function)
    if any(isinstance(one, ast.Call) for one in function.decorator_list):
        return "later"
    fates = {
        _fate_of_value(module, loop, node)
        for node in ast.walk(loop)
        if isinstance(node, ast.Name)
        and node.id == function.name
        and isinstance(node.ctx, ast.Load)
    }
    return next((fate for fate in ("kept", "later") if fate in fates), "used")


def _fate_of_value(module, loop: ast.AST, value: ast.AST) -> str:
    """What becomes of a function: `kept`, called `later`, or `used` at once."""
    parent = module.parents.get(value)
    if isinstance(loop, MADE_AT_ONCE):
        ends = {loop.value} if isinstance(loop, ast.DictComp) else {loop.elt}
    else:
        ends = set()
    while isinstance(parent, (ast.Tuple, ast.List, ast.Set, ast.Dict)):
        if value in ends:
            return "kept"
        value, parent = parent, module.parents.get(parent)
    if value in ends:
        return "kept"
    if isinstance(parent, ast.keyword):
        return "kept" if parent.arg in KEEPS_AS else "used"
    if isinstance(parent, ast.Assign):
        is_kept = any(isinstance(one, (ast.Subscript, ast.Attribute)) for one in parent.targets)
        return "kept" if is_kept and not _is_of_this_round(loop, parent.targets[0]) else "used"
    if isinstance(parent, ast.Call) and isinstance(parent.func, ast.Attribute):
        if parent.func.attr in KEEPS and not _is_of_this_round(loop, parent.func):
            return "kept"
        return "later" if parent.func.attr in CALLS_LATER else "used"
    return "used"


def _is_of_this_round(loop: ast.AST, target: ast.AST) -> bool:
    """Whether what keeps the function is itself made new in each round."""
    while isinstance(target, (ast.Attribute, ast.Subscript)):
        target = target.value
    return dotted(target) in _changing_names(loop)
