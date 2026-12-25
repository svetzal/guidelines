"""The checks on data from outside, on the protections against it, and on stored data."""

import ast
import re
from typing import NamedTuple

from .names import Names, scope_of, values_of
from .predicates import (
    decorator_names,
    is_function,
    judged,
    location,
    not_applicable,
    question,
    unparse,
)


class _Kind(NamedTuple):
    text: str
    is_fault: bool


def _by_kind(kinds: dict[str, _Kind], found: list[tuple[str, dict]]) -> tuple[list, list]:
    """The faults and the questions, each with all its places."""
    faults, questions = [], []
    for name, kind in kinds.items():
        places = [place for one, place in found if one == name]
        if places and kind.is_fault:
            faults.append((f"{len(places)} {kind.text}", places))
        elif places:
            questions.append(question(f"{len(places)} {kind.text}", places))
    return faults, questions


def _signals(kinds: dict[str, _Kind], found: list[tuple[str, dict]]) -> dict:
    return {
        name: [f"{place['path']}:{place['line']}" for one, place in found if one == name]
        for name in kinds
    }


# --- Protections --------------------------------------------------------------------------

SECURITY = {
    "runs_text_as_code": _Kind("call(s) of exec run text that is not in the code", True),
    "unsafe_yaml": _Kind("call(s) decode YAML with a loader that can run code", True),
    "no_certificate_check": _Kind("place(s) switch off the check of certificates", True),
    "open_to_every_origin": _Kind(
        "place(s) let every origin send requests with the cookies of the user", True
    ),
    "built_shell_command": _Kind(
        "shell command(s) are put together from values. Look whether one can come from outside.",
        False,
    ),
    "pickle": _Kind(
        "call(s) decode with pickle, which can run code. Look whether only this program writes "
        "what they read.",
        False,
    ),
    "built_sql": _Kind(
        "SQL statement(s) are put together from values. Look whether each is a fixed name, with "
        "the data given as parameters.",
        False,
    ),
}

SHELLS = {"os.popen", "os.system", "subprocess.getoutput"}
DECODES_CODE = {"cloudpickle.load", "cloudpickle.loads", "dill.load", "dill.loads", "marshal.loads"}
PICKLES = {"pickle.load", "pickle.loads"} | DECODES_CODE
STATEMENT = re.compile(r"\s*(?:select|insert|update|delete|replace|create|drop|alter)\b", re.I)


def check_security(workspace, config):
    """craftsperson/enforce-security-at-trust-boundaries

    Ruff refuses `eval` (S307) and a request with `verify=False` (S501).
    """
    found = []
    for module in workspace.production:
        names = Names(module)
        for node in ast.walk(module.tree):
            kind = _security_kind(module, names, node)
            if kind:
                found.append((kind, location(module.relative, node.lineno)))
    signals = _signals(SECURITY, found)
    if not workspace.production:
        return not_applicable(signals, ["no production code to look at"])
    faults, questions = _by_kind(SECURITY, found)
    said = [
        "production code has no unsafe decoding, text run as code, or check of certificates "
        "switched off that this check knows",
        "A check cannot tell whether each entry point asks who calls it and what they may do.",
    ]
    return judged(signals, faults, questions, said)


def _security_kind(module, names: Names, node: ast.AST) -> str:
    if isinstance(node, ast.Assign):
        return _setting_kind(names, node)
    if not isinstance(node, ast.Call):
        return ""
    name = names.of_call(node)
    given = {keyword.arg: keyword.value for keyword in node.keywords if keyword.arg}
    if name == "exec" and node.args and not isinstance(node.args[0], ast.Constant):
        return "runs_text_as_code"
    if name == "yaml.unsafe_load" or (
        name == "yaml.load" and _is_unsafe_loader(names, node, given)
    ):
        return "unsafe_yaml"
    if name == "ssl._create_unverified_context":
        return "no_certificate_check"
    if _allows_every_origin(given):
        return "open_to_every_origin"
    if name in PICKLES:
        return "pickle"
    return _built_kind(module, names, node, given)


def _setting_kind(names: Names, node: ast.Assign) -> str:
    """`context.check_hostname = False` and `context.verify_mode = ssl.CERT_NONE`."""
    target = node.targets[0]
    if not isinstance(target, ast.Attribute):
        return ""
    is_off = target.attr == "check_hostname" and _is_false(node.value)
    is_none = target.attr == "verify_mode" and names.of(node.value) == "ssl.CERT_NONE"
    return "no_certificate_check" if is_off or is_none else ""


def _is_false(node: ast.AST | None) -> bool:
    return isinstance(node, ast.Constant) and node.value is False


def _is_unsafe_loader(names: Names, call: ast.Call, given: dict[str, ast.expr]) -> bool:
    loader = given.get("Loader") or (call.args[1] if len(call.args) > 1 else None)
    unsafe = {"yaml.Loader", "yaml.UnsafeLoader", "yaml.CLoader"}
    return loader is not None and names.of(loader) in unsafe


def _allows_every_origin(given: dict[str, ast.expr]) -> bool:
    origins = given.get("allow_origins")
    allows = given.get("allow_credentials")
    is_open = isinstance(origins, ast.List) and '"*"' in unparse(origins).replace("'", '"')
    return is_open and isinstance(allows, ast.Constant) and allows.value is True


def _built_kind(module, names: Names, call: ast.Call, given: dict[str, ast.expr]) -> str:
    if not call.args:
        return ""
    name = names.of_call(call)
    shell = given.get("shell")
    is_shell = isinstance(shell, ast.Constant) and shell.value is True
    if name in SHELLS or (is_shell and name.startswith(("subprocess.", "asyncio."))):
        text = _text_of(module, call, call.args[0])
        is_quoted = "quote(" in unparse(text) or "shlex.join(" in unparse(text)
        return "built_shell_command" if _is_built(text) and not is_quoted else ""
    last = call.func.attr if isinstance(call.func, ast.Attribute) else ""
    if last in {"execute", "executemany", "executescript"}:
        text = _text_of(module, call, call.args[0])
        return "built_sql" if _is_built(text) and _is_statement(text) else ""
    return ""


def _text_of(module, call: ast.Call, node: ast.expr) -> ast.expr:
    """The value behind a name, when the function gives it one built text."""
    if isinstance(node, ast.Name):
        built = [one for one in values_of(scope_of(module, call), node.id) if _is_built(one)]
        return built[0] if built else node
    return node


def _is_built(node: ast.expr) -> bool:
    """A text with values in it, by an f-string, `%`, `+` or `format`."""
    if isinstance(node, ast.JoinedStr):
        return any(isinstance(part, ast.FormattedValue) for part in node.values)
    if isinstance(node, ast.BinOp):
        parts = [node.left, node.right]
        is_text = any(
            isinstance(one, (ast.Constant, ast.JoinedStr)) or _is_built(one) for one in parts
        )
        return is_text and not all(isinstance(one, ast.Constant) for one in parts)
    is_method = isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
    return is_method and node.func.attr == "format" and isinstance(node.func.value, ast.Constant)


def _is_statement(node: ast.expr) -> bool:
    texts = [
        one.value
        for one in ast.walk(node)
        if isinstance(one, ast.Constant) and isinstance(one.value, str)
    ]
    return any(STATEMENT.match(text) for text in texts)


# --- Data from outside --------------------------------------------------------------------

DECODERS = {
    "json.load",
    "json.loads",
    "orjson.loads",
    "tomllib.load",
    "tomllib.loads",
    "ujson.loads",
    "yaml.safe_load",
}
# These say little about what is in the data, so they claim nothing that is not checked.
SAYS_LITTLE = {"Any", "Mapping", "None", "Sequence", "bool", "dict", "float", "int", "list"}
SAYS_LITTLE |= {"object", "str", "Dict", "List", "Optional", "typing", "collections", "abc"}

TRUST = {
    "claimed_type": _Kind(
        "place(s) give decoded data a type with `cast` or an annotation, and nothing checks it",
        True,
    ),
    "unchecked_model": _Kind(
        "model(s) are made from decoded data with `model_construct`, which checks nothing", True
    ),
    "unchecked_dataclass": _Kind(
        "dataclass(es) are made from decoded data, and a dataclass checks nothing", True
    ),
    "used_as_it_came": _Kind(
        "function(s) use decoded data with no model and no look at its types. Look whether the "
        "data comes from outside, and what a wrong value does.",
        False,
    ),
}
VALIDATES = {
    "TypeAdapter",
    "isinstance",
    "model_validate",
    "parse_obj",
    "validate",
    "validate_python",
}


def check_untrusted_input(workspace, config):
    """craftsperson/validate-untrusted-input-at-boundaries"""
    dataclasses = {
        node.name
        for module in workspace.production
        for node in module.classes()
        if any(re.search(r"\bdataclass$", name) for name in decorator_names(node))
        and not _checks_itself(node)
    }
    found = []
    decoded = 0
    for module in workspace.production:
        names = Names(module)
        for call in module.calls():
            if _decodes(names, call):
                decoded += 1
                kind = _trust_kind(module, call, dataclasses)
                if kind:
                    found.append((kind, location(module.relative, call.lineno)))
    signals = {"places_that_decode": decoded} | _signals(TRUST, found)
    if not decoded:
        return not_applicable(signals, ["production code decodes no data that this check knows"])
    faults, questions = _by_kind(TRUST, found)
    said = [
        f"none of the {decoded} place(s) that decode data claims a type that nothing checks",
        "A check cannot tell whether the rules for the data are strict enough.",
    ]
    return judged(signals, faults, questions, said)


def _checks_itself(node: ast.ClassDef) -> bool:
    return any(is_function(one) and one.name == "__post_init__" for one in node.body)


def _decodes(names: Names, call: ast.Call) -> bool:
    if names.of_call(call) in DECODERS:
        return True
    is_method = isinstance(call.func, ast.Attribute) and call.func.attr == "json"
    owner = unparse(call.func.value) if is_method else ""
    return bool(re.search(r"(?:resp|response|reply|request)$|\.(?:get|post)\(", owner))


def _trust_kind(module, call: ast.Call, dataclasses: set[str]) -> str:
    value: ast.AST = call
    parent = module.parents.get(value)
    if isinstance(parent, ast.Await):
        value, parent = parent, module.parents.get(parent)
    kind = _kind_of_use(module, value, parent, dataclasses)
    if kind:
        return kind
    scope = scope_of(module, call)
    if isinstance(parent, ast.Assign) and isinstance(parent.targets[0], ast.Name):
        name = parent.targets[0].id
        for node in ast.walk(scope):
            if isinstance(node, ast.Name) and node.id == name and isinstance(node.ctx, ast.Load):
                kind = _kind_of_use(module, node, module.parents.get(node), dataclasses)
                if kind:
                    return kind
    if _validates(scope, dataclasses) or not _comes_from_outside(call, scope):
        return ""
    return "used_as_it_came"


def _comes_from_outside(call: ast.Call, scope: ast.AST) -> bool:
    """The body of a response, or a text that the caller gives. A file is most often our own."""
    if isinstance(call.func, ast.Attribute) and call.func.attr == "json":
        return True
    given = {one.arg for one in ast.walk(scope) if isinstance(one, ast.arg)}
    return bool(call.args) and unparse(call.args[0]) in given


def _kind_of_use(module, value: ast.AST, parent: ast.AST | None, dataclasses: set[str]) -> str:
    if isinstance(parent, ast.AnnAssign) and _claims(parent.annotation):
        return "claimed_type"
    if isinstance(parent, ast.Call):
        is_cast = unparse(parent.func) in {"cast", "typing.cast"} and len(parent.args) == 2
        if is_cast and value is parent.args[1] and _claims(parent.args[0]):
            return "claimed_type"
    if isinstance(parent, ast.keyword) and parent.arg is None:
        made = module.parents.get(parent)
        name = unparse(made.func) if isinstance(made, ast.Call) else ""
        if name.endswith(".model_construct"):
            return "unchecked_model"
        if name.rsplit(".", 1)[-1] in dataclasses:
            return "unchecked_dataclass"
    return ""


def _claims(annotation: ast.AST) -> bool:
    """Whether a type says more than what kind of container it is."""
    if isinstance(annotation, ast.Constant) and isinstance(annotation.value, str):
        words = set(re.findall(r"\w+", annotation.value))
    else:
        words = {one.id for one in ast.walk(annotation) if isinstance(one, ast.Name)}
        words |= {one.attr for one in ast.walk(annotation) if isinstance(one, ast.Attribute)}
    return bool(words - SAYS_LITTLE)


def _validates(scope: ast.AST, dataclasses: set[str]) -> bool:
    """Whether the function gives something to a validator, or fills a model with it."""
    for node in ast.walk(scope):
        if isinstance(node, ast.Match):
            return True
        if not isinstance(node, ast.Call):
            continue
        last = unparse(node.func).rsplit(".", 1)[-1]
        if last in VALIDATES or last.startswith(("validate", "parse_", "_parse", "_validate")):
            return True
        fills = any(keyword.arg is None for keyword in node.keywords)
        if fills and last[:1].isupper() and last not in dataclasses:
            return True
    return False


# --- Stored data --------------------------------------------------------------------------

REFERS = re.compile(r"create\s+table\b.*?\b(?:references|foreign\s+key)\b", re.I | re.S)


def check_stored_data(workspace, config):
    """craftsperson/protect-persistent-data-integrity"""
    roots = {"sqlite3", "aiosqlite", "apsw"}
    users = [module for module in workspace.production if module.imported_roots() & roots]
    texts = [(module, node) for module in workspace.production for node in _texts_in(module)]
    schemas = [path for path in workspace.files if path.endswith(".sql")]
    signals = {"modules_with_sqlite": [module.relative for module in users]}
    if not users:
        said = "production code uses no SQLite, the only store that this check reads"
        return not_applicable(signals, [said])
    refers = [
        location(module.relative, node.lineno)
        for module, node in texts
        if REFERS.search(node.value)
    ]
    refers += [location(path) for path in schemas if REFERS.search(workspace.read(path) or "")]
    is_on = any("foreign_keys" in module.source for module in workspace.production) or any(
        "foreign_keys" in (workspace.read(path) or "") for path in schemas
    )
    signals |= {"schemas_with_references": len(refers), "foreign_keys_are_on": is_on}
    if not refers:
        said = [
            "no schema for SQLite that this check can read has a reference between tables",
            "A check cannot tell whether the changes that belong together are in one transaction.",
        ]
        return judged(signals, [], [], said)
    text = (
        f"{len(refers)} schema(s) have references between tables, and nothing sets "
        "`PRAGMA foreign_keys = ON`, without which SQLite does not look at them"
    )
    said = [
        "the schema has references between tables, and the code sets the pragma `foreign_keys`",
        "A check cannot tell whether each connection sets it, or whether the changes that belong "
        "together are in one transaction.",
    ]
    return judged(signals, [] if is_on else [(text, refers)], [], said)


def _texts_in(module) -> list[ast.Constant]:
    return [
        node
        for node in ast.walk(module.tree)
        if isinstance(node, ast.Constant) and isinstance(node.value, str)
    ]
