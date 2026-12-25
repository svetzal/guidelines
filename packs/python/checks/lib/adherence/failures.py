"""The checks on exceptions: which ones the code raises, catches and hides."""

import ast
import re
from collections.abc import Iterator

from .names import Names, inside
from .predicates import class_shape, judged, location, not_applicable, question, unparse

BARE = "`except` clause(s) name no exception, though they raise it again"
BROAD = {"Exception", "BaseException"}


def _caught(handler: ast.ExceptHandler) -> set[str]:
    if handler.type is None:
        return set()
    parts = handler.type.elts if isinstance(handler.type, ast.Tuple) else [handler.type]
    return {unparse(part).removeprefix("builtins.") for part in parts}


def _raises(handler: ast.ExceptHandler) -> bool:
    return any(isinstance(node, ast.Raise) for node in inside(handler))


def _does_nothing(handler: ast.ExceptHandler) -> bool:
    return all(
        isinstance(statement, (ast.Pass, ast.Continue))
        or (isinstance(statement, ast.Expr) and isinstance(statement.value, ast.Constant))
        for statement in handler.body
    )


def _handlers(workspace) -> Iterator[tuple[object, ast.ExceptHandler]]:
    for module in workspace.production:
        for node in ast.walk(module.tree):
            if isinstance(node, ast.ExceptHandler):
                yield module, node


def _labels(places: list[dict]) -> list[str]:
    return [f"{place['path']}:{place['line']}" for place in places]


# --- Catching -----------------------------------------------------------------------------


def _is_bare_and_raises(handler: ast.ExceptHandler) -> bool:
    """A clause that names nothing. E722 passes over it when a plain `raise` is in it."""
    return handler.type is None and any(
        isinstance(statement, ast.Raise) and statement.exc is None for statement in handler.body
    )


def _is_seen_by_ruff(handler: ast.ExceptHandler) -> bool:
    """E722 refuses most bare clauses. S110 and S112 refuse a wide one that is only `pass` or
    `continue`."""
    if handler.type is None:
        return not _is_bare_and_raises(handler)
    is_only_that = len(handler.body) == 1 and isinstance(handler.body[0], (ast.Pass, ast.Continue))
    return is_only_that and bool(_caught(handler) & BROAD)


def check_caught(workspace, config):
    """uv/catch-only-intended-exceptions, but for what E722, S110 and S112 of Ruff refuse"""
    kinds: dict[str, list[dict]] = {"bare": [], "base": [], "silent": [], "broad": []}
    total = 0
    for module, handler in _handlers(workspace):
        total += 1
        kind = _kind_of(handler)
        if kind:
            kinds[kind].append(location(module.relative, handler.lineno))
    signals = {"except_clauses": total} | {
        f"{kind}_except_clauses": _labels(places) for kind, places in kinds.items()
    }
    if not total:
        return not_applicable(signals, ["production code catches nothing"])
    texts = {
        "bare": BARE,
        "base": "clause(s) catch BaseException and do not raise it again, so they stop an exit "
        "or an interrupt",
        "silent": "clause(s) catch every Exception and do nothing with it",
    }
    faults = [
        (f"{len(kinds[kind])} {text}", kinds[kind]) for kind, text in texts.items() if kinds[kind]
    ]
    questions = []
    if kinds["broad"]:
        text = (
            f"{len(kinds['broad'])} clause(s) catch every Exception and go on. Look whether each "
            "can handle all of them, as the outer edge of a process can."
        )
        questions.append(question(text, kinds["broad"]))
    said = [
        f"none of the {total} except clause(s) is silent about every Exception or in the way of an "
        "exit, but for those that Ruff refuses",
        "A check cannot tell whether the code can recover from each exception that it names.",
    ]
    return judged(signals, faults, questions, said)


def _kind_of(handler: ast.ExceptHandler) -> str:
    if _is_seen_by_ruff(handler):
        return ""
    if handler.type is None:
        return "bare"
    names = _caught(handler) & BROAD
    if not names or _raises(handler):
        return ""
    if "BaseException" in names:
        return "base"
    return "silent" if _does_nothing(handler) else "broad"


# --- Suppressing --------------------------------------------------------------------------


def check_suppressed(workspace, config):
    """uv/suppress-only-expected-exceptions, but for what S110, S112 and SIM105 of Ruff refuse"""
    empty = []
    wide = []
    named = 0
    passes = 0
    for module in workspace.production:
        names = Names(module)
        for node in ast.walk(module.tree):
            if isinstance(node, ast.Try) and _only_hides(node):
                passes += 1
                if not _is_for_ruff(node):
                    empty.append(location(module.relative, node.handlers[0].lineno))
            if isinstance(node, ast.Call) and names.of_call(node) == "contextlib.suppress":
                named += 1
                if BROAD & {unparse(argument) for argument in node.args}:
                    wide.append(location(module.relative, node.lineno))
    signals = {
        "suppressions": named,
        "clauses_that_only_pass": passes,
        "wide_suppressions": _labels(wide),
        "empty_except_clauses": _labels(empty),
    }
    if not (named or passes):
        return not_applicable(signals, ["production code hides no exception"])
    faults = []
    if wide:
        faults.append((f"{len(wide)} `suppress` call(s) hide every Exception", wide))
    if empty:
        text = f"{len(empty)} `except` clause(s) only pass, where contextlib.suppress says so"
        faults.append((text, empty))
    said = [
        f"each of the {named} call(s) of contextlib.suppress names its exceptions, and this check "
        "found no other `except` that only passes than those that Ruff refuses",
        "A check cannot tell whether each of them is expected there.",
    ]
    return judged(signals, faults, [], said)


def _only_hides(node: ast.Try) -> bool:
    """One handler that does nothing, and no `else` or `finally`."""
    return (
        len(node.handlers) == 1
        and not node.orelse
        and not node.finalbody
        and all(isinstance(one, ast.Pass) for one in node.handlers[0].body)
    )


def _is_for_ruff(node: ast.Try) -> bool:
    """SIM105 looks only at a `try` with one statement."""
    return len(node.body) == 1 or _is_seen_by_ruff(node.handlers[0])


# --- Errors of the domain -----------------------------------------------------------------


def check_domain_errors(workspace, config):
    """specific-domain-errors and uv/model-domain-errors-explicitly

    Ruff refuses a clause that names no exception and does not raise it again (E722).
    """
    bare = [
        location(module.relative, handler.lineno)
        for module, handler in _handlers(workspace)
        if _is_bare_and_raises(handler)
    ]
    generic = []
    raised = 0
    documented = []
    for module in workspace.production:
        for node in ast.walk(module.tree):
            if isinstance(node, ast.Raise) and node.exc is not None:
                raised += 1
                if re.match(r"(?:Base)?Exception(?:\(|$)", unparse(node.exc)):
                    generic.append(location(module.relative, node.lineno))
        for node in module.functions():
            if re.search(r"\bRaises?\b", ast.get_docstring(node) or ""):
                documented.append(f"{module.relative}::{node.name}")
    caught = sum(1 for _ in _handlers(workspace))
    own = _own_exceptions(workspace)
    signals = {
        "domain_exceptions": own,
        "bare_except_clauses": _labels(bare),
        "generic_raises": _labels(generic),
        "raise_statements": raised,
        "except_clauses": caught,
        "functions_documenting_raises": documented,
    }
    if not (own or raised or caught):
        return not_applicable(signals, ["production code raises nothing and catches nothing"])
    faults = []
    if bare:
        faults.append((f"{len(bare)} {BARE}", bare))
    if generic:
        faults.append((f"{len(generic)} generic Exception raise(s)", generic))
    said = [
        f"{raised} raise statement(s), none of them generic, {caught} except clause(s), and "
        f"{len(own)} exception class(es) of the project's own",
        "A check cannot tell whether a caller needs to tell one of these failures from another, "
        "or whether the documentation names each of them.",
    ]
    return judged(signals, faults, [], said)


def _own_exceptions(workspace) -> list[str]:
    """The classes that are exceptions, also through another class of the project."""
    classes = [
        (f"{module.relative}::{node.name}", node.name, class_shape(node)["bases"])
        for module in workspace.production
        for node in module.classes()
    ]
    found = {
        label: name
        for label, name, bases in classes
        if any(re.search(r"(?:Error|Exception)$", base) for base in bases)
    }
    while True:
        known = set(found.values())
        more = {label: name for label, name, bases in classes if bases & known} | found
        if len(more) == len(found):
            return sorted(found)
        found = more
