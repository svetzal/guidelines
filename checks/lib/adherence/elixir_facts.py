"""An Elixir workspace as the checks read it: files, modules, functions and tests.

The syntax comes from `checks/elixirfacts/elixirfacts.exs`, a script that Elixir
itself runs. It reads source with `Code.string_to_quoted` and never compiles or
loads any of it. What the code means is worked out here, and what a check makes
of it is in `elixir_checks.py`.

A node of the tree has a kind, a line, a value and children:

    module     `Shop.Repo`, with its full name as the value
    call       `Repo.get(User, id)`: the value is "Shop.Repo.get" and the children
               are the arguments. ":timer.sleep" for an Erlang module, ".assigns"
               when the dot is on a value, which is then the first child, and a
               bare "assert" for a local or imported name. Operators are calls too.
    capture    `&String.to_atom/1`
    fn         its clauses. For `&(&1 + 1)` the value is "&" and the child its body.
    clause     `pattern -> body`, in `fn`, `case`, `with` and the like
    defmodule  with its full name
    define     `@fields [...]`, and `attribute` for reading `@fields`
    alias      the full name, and the short one as the child
    text       an interpolated string, with its parts
    block, list, tuple, map, struct, atom, string, number, var, sigil, other
"""

import functools
import json
import os
import pathlib
import re
import shutil
import subprocess
import tempfile

from .predicates import CannotRead

SCRIPT = pathlib.Path(__file__).resolve().parents[2] / "elixirfacts" / "elixirfacts.exs"

OLDEST_ELIXIR = (1, 14)

# Code that is not the project's own, or that a tool wrote.
SKIP_DIRECTORIES = {
    "_build",
    "deps",
    "fixtures",
    "node_modules",
    "target",
    "testdata",
    "third_party",
    "vendor",
}

# Phoenix generates the functions that set up test data in `test/support/fixtures`.
# They are code of the project, not files that a test reads.
OWN_FIXTURES = ("support", "fixtures")

# Folders of a mix project whose code the running system does not hold.
TOOL_DIRECTORIES = {"bench", "config", "examples", "priv", "rel", "scripts", "test"}

DEFINITIONS = {"def", "defp", "defmacro", "defmacrop"}

TEST_MACROS = {"feature", "property", "test"}

DIRECTIVES = {"import", "use"}

LAST_NAME = re.compile(r"\w+[!?]?$")


# --------------------------------------------------------------------------
# Running the extractor
# --------------------------------------------------------------------------


def read_trees(paths):
    """The extractor's document for these files."""
    elixir = shutil.which("elixir")
    if elixir is None:
        raise CannotRead(
            "This check reads Elixir code with Elixir's own parser, and there is no elixir "
            "command on the PATH."
        )
    # The options a person sets for their own sessions are not for this one.
    environment = {
        name: value
        for name, value in os.environ.items()
        if not name.startswith(("ERL_", "ELIXIR_")) and name != "MIX_ENV"
    }
    with tempfile.TemporaryDirectory() as scratch:
        listing = pathlib.Path(scratch) / "files"
        listing.write_text("".join(f"{path}\n" for path in paths), encoding="utf-8")
        # Version managers choose an Elixir by the current folder, and the workspace
        # must not choose the one that reads it.
        completed = subprocess.run(
            [elixir, str(SCRIPT), str(listing)],
            cwd=scratch,
            env=environment,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            check=False,
        )
    oldest = ".".join(map(str, OLDEST_ELIXIR))
    if completed.returncode != 0:
        reason = completed.stderr.decode("utf-8", "replace").strip()
        raise CannotRead(
            f"This check needs Elixir {oldest} or newer to read the code, and the elixir "
            f"command on the PATH could not do it.\n{reason}"
        )
    document = json.loads(completed.stdout)
    version = tuple(int(part) for part in re.findall(r"\d+", document["elixir"])[:2])
    if version < OLDEST_ELIXIR:
        raise CannotRead(
            f"This check needs Elixir {oldest} or newer to read the code, and the elixir "
            f"command on the PATH is {document['elixir']}."
        )
    return document


def source_paths(root):
    """Every Elixir file of the project's own, and the folders that hold a mix.exs."""
    paths, projects = [], []
    for folder, folders, files in os.walk(root):
        here = pathlib.Path(folder)
        folders[:] = sorted(
            name
            for name in folders
            if not name.startswith(".")
            and (name not in SKIP_DIRECTORIES or (here.name, name) == OWN_FIXTURES)
            and not (here / name / ".git").exists()
        )
        if "mix.exs" in files:
            projects.append(here.relative_to(root))
        paths.extend(
            here / name
            for name in files
            if name.endswith((".ex", ".exs")) and not name.startswith(".")
        )
    return sorted(paths, key=lambda path: path.relative_to(root).as_posix()), projects


# --------------------------------------------------------------------------
# Nodes
# --------------------------------------------------------------------------


class Node:
    """One node of a syntax tree, which also knows what it is in."""

    __slots__ = ("children", "kind", "line", "parent", "value")

    def __init__(self, kind, line, value, parent):
        self.kind = kind
        self.line = line
        self.value = value
        self.parent = parent
        self.children = []

    def walk(self):
        """This node and everything in it, in the order of the source."""
        waiting = [self]
        while waiting:
            node = waiting.pop()
            yield node
            waiting.extend(reversed(node.children))

    def ancestors(self):
        """`(ancestor, child)` pairs outward, where the child is the one that holds this node."""
        child, node = self, self.parent
        while node is not None:
            yield node, child
            child, node = node, node.parent

    def inside(self, *calls):
        return any(node.is_call(*calls) for node, _ in self.ancestors())

    def is_call(self, *names):
        return self.kind == "call" and self.value in names

    def is_atom(self, *names):
        return self.kind == "atom" and (not names or self.value in names)

    @property
    def base_name(self):
        """`get` for `Shop.Repo.get`, `:timer.get` and `.get`."""
        last = LAST_NAME.search(self.value)
        return last.group() if last else self.value

    def options(self):
        """The keyword arguments at the end of a call, its blocks included."""
        pairs = {}
        for argument in self.children[-2:]:
            pairs.update(keywords(argument))
        return pairs

    def arguments(self):
        """The arguments of a call without its blocks."""
        last = self.children[-1] if self.children else None
        return self.children[:-1] if last and "do" in keywords(last) else self.children

    def atoms(self):
        return [node.value for node in self.walk() if node.kind == "atom"]


def tree(raw):
    """Nodes for the nested lists of the extractor."""
    root = Node(raw[0], raw[1], raw[2], None)
    waiting = [(root, raw[3])]
    while waiting:
        parent, children = waiting.pop()
        for kind, line, value, inner in children:
            node = Node(kind, line, value, parent)
            parent.children.append(node)
            if inner:
                waiting.append((node, inner))
    return root


def keywords(node):
    """`{name: value}` for a keyword list, or an empty dict for anything else."""
    if node is None or node.kind not in {"list", "map"}:
        return {}
    pairs = {}
    for item in node.children:
        if item.kind == "tuple" and len(item.children) == 2 and item.children[0].is_atom():
            pairs[item.children[0].value] = item.children[1]
    return pairs


def statements(body):
    """The expressions of a body, which is one expression or a block of them."""
    if body is None:
        return []
    return body.children if body.kind == "block" else [body]


def clauses(node):
    """`(patterns, guard, body)` for each `->` in a block or an `fn`."""
    found = []
    for item in node.children if node.kind in {"fn", "list", "block"} else [node]:
        if item.kind != "clause":
            continue
        patterns, body = item.children
        patterns, guard = patterns.children, None
        if len(patterns) == 1 and patterns[0].is_call("when"):
            *patterns, guard = patterns[0].children
        found.append((patterns, guard, body))
    return found


# --------------------------------------------------------------------------
# Files, modules and functions
# --------------------------------------------------------------------------


class Function:
    """One clause of a function or macro."""

    def __init__(self, module, node):
        self.module = module
        self.node = node
        self.line = node.line
        self.kind = node.value
        head = node.children[0]
        self.guard = None
        if head.is_call("when") and len(head.children) == 2:
            head, self.guard = head.children
        self.name = head.value if head.kind in {"call", "var"} else ""
        self.params = head.children if head.kind == "call" else []
        self.body = node.children[1] if len(node.children) > 1 else None

    @property
    def is_macro(self):
        return self.kind.startswith("defmacro")

    @property
    def result(self):
        """The expression in the `do` block."""
        return keywords(self.body).get("do")


class Test:
    """One `test` block."""

    def __init__(self, module, node):
        self.module = module
        self.node = node
        self.line = node.line
        arguments = node.arguments()
        name = arguments[0] if arguments else None
        self.name = written(name) if name else ""
        self.body = node.children[-1]

    @property
    def is_skipped(self):
        """Is it left out of the run, by a tag on it, its `describe` or its module?"""
        for holder, child in self.node.ancestors():
            if holder.kind == "block" and any(map(skips, tags_above(holder, child))):
                return True
            if holder.kind == "defmodule":
                break
        return False


def written(node):
    """The text of a name, with `#{..}` where it is interpolated."""
    if node.kind == "text":
        return "".join(part.value if part.kind == "string" else "#{..}" for part in node.children)
    return node.value or ""


def tags_above(block, child):
    """The tags in a block that count for one of its children."""
    tags = []
    for sibling in block.children:
        if sibling.kind == "define" and sibling.value in {"moduletag", "describetag"}:
            tags.append(sibling)
    for sibling in reversed(block.children[: block.children.index(child)]):
        if sibling.kind != "define":
            break
        tags.append(sibling)
    return tags


def skips(tag):
    value = tag.children[0]
    if tag.value not in {"tag", "moduletag", "describetag"}:
        return False
    said = keywords(value).get("skip")
    return value.is_atom("skip") or (said is not None and not said.is_atom("false", "nil"))


@functools.lru_cache
def holders_of(names):
    """`{"sleep": ["Process"]}` for `Process.sleep`."""
    holders = {}
    for full in sorted(names):
        holder, _, last = full.rpartition(".")
        holders.setdefault(last, []).append(holder)
    return holders


class Module:
    """One `defmodule`, without the modules inside it."""

    def __init__(self, file, node):
        self.file = file
        self.node = node
        self.name = node.value
        self.line = node.line
        self.functions = [
            Function(self, found)
            for found in self.walk()
            if found.is_call(*DEFINITIONS) and found.children and not found.inside("quote")
        ]
        self.function_names = {function.name for function in self.functions}
        self.attributes = {}
        for found in self.walk():
            if found.kind == "define" and not found.inside(*DEFINITIONS):
                self.attributes.setdefault(found.value, found.children[0])
        # `imports` has the modules of `used` too: what either brings in is in scope.
        self.imports, self.used = set(), set()
        self.injected_aliases = {}

    def walk(self):
        """The nodes of this module, and not those of a module inside it."""
        waiting = list(reversed(self.node.children))
        while waiting:
            node = waiting.pop()
            yield node
            if node.kind != "defmodule":
                waiting.extend(reversed(node.children))

    def function(self, name):
        return [function for function in self.functions if function.name == name]

    def directives(self):
        """What the module imports and uses itself, not what it quotes for others."""
        return [
            node for node in self.walk() if node.is_call(*DIRECTIVES) and not node.inside("quote")
        ]

    def uses(self, *names):
        return any(name in self.used for name in names)

    def full_name(self, node):
        """The name of what a call or capture calls, through the aliases that a
        `use` brought in. The extractor has followed the ones in the file."""
        first, dot, rest = node.value.partition(".")
        if dot and first in self.injected_aliases:
            return self.injected_aliases[first] + dot + rest
        return node.value

    def names(self, node, wanted):
        """The one of these full names that a call or capture stands for, or None."""
        if node.kind not in {"call", "capture"}:
            return None
        name = self.full_name(node)
        if name in wanted:
            return name
        if "." in name or name in self.function_names:
            return None
        holders = holders_of(frozenset(wanted)).get(name, ())
        return next((f"{holder}.{name}" for holder in holders if holder in self.imports), None)

    def where(self, node):
        return f"{self.file.path}:{node.line}"

    @property
    def is_tool(self):
        """Is it a mix task, which a person runs and the system does not?"""
        return self.uses("Mix.Task") or self.name.startswith("Mix.Tasks.")


class SourceFile:
    """One file, and what it is for."""

    def __init__(self, path, project, facts):
        self.path = path.as_posix()
        self.error = facts.get("error")
        self.error_line = facts.get("line")
        parts = path.relative_to(project).parts
        self.project = project.as_posix()
        self.is_test_code = parts[0] == "test"
        self.holds_tests = self.is_test_code and path.name.endswith("_test.exs")
        self.is_production = path.suffix == ".ex" and parts[0] not in TOOL_DIRECTORIES
        self.tree = tree(facts["tree"]) if "tree" in facts else None
        self.modules = []
        if self.tree:
            self.modules = [
                Module(self, node) for node in self.tree.walk() if node.kind == "defmodule"
            ]


class ElixirWorkspace:
    """Every Elixir file under a root."""

    def __init__(self, root):
        paths, projects = source_paths(root)
        if not paths:
            raise CannotRead("There is no Elixir source file here.")
        document = read_trees([path.resolve() for path in paths])
        self.library_names = set(document["library_names"])
        self.files = []
        for path, facts in zip(paths, document["files"], strict=True):
            relative = path.relative_to(root)
            holders = [project for project in projects if relative.is_relative_to(project)]
            project = max(holders, key=lambda folder: len(folder.parts), default=pathlib.Path())
            self.files.append(SourceFile(relative, project, facts))
        if all(file.error for file in self.files):
            raise CannotRead(f"Elixir can parse none of the {len(self.files)} file(s) here.")
        self.modules = [module for file in self.files for module in file.modules]
        self.by_name = {module.name: module for module in reversed(self.modules)}
        for module in self.modules:
            self.bring_in(module, module.directives(), set())

    # ---- What a module has in scope ------------------------------------------

    def bring_in(self, module, directives, seen):
        """Add what these `import`, `use` and `alias` lines give the module."""
        for node in directives:
            if node.kind == "alias":
                module.injected_aliases.setdefault(node.children[0].value, node.value)
                continue
            target = node.children[0] if node.children else None
            if target is None or target.kind != "module":
                continue
            name = target.value
            module.imports.add(name)
            if node.value == "use":
                module.used.add(name)
            choice = node.children[1].value if len(node.children) > 1 else None
            if node.value == "use" and name in self.by_name and (name, choice) not in seen:
                seen.add((name, choice))
                self.bring_in(module, self.quoted_by_use(self.by_name[name], choice), seen)

    def quoted_by_use(self, template, choice):
        """The directives that `use Template, choice` puts in a module.

        They are read from the `quote` blocks of `__using__`, or of `using` in a
        case template, and from the functions those call: `apply(__MODULE__, which,
        [])` calls the one that the choice names.
        """
        starts = [function.node for function in template.function("__using__")]
        starts += [node for node in template.walk() if node.is_call("using")]
        chosen = any(node.is_call("apply") for start in starts for node in start.walk())
        if chosen and choice:
            starts += [function.node for function in template.function(choice)]
        found, seen = [], set()
        while starts:
            start = starts.pop(0)
            if id(start) in seen:
                continue
            seen.add(id(start))
            for node in start.walk():
                if not node.inside("quote"):
                    continue
                if node.kind == "alias" or node.is_call(*DIRECTIVES):
                    found.append(node)
                elif node.is_call("unquote"):
                    called = [inner.value for inner in node.walk() if inner.kind in {"call", "var"}]
                    starts += [
                        function.node for name in called for function in template.function(name)
                    ]
        return found

    # ---- Parts of the workspace ----------------------------------------------

    @property
    def test_modules(self):
        return [module for module in self.modules if module.file.is_test_code]

    @property
    def running_modules(self):
        """The modules of the running system: no tests, scripts or mix tasks."""
        return [
            module for module in self.modules if module.file.is_production and not module.is_tool
        ]

    def tests(self):
        """Every test that the suite runs."""
        found = []
        for module in self.modules:
            if not module.file.holds_tests:
                continue
            for node in module.walk():
                is_test = node.is_call(*TEST_MACROS) and "do" in node.options()
                if is_test and not node.inside(*DEFINITIONS):
                    test = Test(module, node)
                    if not test.is_skipped:
                        found.append(test)
        return found

    def parse_errors(self):
        return [
            {
                "where": f"{file.path}:{file.error_line}" if file.error_line else file.path,
                "error": file.error,
            }
            for file in self.files
            if file.error
        ]
