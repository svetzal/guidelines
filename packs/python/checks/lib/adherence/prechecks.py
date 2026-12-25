"""The check on code that asks whether a file is there, and then uses it."""

import ast
from collections.abc import Iterator
from typing import NamedTuple

from .names import Names, chain_of
from .predicates import judged, location, not_applicable, question, unparse

ASKS = {"exists", "is_file", "is_dir"}
ASKS_OF_PATH = {
    "os.path.exists",
    "os.path.isfile",
    "os.path.isdir",
    "os.path.lexists",
    "os.access",
}
NEEDS_IT = {
    "iterdir",
    "open",
    "read_bytes",
    "read_text",
    "rename",
    "replace",
    "rmdir",
    "stat",
    "unlink",
}
NEEDS_IT_AT_PATH = {
    "open",
    "os.listdir",
    "os.remove",
    "os.rename",
    "os.replace",
    "os.rmdir",
    "os.scandir",
    "os.stat",
    "os.unlink",
    "shutil.rmtree",
}
MAKES_IT = {"mkdir", "touch", "write_bytes", "write_text"}
MAKES_IT_AT_PATH = {"os.makedirs", "os.mkdir"}


class _Asked(NamedTuple):
    subject: str
    how: str
    is_negative: bool


def check_prechecks(workspace, config):
    """eafp-failure-handling and uv/prefer-eafp-over-prechecks"""
    faults = []
    explained = []
    asked = 0
    for module in workspace.production:
        names = Names(module)
        for statement, after in _ifs_in(module.tree):
            one = _asked_by(names, statement.test)
            if one is None:
                continue
            asked += 1
            if _is_filter(module, statement, one) or _handles_failure(module, statement):
                continue
            place = location(module.relative, statement.lineno)
            kind = _kind(names, statement, after, one)
            if kind == "fault":
                faults.append(place)
            elif kind == "question":
                explained.append(place)
    signals = {
        "questions_about_files": asked,
        "asked_and_then_used": [f"{place['path']}:{place['line']}" for place in faults],
    }
    if not asked:
        return not_applicable(signals, ["no `if` asks whether a file or folder is there"])
    text = (
        f"{len(faults)} time(s) the code asks whether a file is there and uses it in the next "
        "statement, where it can be gone by then"
    )
    questions = []
    if explained:
        why = (
            f"{len(explained)} time(s) the code stops with its own message when a file is not "
            "there, and uses it after that. Look whether the message is worth asking first."
        )
        questions.append(question(why, explained))
    said = [
        f"{asked} question(s) about files, and this check saw none that is asked just before the "
        "file is used and has no other value",
        "A check cannot tell which other questions the operation itself would answer.",
    ]
    return judged(signals, [(text, faults)] if faults else [], questions, said)


def _ifs_in(tree: ast.AST) -> Iterator[tuple[ast.If, ast.stmt | None]]:
    """Each `if`, with the statement that follows it in the same block."""
    for node in ast.walk(tree):
        for block in (getattr(node, name, None) for name in ("body", "orelse", "finalbody")):
            if not isinstance(block, list):
                continue
            for at, statement in enumerate(block):
                if isinstance(statement, ast.If):
                    yield statement, block[at + 1] if at + 1 < len(block) else None


def _asked_by(names: Names, test: ast.expr) -> _Asked | None:
    """What is asked, when that is all that the `if` asks."""
    is_negative = isinstance(test, ast.UnaryOp) and isinstance(test.op, ast.Not)
    call = test.operand if is_negative else test
    if not isinstance(call, ast.Call):
        return None
    if names.of_call(call) in ASKS_OF_PATH and call.args:
        how = names.of_call(call).rsplit(".", 1)[-1]
        return _Asked(unparse(call.args[0]), how, is_negative)
    if isinstance(call.func, ast.Attribute) and call.func.attr in ASKS and not call.args:
        return _Asked(unparse(call.func.value), call.func.attr, is_negative)
    return None


def _kind(names: Names, statement: ast.If, after: ast.stmt | None, one: _Asked) -> str:
    first = statement.body[0]
    if not one.is_negative:
        return "fault" if _uses(names, first, one.subject, NEEDS_IT, NEEDS_IT_AT_PATH) else ""
    if _uses(names, first, one.subject, MAKES_IT, MAKES_IT_AT_PATH):
        return "fault"
    if statement.orelse:
        after = statement.orelse[0]
    elif not isinstance(statement.body[-1], (ast.Return, ast.Continue, ast.Raise)):
        return ""
    if after is None or not _uses(names, after, one.subject, NEEDS_IT, NEEDS_IT_AT_PATH):
        return ""
    says_why = isinstance(statement.body[-1], ast.Raise) or len(statement.body) > 1
    return "question" if says_why else "fault"


def _uses(
    names: Names, statement: ast.stmt, subject: str, methods: set[str], functions: set[str]
) -> bool:
    """Whether the statement itself does something with the file, and not a block in it."""
    parts: list[ast.AST] = [statement]
    if isinstance(statement, (ast.With, ast.AsyncWith)):
        parts = [item.context_expr for item in statement.items]
    elif isinstance(statement, (ast.For, ast.AsyncFor)):
        parts = [statement.iter]
    elif isinstance(statement, (ast.If, ast.While)):
        parts = [statement.test]
    elif isinstance(statement, (ast.Try, ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
        parts = []
    return any(
        _is_use(names, node, subject, methods, functions)
        for part in parts
        for node in ast.walk(part)
        if isinstance(node, ast.Call)
    )


def _is_use(
    names: Names, call: ast.Call, subject: str, methods: set[str], functions: set[str]
) -> bool:
    if isinstance(call.func, ast.Attribute) and unparse(call.func.value) == subject:
        return call.func.attr in methods
    is_given = bool(call.args) and unparse(call.args[0]) == subject
    return is_given and names.of_call(call) in functions


def _is_filter(module, statement: ast.If, one: _Asked) -> bool:
    """`is_file()` picks the files among the names of a folder, which has a value of its own."""
    if one.how not in {"is_file", "is_dir", "isfile", "isdir"}:
        return False
    return any(isinstance(node, (ast.For, ast.AsyncFor)) for node in chain_of(module, statement))


def _handles_failure(module, statement: ast.If) -> bool:
    """Whether a `try` around it expects that the file is gone."""
    for node in chain_of(module, statement):
        if isinstance(node, ast.Try) and any(
            handler.type is None
            or any(name in unparse(handler.type) for name in ("OSError", "FileNotFound", "IOError"))
            for handler in node.handlers
        ):
            return True
    return False
