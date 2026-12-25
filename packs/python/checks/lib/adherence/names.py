"""What the names in a module stand for: imports, and the values that a function gives them."""

import ast
from collections.abc import Iterator

from .predicates import is_function

SCOPES = (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda, ast.ClassDef)


def imports_of(module) -> dict[str, str]:
    """Each name that an import makes, with where it comes from: `loads` is `json.loads`."""
    names = {}
    for node in ast.walk(module.tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                whole = alias.name if alias.asname else alias.name.split(".")[0]
                names[alias.asname or whole] = whole
        elif isinstance(node, ast.ImportFrom) and node.module:
            for alias in node.names:
                names[alias.asname or alias.name] = f"{node.module}.{alias.name}"
    return names


def dotted(node: ast.AST) -> str:
    """`a.b.c` for such an expression, and an empty text for any other."""
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        before = dotted(node.value)
        return f"{before}.{node.attr}" if before else ""
    return ""


class Names:
    """Looks up what the calls of a module call."""

    def __init__(self, module):
        self.module = module
        self.imports = imports_of(module)

    def of(self, node: ast.AST) -> str:
        """The full name behind an expression: `json.loads`, also after `from json import loads`."""
        name = dotted(node)
        first, dot, rest = name.partition(".")
        return f"{self.imports.get(first, first)}{dot}{rest}"

    def of_call(self, node: ast.AST) -> str:
        return self.of(node.func) if isinstance(node, ast.Call) else ""

    def is_imported(self, node: ast.AST) -> bool:
        return dotted(node).partition(".")[0] in self.imports


def inside(node: ast.AST) -> Iterator[ast.AST]:
    """What is in a function or statement, without what is in the functions inside it."""
    waiting = list(ast.iter_child_nodes(node))[::-1]
    while waiting:
        child = waiting.pop()
        yield child
        if not isinstance(child, SCOPES):
            waiting.extend(list(ast.iter_child_nodes(child))[::-1])


def values_of(scope: ast.AST, name: str) -> list[ast.expr]:
    """Each value that a function gives to a name."""
    found = []
    for node in inside(scope):
        if isinstance(node, ast.Assign):
            targets = node.targets
        elif isinstance(node, (ast.AnnAssign, ast.NamedExpr)) and node.value:
            targets = [node.target]
        else:
            continue
        if any(isinstance(target, ast.Name) and target.id == name for target in targets):
            found.append(node.value)
    return found


def scope_of(module, node: ast.AST) -> ast.AST:
    """The function around a node, or the whole module."""
    current = module.parents.get(node)
    while current is not None and not is_function(current):
        current = module.parents.get(current)
    return current or module.tree


def chain_of(module, node: ast.AST) -> Iterator[ast.AST]:
    """Every node around this one, from the inside out."""
    current = module.parents.get(node)
    while current is not None:
        yield current
        current = module.parents.get(current)


def is_public(name: str) -> bool:
    return not name.startswith("_")
