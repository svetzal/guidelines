"""The check on files, connections and clients that are opened and have to be closed."""

import ast
import re

from .names import Names, chain_of, dotted, scope_of
from .predicates import (
    decorator_names,
    is_function,
    judged,
    location,
    matches_symbol,
    not_applicable,
    question,
    unparse,
)

OPENERS = {
    "aiohttp.ClientSession",
    "httpx.AsyncClient",
    "httpx.Client",
    "socket.create_connection",
    "socket.socket",
    "zipfile.ZipFile",
}
# SIM115 of Ruff looks at these and at `Path(name).open()`, but not in a `return` statement or in
# `__enter__`.
SEEN_BY_RUFF = {
    "codecs.open",
    "gzip.open",
    "io.open",
    "open",
    "tempfile.NamedTemporaryFile",
    "tempfile.TemporaryFile",
}
MODE = re.compile(r"[rwxabtU+]{1,4}")

# A context manager that closes what it is given, and a stack that does so at its end.
CLOSERS = {"aclosing", "closing", "enter_async_context", "enter_context", "push"}
# These read what they are given to its end, and leave it open.
READERS = {
    "csv.DictReader",
    "csv.reader",
    "json.dump",
    "json.load",
    "list",
    "pickle.dump",
    "pickle.load",
    "tomllib.load",
    "yaml.dump",
    "yaml.safe_dump",
    "yaml.safe_load",
}
CLOSES = {"aclose", "close", "shutdown"}


def check_resource_cleanup(workspace, config):
    """deterministic-resource-cleanup and uv/manage-resource-lifetimes-with-contexts"""
    more = set(config.get("resource_symbols", []))
    closes = 0
    found: dict[str, list[tuple[str, dict]]] = {"closed": [], "leaked": [], "handed on": []}
    for module in workspace.production:
        names = Names(module)
        for call in module.calls():
            closes += isinstance(call.func, ast.Attribute) and call.func.attr in {"aclose", "close"}
            if _opens(module, names, call, more):
                place = location(module.relative, call.lineno)
                found[_fate(module, names, call)].append((unparse(call.func), place))
    leaked, handed = found["leaked"], found["handed on"]
    signals = {
        "closed_on_every_path": _shown(found["closed"]),
        "left_open_on_some_path": _shown(leaked),
        "handed_to_other_code": _shown(handed),
    }
    if not (closes or any(found.values())):
        said = "production code opens nothing that this check knows to need closing"
        return not_applicable(signals, [said])
    faults = []
    if leaked:
        text = (
            f"{len(leaked)} resource(s) are opened with no `with` or `finally` that closes them: "
            f"{', '.join(sorted({name for name, _ in leaked}))}"
        )
        faults.append((text, [place for _, place in leaked]))
    questions = []
    if handed:
        text = (
            f"{len(handed)} resource(s) are kept in an object, returned or handed to other code. "
            "Look whether something closes them on every path."
        )
        questions.append(question(text, [place for _, place in handed]))
    said = [
        f"{len(found['closed'])} resource(s) are closed by `with`, `finally` or a context manager",
        "A check knows the common ways to open something. The setting resource_symbols names more.",
    ]
    return judged(signals, faults, questions, said)


def _shown(found: list[tuple[str, dict]]) -> list[dict]:
    return [{"where": f"{place['path']}:{place['line']}", "call": name} for name, place in found]


def _opens(module, names: Names, call: ast.Call, more: set[str]) -> bool:
    is_method = isinstance(call.func, ast.Attribute) and call.func.attr == "open"
    if names.of_call(call) in SEEN_BY_RUFF or (is_method and _is_new_path(call.func.value)):
        return _is_passed_over_by_ruff(module, call)
    if names.of_call(call) in OPENERS or matches_symbol(dotted(call.func), more):
        return True
    if not is_method or names.is_imported(call.func):
        return False
    return _is_open_of_path(call)


def _is_passed_over_by_ruff(module, call: ast.Call) -> bool:
    for around in chain_of(module, call):
        if isinstance(around, ast.Return):
            return True
        if is_function(around):
            return around.name in {"__enter__", "__aenter__"}
    return False


def _is_new_path(node: ast.AST) -> bool:
    """SIM115 looks at `Path(name).open()` too."""
    return isinstance(node, ast.Call) and _last(node) == "Path"


def _is_open_of_path(call: ast.Call) -> bool:
    """`path.open()` has a mode first, or nothing. `gateway.open(name)` is another function."""
    if call.args:
        mode = call.args[0]
        is_mode = isinstance(mode, ast.Constant) and isinstance(mode.value, str)
        return is_mode and MODE.fullmatch(mode.value) is not None
    keywords = {keyword.arg for keyword in call.keywords}
    if keywords:
        return keywords <= {"mode", "encoding", "newline", "errors", "buffering"}
    return re.search(r"(?:path|file)$", unparse(call.func.value), re.IGNORECASE) is not None


def _fate(module, names: Names, call: ast.Call) -> str:
    if _is_managed(module, call):
        return "closed"
    value: ast.AST = call
    parent = module.parents.get(value)
    while isinstance(parent, (ast.Await, ast.IfExp, ast.BoolOp, ast.NamedExpr)):
        value, parent = parent, module.parents.get(parent)
    if isinstance(parent, (ast.Assign, ast.AnnAssign)):
        targets = parent.targets if isinstance(parent, ast.Assign) else [parent.target]
        if isinstance(targets[0], ast.Name):
            return _fate_of_name(module, names, call, targets[0].id)
        return "handed on"
    if isinstance(parent, ast.Attribute):
        return "closed" if parent.attr in CLOSES else "leaked"
    if isinstance(parent, ast.Call):
        return "leaked" if names.of_call(parent) in READERS else "handed on"
    if isinstance(parent, (ast.Expr, ast.For, ast.AsyncFor, ast.comprehension)):
        return "leaked"
    return "handed on"


def _is_managed(module, node: ast.AST) -> bool:
    """In the head of a `with`, given to something that closes it, or in a context manager."""
    value = node
    for around in chain_of(module, node):
        if isinstance(around, ast.withitem):
            # In `with wrap(open(p)) as f` it is for the wrapper to close it.
            return value is around.context_expr and not _is_argument(node, value)
        if isinstance(around, ast.Call) and _last(around) in CLOSERS:
            return True
        if is_function(around):
            return any(name.endswith("contextmanager") for name in decorator_names(around))
        value = around
    return False


def _is_argument(node: ast.AST, whole: ast.AST) -> bool:
    return isinstance(whole, ast.Call) and whole is not node


def _last(call: ast.Call) -> str:
    return dotted(call.func).rsplit(".", 1)[-1] or getattr(call.func, "attr", "")


def _fate_of_name(module, names: Names, call: ast.Call, name: str) -> str:
    scope = scope_of(module, call)
    if isinstance(scope, ast.Module):
        return "handed on"
    uses = [
        node
        for node in ast.walk(scope)
        if isinstance(node, ast.Name) and node.id == name and isinstance(node.ctx, ast.Load)
    ]
    closes = [node for node in uses if _closes(module, node)]
    if any(_is_in_finally(module, node) or _is_entered(module, node) for node in closes):
        return "closed"
    if any(_is_handed_on(module, names, node) for node in uses):
        return "handed on"
    if any(
        isinstance(node, (ast.Global, ast.Nonlocal)) and name in node.names
        for node in ast.walk(scope)
    ):
        return "handed on"
    return "leaked"


def _is_entered(module, node: ast.Name) -> bool:
    parent = module.parents.get(node)
    is_closer = isinstance(parent, ast.Call) and _last(parent) in CLOSERS
    return isinstance(parent, ast.withitem) or is_closer


def _closes(module, node: ast.Name) -> bool:
    parent = module.parents.get(node)
    return _is_entered(module, node) or (
        isinstance(parent, ast.Attribute) and parent.attr in CLOSES
    )


def _is_in_finally(module, node: ast.AST) -> bool:
    inner = node
    for around in chain_of(module, node):
        if isinstance(around, ast.Try) and inner in around.finalbody:
            return True
        inner = around
    return False


def _is_handed_on(module, names: Names, node: ast.Name) -> bool:
    parent = module.parents.get(node)
    if isinstance(parent, ast.keyword):
        return True
    if isinstance(parent, ast.Call):
        return names.of_call(parent) not in READERS
    kept = (ast.Return, ast.Yield, ast.Tuple, ast.List, ast.Dict, ast.Assign, ast.Starred)
    return isinstance(parent, kept)
