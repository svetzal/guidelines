"""What the Rust test code of a workspace does: predicates over `rustfacts`.

The checks on tests look for faults a reader would agree with. So where the facts
leave a doubt, these predicates answer the way that gives no finding: a helper is
matched by name, and a name that could be an assertion is one.
"""

import re

from .predicates import (
    FILE_SYSTEM,
    NETWORK,
    PROCESSES,
    RUST_IO_CALLS,
    RUST_IO_SYMBOLS,
)

ASSERTION_NAME = re.compile(r"(^|_)assert")

# These fail the test when the result is not the one they need.
UNWRAPS = {"unwrap", "expect", "unwrap_err", "expect_err"}

PANIC_MACROS = {"panic", "unreachable", "todo", "unimplemented"}

# A macro that is not defined in the workspace could assert, unless it is one of these.
SILENT_MACROS = set(
    "cfg column compile_error concat dbg debug env eprint eprintln error event file format "
    "format_args include include_bytes include_str info json line matches module_path "
    "option_env print println quote smallvec span stringify thread_local trace vec warn "
    "write writeln".split()
)

# A name that says its function checks something. It decides only where the function
# cannot be read: `trybuild::TestCases` runs its cases when it goes out of scope, and
# the `get_by_label` of a user interface harness panics when the widget is missing.
CHECKS_BY_NAME = re.compile(
    r"(^(check|verify|expect|ensure|must|should|compile_fail|get_by|get_all_by|snapshot)(_|$)|[Tt]est)"
)

# `#[should_panic(expected = "..")]` and `#[should_panic = ".."]`.
EXPECTED_PANIC = re.compile(r"\bshould_panic\s*(\(\s*expected\s*)?=")

# In the signature of a function with an empty body, a bound on what it takes.
BOUND = re.compile(r"< [^>]*\w :|\bwhere\b|\bimpl\b")

TEST_ATTRIBUTE = re.compile(r"^(\w+ :: )*(test|rstest)\b")

IGNORED = re.compile(r"^ignore\b")

STRING_OR_COMMENT = re.compile(r'b?r(#*)".*?"\1|"(?:\\.|[^"\\])*"|//[^\n]*|/\*.*?\*/', re.DOTALL)

WORD = re.compile(r"\w+")


def words_in(code):
    """Every name and keyword in Rust source, outside its strings and comments."""
    return set(WORD.findall(STRING_OR_COMMENT.sub(" ", code)))


def words_after_name(code, name):
    """`words_in` a function, without the mention of its name that declares it."""
    return words_in(re.sub(rf"\bfn\s+{name}\b", "fn", code, count=1))


def enclosing_path(path):
    return path.rpartition("::")[0]


class RustFunction:
    """One function, with what its own body contains."""

    def __init__(self, module, item, implementation):
        self.module = module
        self.path = item["path"]
        self.name = item["name"]
        self.line = item["line"]
        self.attributes = item.get("attrs", [])
        self.return_type = item.get("return_type")
        self.tail = item.get("tail")
        # The `impl` block that holds it, when there is one.
        self.implementation = implementation
        self.calls = [call for call in module.calls if call["in_item"] == self.path]
        self.macros = [macro for macro in module.macros if macro["in_item"] == self.path]
        self.tries = [found for found in module.tries if found["in_item"] == self.path]
        self.empty_signature = item.get("empty_signature")
        lines = module.source.split("\n")[item["line"] - 1 : item["end_line"]]
        self.words = words_after_name("\n".join(lines), self.name)

    @property
    def is_test(self):
        return any(TEST_ATTRIBUTE.match(attribute) for attribute in self.attributes)

    @property
    def is_ignored(self):
        return any(IGNORED.match(attribute) for attribute in self.attributes)

    @property
    def has_paused_clock(self):
        """Tokio's clock stands still here, so its sleeps take no time."""
        return any("start_paused = true" in attribute for attribute in self.attributes)

    @property
    def should_panic(self):
        """Also true for `#[cfg_attr(debug_assertions, should_panic)]`."""
        return any("should_panic" in attribute for attribute in self.attributes)

    @property
    def says_which_panic(self):
        return any(map(EXPECTED_PANIC.search, self.attributes))

    @property
    def implemented_type(self):
        return base_type(self.implementation["impl_type"]) if self.implementation else None

    @property
    def implements_trait(self):
        return bool(self.implementation and self.implementation.get("impl_trait"))

    def names_an_assertion(self):
        """Does it hold an assertion, or a panic written as an expectation?"""
        return any(ASSERTION_NAME.search(call["name"]) for call in self.calls) or any(
            ASSERTION_NAME.search(macro["name"]) or macro["name"] in PANIC_MACROS
            for macro in self.macros
        )

    def fails_by_itself(self):
        """Can something in its own body make the test fail?"""
        return bool(
            self.names_an_assertion()
            or self.asks_the_compiler()
            or self.tries
            or self.should_panic
            # `#[test_case(1 => 2)]` states the outcome in the attribute.
            or any("=>" in attribute for attribute in self.attributes)
            or any(call["name"] in UNWRAPS for call in self.calls)
            or any(could_assert(macro["arguments"]) for macro in self.macros)
            or self.returns_an_outcome()
        )

    def asks_the_compiler(self):
        """`fn is_send<T: Send>() {}`: a call that compiles is the assertion."""
        return bool(self.empty_signature and BOUND.search(self.empty_signature))

    def returns_an_outcome(self):
        """A test that returns an error fails, so `fn t() -> Result<..> { run() }`
        asserts. One that ends in `Ok(..)` and never makes an `Err` does not."""
        if not self.is_test or self.return_type in (None, "()"):
            return False
        ends_well = self.tail is not None and self.tail.startswith("Ok (")
        return not ends_well or any(call["name"] == "Err" for call in self.calls)


def could_assert(tokens):
    """Could these macro arguments hold an assertion? They need not be Rust."""
    return any(
        word in UNWRAPS or word in PANIC_MACROS or ASSERTION_NAME.search(word)
        for word in words_in(tokens)
    )


def base_type(name):
    """`Fake` for `& mut doubles :: Fake < 'a >`."""
    words = re.findall(r"\w+", re.sub(r"<.*", "", name).replace("mut ", "").replace("dyn ", ""))
    return words[-1] if words else name


def crate_of(module):
    """The directory of the crate a module belongs to."""
    return module.relative.removesuffix("/".join(module.parts))


def test_functions(modules):
    """Every function in test code: the tests, and what helps them."""
    return rust_functions(modules, in_test=True)


def rust_functions(modules, in_test):
    """Every function in test code, or every function outside it."""
    found = []
    for module in modules:
        implementations = {item["path"]: item for item in module.items if item["kind"] == "impl"}
        for item in module.items:
            if item["kind"] != "fn" or (item["in_test_scope"] or module.is_test) != in_test:
                continue
            holder = implementations.get(enclosing_path(item["path"]))
            found.append(RustFunction(module, item, holder))
    return found


def asserting_functions(modules):
    """The functions in test code that can fail a test, directly or through others.

    A function reaches another of the same crate by name: a free function or a macro
    when its name appears, a method when a call has its name and, for `Type::method`,
    its type. A double whose trait method asserts or panics counts for every function
    that names the double, because the code under test is what calls it.
    """
    functions = test_functions(modules)
    unseen = UnseenChecks(modules)
    asserting = {
        id(function)
        for function in functions
        if function.fails_by_itself() or unseen.used_by(function)
    }
    helpers = [function for function in functions if not function.is_test]
    changed = True
    while changed:
        reach = AssertingNames(modules, [h for h in helpers if id(h) in asserting])
        added = {
            id(function)
            for function in functions
            if id(function) not in asserting and reach.used_by(function)
        }
        asserting |= added
        changed = bool(added)
    return [function for function in functions if id(function) in asserting]


class UnseenChecks:
    """Checks a test can use that are not in the test code of its crate.

    What another package defines cannot be read, so a macro counts, and a function
    counts when its name says that it checks. A function of the workspace outside
    test code counts when it asserts, and either its name says that it checks or it
    is in a different crate, as the helpers of a test support crate are.
    """

    def __init__(self, modules):
        self.defined = {item["name"] for module in modules for item in module.items}
        self.defined_macros = {
            macro["defines"]
            for module in modules
            for macro in module.macros
            if macro.get("defines")
        }
        self.outside_tests = {
            (crate_of(function.module), function.name)
            for function in rust_functions(modules, in_test=False)
            if function.names_an_assertion()
        }

    def used_by(self, function):
        crate = crate_of(function.module)
        return any(self.macro_checks(macro["name"]) for macro in function.macros) or any(
            self.call_checks(call, crate) for call in function.calls
        )

    def macro_checks(self, name):
        known = name in SILENT_MACROS or name in self.defined_macros
        return bool(CHECKS_BY_NAME.search(name)) or not known

    def call_checks(self, call, crate):
        name = call["name"]
        if name not in self.defined:
            return bool(CHECKS_BY_NAME.search(called_path(call)))
        return any(
            name == outside and (home != crate or CHECKS_BY_NAME.search(name))
            for home, outside in self.outside_tests
        )


def called_path(call):
    """The path of a function call, or only the name of a method call."""
    return call["name"] if is_method_call(call) else without_generics(call["full"])


class AssertingNames:
    """The names, crate by crate, that lead to an assertion."""

    def __init__(self, modules, helpers):
        self.words = set()
        self.methods = set()
        self.typed_methods = set()
        for helper in helpers:
            crate = crate_of(helper.module)
            if not helper.implementation:
                self.words.add((crate, helper.name))
                continue
            self.methods.add((crate, helper.name))
            self.typed_methods.add((crate, helper.implemented_type, helper.name))
            if helper.implements_trait and helper.names_an_assertion():
                self.words.add((crate, helper.implemented_type))
        definitions = [
            (crate_of(module), macro["defines"], macro["arguments"])
            for module in modules
            for macro in module.macros
            if macro.get("defines")
        ]
        for _ in definitions:
            before = len(self.words)
            for crate, name, body in definitions:
                uses_one = any((crate, word) in self.words for word in words_in(body))
                if could_assert(body) or uses_one:
                    self.words.add((crate, name))
            if len(self.words) == before:
                break

    def used_by(self, function):
        crate = crate_of(function.module)
        return any((crate, word) in self.words for word in function.words) or any(
            self.reached(crate, call, function) for call in function.calls
        )

    def reached(self, crate, call, function):
        name = call["name"]
        if is_method_call(call):
            return (crate, name) in self.methods
        holder = base_type(enclosing_path(without_generics(call["full"])))
        if holder == "Self":
            holder = function.implemented_type
        return (crate, holder, name) in self.typed_methods


# Reading a command back, and starting it.
COMMAND_READS = {"get_args", "get_current_dir", "get_envs", "get_program"}
COMMAND_STARTS = {"exec", "output", "spawn", "status"}


def only_builds_commands(function):
    """Does it look at a `Command` it made, and never start one?"""
    called = {call["name"] for call in function.calls}
    return bool(called & COMMAND_READS) and not called & COMMAND_STARTS


def is_method_call(call):
    return call["full"].endswith("." + call["name"])


def without_generics(path):
    """`Vec::new` for `Vec::<Option<u8>>::new`."""
    while "<" in path:
        shorter = re.sub(r"(::)?<[^<>]*>", "", path)
        if shorter == path:
            break
        path = shorter
    return path


# --------------------------------------------------------------------------
# What a test reaches outside its own process
# --------------------------------------------------------------------------

CLOCK = "the clock"
SLEEP = "sleep"
RANDOMNESS = "randomness"

# Reached by tests in ways production code seldom uses.
REACHED_BY_TEST_TOOLS = {
    "tempfile": FILE_SYSTEM,
    "assert_fs": FILE_SYSTEM,
    "std::os::unix::fs": FILE_SYSTEM,
    "std::os::unix::net": NETWORK,
    "tokio::process": PROCESSES,
    "assert_cmd": PROCESSES,
}

# Under those paths, but plain values: an address, a status, a mode, a path name.
PLAIN_VALUES = re.compile(
    r"^(std::(os::unix::)?net::(Ip|Ipv4|Ipv6|Socket)\w*Addr\w*"
    r"|std::process::(ExitCode|ExitStatus|Stdio|id)"
    r"|std::(fs|os::unix::fs)::Permissions\w*"
    r"|std::env::(temp_dir|join_paths|split_paths)"
    r"|(reqwest|ureq)::(\w+::)*(Url|StatusCode|Method|Header\w*))\b"
)

REACHED_BY_CALL = [
    (
        re.compile(
            r"^(std|tokio|chrono|time|jiff)::(\w+::)*"
            r"(Instant|SystemTime|Utc|Local|OffsetDateTime|Timestamp|Zoned)::now\w*$"
        ),
        CLOCK,
    ),
    (re.compile(r"^(std::thread::sleep\w*|tokio::time::(sleep\w*|interval\w*))$"), SLEEP),
    (
        re.compile(
            r"^(rand::(\w+::)*(random\w*|rng|thread_rng|from_entropy|from_os_rng)"
            r"|(fastrand|getrandom)::.*"
            r"|uuid::Uuid::(new_v4|now_v\d)"
            r"|ulid::Ulid::new)$"
        ),
        RANDOMNESS,
    ),
]


def what_a_path_reaches(path):
    """The label of what calling this full path reaches, or None."""
    if PLAIN_VALUES.match(path) or path.rpartition("::")[2][:1].isupper():
        return None  # A value, or the constructor of one: `VarError::NotUnicode(..)`.
    for pattern, label in REACHED_BY_CALL:
        if pattern.match(path):
            return label
    for root, label in (RUST_IO_SYMBOLS | REACHED_BY_TEST_TOOLS).items():
        if path.startswith(root + "::"):
            return label
    return None


class Names:
    """Full paths for the names a file uses, read from its imports.

    `use super::*` brings in what the file that declares this one imports, so a
    `tests.rs` is read with the imports of its parent.
    """

    def __init__(self, modules):
        self.modules = {module.relative: module for module in modules}
        self.declared_by = {
            item["module_file"]: module.relative
            for module in modules
            for item in module.items
            if item.get("module_file")
        }

    def imports(self, module):
        """`(names, glob prefixes)`, the file's own names before its parent's."""
        names, globs = {}, []
        seen = set()
        while module and module.relative not in seen:
            seen.add(module.relative)
            uses = module.facts.get("uses", [])
            for use in uses:
                if use["name"] == "*":
                    globs.append(use["path"].removesuffix("*"))
                else:
                    names.setdefault(use["name"], use["path"])
            if not any(use["path"] == "super::*" for use in uses):
                break
            module = self.modules.get(self.declared_by.get(module.relative))
        return names, globs

    def reached(self, module, call):
        """What a call reaches, when its path says so. A method call never does:
        nothing says whether `files.write(..)` is a disk or a fake."""
        if is_method_call(call):
            return None
        names, globs = self.imports(module)
        path = without_generics(call["full"]).removeprefix("::")
        first, separator, rest = path.partition("::")
        if first in names:
            return what_a_path_reaches(names[first] + separator + rest)
        if separator:
            candidates = [path] + [prefix + path for prefix in globs]
        else:
            # A bare name under a glob import could be any function in scope.
            candidates = [prefix + path for prefix in globs if path in RUST_IO_CALLS | {"sleep"}]
        return next(filter(None, map(what_a_path_reaches, candidates)), None)

    def implementation_of(self, module):
        """The nearest file above a test file that is not test code itself."""
        while module and module.in_test_scope:
            module = self.modules.get(self.declared_by.get(module.relative))
        return module
