#!/usr/bin/env python3
"""Reusable predicates for deciding whether code exhibits an intent.

Written after the second scenario, not the first. The fx-settlement checks were
mostly "is this name present" and "is this symbol absent", and each one grew its
own traversal. The concurrency scenario needs to ask a different kind of
question — is this call *inside* that construct, does this argument have that
shape — and answering it per-check would have produced eight more bespoke
walks.

What generalizes is the question, not the answer. These are the question forms
that recur:

- `imported_roots`, `references`, `calls` — is a symbol used at all
- `parents`, `within`, `enclosing_function` — is it used *there*
- `decorator_names`, `keyword_map`, `defaults` — what shape does this construct have
- `class_shape` — the several facts every class-level check wants
- `tool_config` — what did the project declare, wherever it declared it

Everything scenario-specific stays in the check that needs it. A constant like
"the fee tier percentages" belongs to one exercise and must not settle here.
"""

import ast
import configparser
import pathlib
import re
import tomllib

SKIP_DIRECTORIES = {
    ".git",
    ".mypy_cache",
    ".pytest_cache",
    ".ruff_cache",
    ".venv",
    "__pycache__",
    "build",
    "dist",
    "node_modules",
    "venv",
}

TEST_DIRECTORY_NAMES = {"test", "tests"}

MUTABLE_LITERAL_TYPES = (ast.List, ast.Dict, ast.Set, ast.ListComp, ast.DictComp, ast.SetComp)

MUTABLE_FACTORIES = {"list", "dict", "set", "bytearray", "defaultdict", "Counter", "OrderedDict"}


def unparse(node):
    """Source text for a node, or an empty string when it cannot be rendered."""
    try:
        return ast.unparse(node)
    except Exception:  # pragma: no cover - defensive on exotic trees
        return ""


class Module:
    """One parsed Python file plus the classification the checks need."""

    def __init__(self, path, root):
        self.path = path
        self.parts = path.relative_to(root).parts
        self.relative = path.relative_to(root).as_posix()
        self.source = path.read_text(encoding="utf-8", errors="replace")
        self.parse_error = None
        self._parents = None
        try:
            self.tree = ast.parse(self.source)
        except SyntaxError as error:
            self.tree = ast.Module(body=[], type_ignores=[])
            self.parse_error = f"{self.relative}: {error}"

    @property
    def is_spec_named(self):
        return self.path.name.endswith("_spec.py")

    @property
    def in_test_directory(self):
        # Deliberately the workspace-relative parts. An absolute path can pick
        # up a "tests" component from wherever the run directory happens to be.
        return any(part in TEST_DIRECTORY_NAMES for part in self.parts)

    @property
    def is_test(self):
        name = self.path.name
        return (
            self.is_spec_named
            or name.startswith("test_")
            or name.endswith("_test.py")
            or name == "conftest.py"
            or self.in_test_directory
        )

    @property
    def parents(self):
        """Child-to-parent map, built once, enabling every containment question."""
        if self._parents is None:
            self._parents = {}
            for parent in ast.walk(self.tree):
                for child in ast.iter_child_nodes(parent):
                    self._parents[child] = parent
        return self._parents

    def imported_roots(self):
        roots = set()
        for node in ast.walk(self.tree):
            if isinstance(node, ast.Import):
                roots.update(alias.name.split(".")[0] for alias in node.names)
            elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
                roots.add(node.module.split(".")[0])
        return roots

    def imported_names(self):
        """Bare names introduced by `from x import y`, mapped to their origin."""
        names = {}
        for node in ast.walk(self.tree):
            if isinstance(node, ast.ImportFrom) and node.module:
                for alias in node.names:
                    names[alias.asname or alias.name] = f"{node.module}.{alias.name}"
        return names

    def classes(self):
        return [node for node in ast.walk(self.tree) if isinstance(node, ast.ClassDef)]

    def functions(self):
        return [node for node in ast.walk(self.tree) if is_function(node)]

    def calls(self):
        return [node for node in ast.walk(self.tree) if isinstance(node, ast.Call)]

    def label(self, node):
        """A stable, readable identifier for a finding."""
        line = getattr(node, "lineno", 0)
        return f"{self.relative}:{line}"


def is_function(node):
    return isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))


def collect(root):
    """Every Python module in a workspace, excluding tool and environment noise."""
    modules = []
    for path in sorted(root.rglob("*.py")):
        if any(part in SKIP_DIRECTORIES for part in path.relative_to(root).parts):
            continue
        modules.append(Module(path, root))
    return modules


def call_name(node):
    """The dotted callee of a Call, e.g. `asyncio.wait_for` or `AsyncMock`."""
    if not isinstance(node, ast.Call):
        return ""
    return unparse(node.func)


def matches_symbol(dotted, wanted):
    """True when a dotted reference names one of `wanted`.

    Two rules, and the second one is why this is not a substring test. A tail
    match handles the ordinary `asyncio.timeout`. A bare name matching the
    target's last segment handles `from asyncio import timeout`, which is the
    author's business and not the intent's.

    What it must never do is match any `.get` against `client.get` — a
    dictionary lookup is not an HTTP request. So the last-segment rule applies
    only when the reference is a bare name with nothing qualifying it.
    """
    segments = dotted.split(".")
    for candidate in wanted:
        target = candidate.split(".")
        if len(segments) >= len(target) and segments[-len(target) :] == target:
            return True
        if len(segments) == 1 and segments[0] == target[-1]:
            return True
    return False


def calls_to(module, wanted):
    """Every call whose callee tail-matches one of `wanted`."""
    return [node for node in module.calls() if matches_symbol(call_name(node), wanted)]


def references(module, wanted):
    """Every name or attribute reference tail-matching one of `wanted`."""
    found = []
    for node in ast.walk(module.tree):
        if isinstance(node, (ast.Name, ast.Attribute)):
            if matches_symbol(unparse(node), wanted):
                found.append(node)
    return found


def ancestors(module, node):
    """Every enclosing node, innermost first."""
    chain = []
    parents = module.parents
    current = parents.get(node)
    while current is not None:
        chain.append(current)
        current = parents.get(current)
    return chain


def within(module, node, types):
    """Is this node lexically inside one of these node types?"""
    return any(isinstance(item, types) for item in ancestors(module, node))


def enclosing_function(module, node):
    """The innermost function containing a node, or None at module scope."""
    for item in ancestors(module, node):
        if is_function(item):
            return item
    return None


def in_async_context(module, node):
    """Is this node inside an `async def`?"""
    function = enclosing_function(module, node)
    return isinstance(function, ast.AsyncFunctionDef)


def guarded_by_call(module, node, wanted):
    """Is this node inside a `with`/`async with` whose context manager is `wanted`?

    This is the containment question that timeout scopes and resource cleanup
    both reduce to: the construct exists, but it only counts where it encloses
    the operation it is supposed to bound.
    """
    for item in ancestors(module, node):
        if not isinstance(item, (ast.With, ast.AsyncWith)):
            continue
        for handler in item.items:
            if matches_symbol(unparse(handler.context_expr), wanted):
                return True
            if isinstance(handler.context_expr, ast.Call) and matches_symbol(
                call_name(handler.context_expr), wanted
            ):
                return True
    return False


def decorator_names(node):
    """Decorator source text for a definition, outermost call peeled off."""
    names = []
    for item in getattr(node, "decorator_list", []):
        names.append(unparse(item))
        if isinstance(item, ast.Call):
            names.append(unparse(item.func))
    return names


def keyword_map(node):
    """Keyword arguments of a Call, as `name -> source text`."""
    if not isinstance(node, ast.Call):
        return {}
    return {keyword.arg: unparse(keyword.value) for keyword in node.keywords if keyword.arg}


def defaults(node):
    """Every default value expression on a function, positional and keyword-only."""
    if not is_function(node):
        return []
    return [item for item in node.args.defaults + node.args.kw_defaults if item is not None]


def is_mutable_default(node):
    """Does this default expression allocate mutable state shared across calls?"""
    if isinstance(node, MUTABLE_LITERAL_TYPES):
        return True
    if isinstance(node, ast.Call):
        return call_name(node).split(".")[-1] in MUTABLE_FACTORIES
    return False


def class_shape(node):
    """The facts every class-level check wants, gathered once."""
    bases = set()
    for base in node.bases:
        text = unparse(base)
        bases.add(text)
        bases.add(text.rsplit(".", 1)[-1])
    return {
        "bases": bases,
        "decorators": decorator_names(node),
        "keywords": {
            keyword.arg: unparse(keyword.value) for keyword in node.keywords if keyword.arg
        },
        "body": "\n".join(unparse(statement) for statement in node.body),
    }


def tool_config(root, tool):
    """Merged configuration for a tool, from wherever a project declared it.

    `tool` names the pyproject table (`pytest.ini_options`) and the ini section
    heading is derived from its first segment, which covers the layouts Python
    projects actually use.
    """
    settings = {}
    table = tool.split(".")

    pyproject = root / "pyproject.toml"
    if pyproject.is_file():
        try:
            data = tomllib.loads(pyproject.read_text(encoding="utf-8"))
        except tomllib.TOMLDecodeError:
            data = {}
        section = data.get("tool", {})
        for key in table:
            section = section.get(key, {}) if isinstance(section, dict) else {}
        if isinstance(section, dict):
            settings.update(section)

    name = table[0]
    for filename, heading in (
        (f"{name}.ini", name),
        ("setup.cfg", f"tool:{name}"),
        ("tox.ini", name),
    ):
        candidate = root / filename
        if not candidate.is_file():
            continue
        parser = configparser.ConfigParser()
        try:
            parser.read(candidate, encoding="utf-8")
        except configparser.Error:
            continue
        if parser.has_section(heading):
            settings.update(dict(parser.items(heading)))

    return settings


class MissingSetting(Exception):
    """A check cannot decide until the project supplies a setting.

    The message is a whole sentence for the person who can fix it: the runner
    prints it as it stands, and the verifier shows it beside the intent.
    """


class CannotRead(Exception):
    """A check cannot read the code: a program it needs is not there, or no file parses.

    The first line of the message is a whole sentence, as for `MissingSetting`.
    """


def business_rule_detector(config):
    """A predicate over source text: does it state the project's business rules?

    Which literals are business rules is something only the project knows, so a
    check that asks cannot decide until the project says.
    """
    pattern = config.get("business_rule_pattern")
    if not isinstance(pattern, str) or not pattern:
        raise MissingSetting(
            "This check needs to know which values in the code are business rules: set "
            "business_rule_pattern to a regular expression that matches them, such as the "
            "rates and limits the project works with."
        )
    rule = re.compile(pattern)
    minimum = config.get("business_rule_minimum_matches", 2)
    return lambda source: len(set(rule.findall(source))) >= minimum


def as_patterns(value):
    """Normalize an ini-or-TOML setting that may be a list or whitespace string."""
    if value is None:
        return []
    if isinstance(value, str):
        return value.split()
    return [str(item) for item in value]


def declared_requires_python(root):
    pyproject = root / "pyproject.toml"
    if not pyproject.is_file():
        return None
    try:
        data = tomllib.loads(pyproject.read_text(encoding="utf-8"))
    except tomllib.TOMLDecodeError:
        return None
    return data.get("project", {}).get("requires-python")


def declared_dependencies(root):
    """Every dependency name a project declared, runtime and grouped."""
    pyproject = root / "pyproject.toml"
    if not pyproject.is_file():
        return set()
    try:
        data = tomllib.loads(pyproject.read_text(encoding="utf-8"))
    except tomllib.TOMLDecodeError:
        return set()
    raw = list(data.get("project", {}).get("dependencies", []))
    for group in data.get("dependency-groups", {}).values():
        raw.extend(item for item in group if isinstance(item, str))
    for extra in data.get("project", {}).get("optional-dependencies", {}).values():
        raw.extend(extra)
    names = set()
    for item in raw:
        names.add(item.split("[")[0].split(">")[0].split("<")[0].split("=")[0].split(";")[0].strip())
    return names


def result(followed, signals, evidence, locations=None):
    """The shape every check returns.

    `locations` is where in the workspace the observations were made, as
    `{"path": <workspace-relative>, "line": <int>}` records (the line is
    optional), so a verifier can render the verdict the way a linter does.
    A check with no natural location leaves it empty; the verdict itself never
    depends on it.
    """
    return {
        "applicable": True,
        "followed": bool(followed),
        "signals": signals,
        "evidence": evidence,
        "locations": list(locations or []),
    }


def unproven(signals, evidence, to_judge=()):
    """The verdict of a check that looked for faults and found none.

    Such a check can refute an intent and cannot show that it is held, so
    `followed` is null rather than true. `evidence` says what was found and what
    a check cannot judge. There is no fault, so there is no location.

    `to_judge` names places that are not faults, and that only a person can settle.
    Each has a `text` and the `locations` it is about. The key is left out when there
    are none.
    """
    verdict = {
        "applicable": True,
        "followed": None,
        "signals": signals,
        "evidence": evidence,
        "locations": [],
    }
    if to_judge:
        verdict["to_judge"] = list(to_judge)
    return verdict


def not_applicable(signals, evidence, locations=None):
    """The verdict for an intent this workspace never had occasion to exhibit.

    Some intents are conditional: "mock only owned boundaries" binds code that
    mocks something, and "keep specs beside the module" binds code that has
    specs. Forcing a conditional intent into a boolean scores the absence of the
    condition as a violation, which is how a suite that tested everything
    against a live server got marked down for not specifying its mocks.

    A third state keeps that honest. Not-applicable intents leave the
    denominator rather than failing, so an adherence rate always means "of the
    intents this work had occasion to exhibit".
    """
    # A verifier reads `applicable` first, so `False` here is inert: it never
    # counts as a violation and never enters an adherence denominator. It is not
    # null, because null is what an applicable check says when it found nothing
    # wrong.
    return {
        "applicable": False,
        "followed": False,
        "signals": signals,
        "evidence": evidence,
        "locations": list(locations or []),
    }


def location(path, line=None):
    """One verdict location. `line` is one-based and omitted when unknown."""
    record = {"path": path}
    if line:
        record["line"] = int(line)
    return record


def location_from_label(label):
    """The location behind a `path:line` label such as `RustModule.label` builds."""
    path, colon, line = label.rpartition(":")
    if not colon:
        return location(label)
    return location(path, int(line) if line.isdigit() else None)


# --------------------------------------------------------------------------
# Rust
#
# Python's `ast` has no counterpart here, so `rustfacts/` — a small syn-based
# binary — supplies the same facts as JSON. What survives the change of parser
# is the *question forms*, not the traversals: "is a symbol used", "is it used
# there", "what shape does this construct have", "what did the project declare"
# all still apply, and each needs a different implementation underneath.
#
# The differences are real and worth naming. Rust's test scope is an attribute
# (`#[cfg(test)]`) rather than a directory, so production and test code
# interleave inside one file and the partition is per item, not per module. The
# attribute can also sit on a `mod tests;` in another file, so the extractor
# follows the module declarations and marks the files that only tests load.
# Panicking is a macro, not a call. Substitution is a trait impl, not a patch.
# --------------------------------------------------------------------------

FILE_SYSTEM = "the file system"
NETWORK = "the network"
PROCESSES = "other processes"
ENVIRONMENT = "the process environment"

# The paths that reach outside the process, and what each one reaches.
RUST_IO_SYMBOLS = {
    "std::fs": FILE_SYSTEM,
    "std::net": NETWORK,
    "std::process": PROCESSES,
    "std::env": ENVIRONMENT,
    "reqwest": NETWORK,
    "ureq": NETWORK,
    "tokio::fs": FILE_SYSTEM,
    "tokio::net": NETWORK,
}

# Under an I/O path, but plain data: naming an exit status reaches nothing.
RUST_INERT_SYMBOLS = {"std::process::ExitCode"}

RUST_IO_CALLS = {
    "read_to_string",
    "write",
    "create",
    "open",
    "remove_file",
    "var",
    "var_os",
    "connect",
}


class RustModule:
    """One Rust source file, as facts rather than as a tree.

    `uses` and `production_source` leave out what is compiled only for tests, so
    a check that asks them about production code gets an answer about production
    code.
    """

    def __init__(self, facts, source=""):
        self.facts = facts
        self.source = source
        self.in_test_scope = facts.get("in_test_scope", False)
        self.relative = facts["path"]
        self.parts = tuple(self.relative.split("/"))
        self.package = "."
        self.parse_error = (
            f"{self.relative}: {facts['parse_error']}" if facts.get("parse_error") else None
        )
        self.crate_doc = facts.get("crate_doc", "")
        self.crate_attrs = facts.get("crate_attrs", [])
        self.uses = [use["path"] for use in facts.get("uses", []) if not use["in_test_scope"]]
        self.items = facts.get("items", [])
        self.calls = facts.get("calls", [])
        self.macros = facts.get("macros", [])
        self.tries = facts.get("tries", [])
        self.asserted_errors = facts.get("asserted_errors", [])

    @property
    def is_integration_test(self):
        """Built as its own test or benchmark target, outside the crate it uses."""
        return self.parts[0] in {"tests", "benches"}

    @property
    def is_test(self):
        """The whole file is test code: an integration test, or a module that only
        test code declares. Inline `#[cfg(test)]` items are handled per item."""
        return self.is_integration_test or self.in_test_scope

    @property
    def is_source(self):
        return self.parts[0] == "src" and not self.in_test_scope

    @property
    def production_source(self):
        """The source text with the lines of test-gated items blanked."""
        if self.in_test_scope:
            return ""
        lines = self.source.split("\n")
        for first, last in self.facts.get("test_spans", []):
            lines[first - 1 : last] = [""] * (last - first + 1)
        return "\n".join(lines)

    def label(self, record):
        return f"{self.relative}:{record.get('line', 0)}"

    def production_items(self, kind=None):
        return [
            item
            for item in self.items
            if not item["in_test_scope"]
            and not self.is_test
            and (kind is None or item["kind"] == kind)
        ]

    def test_items(self, kind=None):
        return [
            item
            for item in self.items
            if (item["in_test_scope"] or self.is_test)
            and (kind is None or item["kind"] == kind)
        ]

    def has_inline_test_module(self):
        return any(
            item["kind"] == "mod" and item["in_test_scope"] for item in self.items
        )

    def performs_io(self):
        """Does this file reach outside the process?

        `self.open()` is the file's own method, whatever its name suggests. If it
        does reach outside, its body says so.
        """
        if any(
            any(symbol in use for symbol in RUST_IO_SYMBOLS)
            for use in self.uses
            if use not in RUST_INERT_SYMBOLS
        ):
            return True
        return any(
            call["name"] in RUST_IO_CALLS
            and call["full"] != f"self.{call['name']}"
            and not call["in_test_scope"]
            for call in self.calls
        )


def collect_rust(root, binary):
    """Run the fact extractor over a workspace and wrap the result."""
    import json
    import subprocess

    completed = subprocess.run(
        [str(binary), str(root)], capture_output=True, text=True, check=False
    )
    if completed.returncode != 0:
        raise RuntimeError(f"rustfacts failed: {completed.stderr.strip()}")
    document = json.loads(completed.stdout)
    modules = []
    for facts in document["files"]:
        path = root / facts["path"]
        source = path.read_text(encoding="utf-8", errors="replace") if path.is_file() else ""
        modules.append(RustModule(facts, source))
    return modules


def rust_calls(modules, names, in_test=None):
    """Every call whose method or final path segment is one of `names`."""
    found = []
    for module in modules:
        for call in module.calls:
            if call["name"] not in names:
                continue
            if in_test is not None and call["in_test_scope"] != in_test:
                continue
            record = {"where": module.label(call), "call": call["full"]}
            if "message" in call:
                record["message"] = call["message"]
            found.append(record)
    return found


def rust_macros(modules, names, in_test=None):
    """Every macro invocation named one of `names`. Rust panics are macros."""
    found = []
    for module in modules:
        for invocation in module.macros:
            if invocation["name"] not in names:
                continue
            if in_test is not None and invocation["in_test_scope"] != in_test:
                continue
            found.append(
                {
                    "where": module.label(invocation),
                    "macro": invocation["name"],
                    "arguments": invocation["arguments"],
                }
            )
    return found


def cargo_manifest(root):
    """The parsed Cargo.toml, or an empty mapping when there is none."""
    manifest = root / "Cargo.toml"
    if not manifest.is_file():
        return {}
    try:
        return tomllib.loads(manifest.read_text(encoding="utf-8"))
    except tomllib.TOMLDecodeError:
        return {}


def workspace_members(root):
    """The folders of the crates that the workspace at `root` lists, relative to it.

    As in Cargo, `exclude` takes back what a pattern matches, and not a folder that
    `members` names in full.
    """
    workspace = cargo_manifest(root).get("workspace", {})
    excluded = [root / folder for folder in workspace.get("exclude", [])]
    return sorted(
        {
            folder.relative_to(root)
            for pattern in workspace.get("members", [])
            # `members = ["."]` is the root package, and `glob` does not take it.
            for folder in ([root / pattern] if (root / pattern).is_dir() else root.glob(pattern))
            if (folder / "Cargo.toml").is_file()
            and (
                folder == root / pattern
                or not any(folder.is_relative_to(other) for other in excluded)
            )
        }
    )


def has_own_lint_policy(root, package):
    """Does this crate, which the workspace at `root` does not list, state its lints?

    It cannot inherit the lints of a workspace it is not in. It can have its own
    `[lints]`, or be in a workspace of its own, whose lints it inherits.
    """
    lints = cargo_manifest(root / package).get("lints", {})
    if lints.get("workspace") is not True:
        return bool(lints)
    folders = [pathlib.Path(package), *pathlib.Path(package).parents]
    return any(
        cargo_manifest(root / folder).get("workspace", {}).get("lints") for folder in folders
    )


def packages_of_programs(root, modules):
    """The packages whose code runs as a program of this workspace, by directory.

    Cargo builds a program from `src/main.rs`, from `src/bin/`, and from a
    `[[bin]]`. A library of the workspace that such a package depends on, directly
    or through another one, is part of the program too.
    """
    manifests = {module.package: cargo_manifest(root / module.package) for module in modules}
    directories = {
        manifest.get("package", {}).get("name"): package
        for package, manifest in manifests.items()
    }
    found = set()
    waiting = [
        module.package
        for module in modules
        if module.parts[1:] == ("main.rs",)
        or module.parts[1:2] == ("bin",)
        or manifests[module.package].get("bin")
    ]
    while waiting:
        package = waiting.pop()
        if package in found:
            continue
        found.add(package)
        for name, detail in manifests[package].get("dependencies", {}).items():
            renamed = detail.get("package") if isinstance(detail, dict) else None
            if (renamed or name) in directories:
                waiting.append(directories[renamed or name])
    return found


def packages_using(crate, root, modules):
    """The packages that depend on this crate or name it in a `use`."""
    return {
        module.package
        for module in modules
        if crate in cargo_manifest(root / module.package).get("dependencies", {})
        or any(use.split("::")[0] == crate for use in module.uses)
    }


def baseline_public_items(config):
    """Public items the skeleton already had, so a check can score only new work.

    The runner puts the skeleton path in `check_config["baseline_root"]`. A
    scenario skeleton is deliberately stripped of the conventions under test, and
    without this a check would read that stripping as the agent's failure. Every
    scored intent should be about what the agent produced.
    """
    root = config.get("baseline_root")
    if not root:
        return set()
    root = pathlib.Path(root)
    if not root.is_dir():
        return set()
    # The extractor is located the same way the validator's own run locates
    # it (env, config, then the content-addressed cache) — a baseline must
    # never be silently skipped because a harness stopped passing a binary.
    from . import rustfacts

    try:
        modules = collect_rust(root, rustfacts.locate(config))
    except (RuntimeError, OSError):
        return set()
    return {
        f"{module.relative}::{item['name']}"
        for module in modules
        for item in module.items
        if item["visibility"] == "pub"
    }
