"""Where the values in an Elixir workspace come from, as far as the source shows it.

Each expression of the running system is one of three things:

    FIXED      written in the code: a literal, a module attribute, a comparison
    UNKNOWN    nothing here shows where it comes from
    Outside    it visibly comes from somebody else: the parameters of a request, an
               event or a channel message, decoded JSON, a file or an HTTP response

A value goes through assignments, patterns, `case`, `with`, `for`, the functions of
the standard library, and the arguments of the project's own functions. What one of
those returns is UNKNOWN, because it may well be where a value is checked. So a
value is Outside only where a reader can follow it from its source.
"""

import sys
from dataclasses import dataclass, replace

from .elixir_facts import clauses, keywords

FIXED = "fixed"
UNKNOWN = "unknown"


@dataclass(frozen=True)
class Outside:
    """A value from elsewhere, and for a map, which of its keys can be.

    `source` says where it came in. `only` are the keys that can hold a value from
    outside, or None for any key, and `without` are keys that the code has since
    given a value of its own. `is_checked` is true when a function on its way asks
    whether it is one of the values that are allowed. Whether the answer then decides
    anything is for a reader.
    """

    source: str
    only: frozenset | None = None
    without: frozenset = frozenset()
    is_checked: bool = False

    def can_set(self, key):
        return key not in self.without and (self.only is None or key in self.only)

    def or_else(self, other):
        only = None if self.only is None or other.only is None else self.only | other.only
        # What is told of the two is how the unchecked one came in.
        source = other.source if self.is_checked and not other.is_checked else self.source
        both_checked = self.is_checked and other.is_checked
        without = {
            key
            for key in self.without | other.without
            if not self.can_set(key) and not other.can_set(key)
        }
        return Outside(source, only, frozenset(without), both_checked)

    def within(self, only, without):
        return replace(self, only=only, without=without)

    def at(self, key):
        """What a map like this holds at a key, or UNKNOWN when the code set it."""
        return self.within(None, frozenset()) if self.can_set(key) else UNKNOWN


def joined(origins):
    """What a value is that can be any of these."""
    known = FIXED
    for origin in origins:
        if isinstance(origin, Outside):
            known = known.or_else(origin) if isinstance(known, Outside) else origin
        elif origin == UNKNOWN and known == FIXED:
            known = UNKNOWN
    return known


# `{callback: the parameters that a client fills in}`, by what the module uses.
CALLBACKS = {
    "Phoenix.LiveView": {
        ("handle_event", 3): (0, 1),
        ("handle_params", 3): (0, 1),
        ("mount", 3): (0,),
    },
    "Phoenix.LiveComponent": {("handle_event", 3): (0, 1)},
    "Phoenix.Channel": {("handle_in", 3): (0, 1), ("join", 3): (0, 1)},
    "Phoenix.Socket": {("connect", 2): (0,), ("connect", 3): (0,)},
}

REQUEST_FIELDS = {
    "body_params",
    "cookies",
    "params",
    "path_info",
    "path_params",
    "query_params",
    "query_string",
    "req_cookies",
    "req_headers",
    "request_path",
}

DECODERS = {
    ":json.decode",
    "JSON.decode",
    "JSON.decode!",
    "Jason.decode",
    "Jason.decode!",
    "Poison.decode",
    "Poison.decode!",
}

FILE_READS = {"File.read", "File.read!", "File.stream!", "IO.gets", "IO.read", "IO.stream"}

REQUEST_READS = {"Plug.Conn.get_req_header", "Plug.Conn.read_body"}

HTTP_CLIENTS = ("Finch.", "HTTPoison.", "Req.", "Tesla.", ":hackney.", ":httpc.")

# Paths of the application itself.
OWN_PATHS = {":code.priv_dir", "Application.app_dir", "Application.get_application"}

ANSWERS_YES_OR_NO = set("! != !== < <= == === =~ > >= and in not or".split())

# They give a value made of what they are given.
PASSES_ON = tuple(
    f"{module}."
    for module in (
        "Access Base Enum Integer Keyword Kernel List Map MapSet Path Regex Stream String Tuple "
        "URI"
    ).split()
)

PASSES_ON_BARE = set("&& ++ -- <> elem get_in hd put_in tl to_string ||".split())

LOOKUPS = set(
    "Access.fetch Access.get Keyword.fetch! Keyword.get Map.fetch Map.fetch! Map.get Map.pop "
    "get_in".split()
)

# What the function they are given returns is what they return.
BUILDS_WITH_FUNCTION = {"flat_map", "into", "map", "map_join", "new", "reduce", "then", "update"}


class Origins:
    """The origin of each argument of each call in the running system."""

    def __init__(self, workspace):
        sys.setrecursionlimit(max(sys.getrecursionlimit(), 20_000))
        self.workspace = workspace
        self.arguments = {}
        self.params = {}
        functions = [
            function
            for module in workspace.running_modules
            for function in module.functions
            if not function.is_macro
        ]
        for function in functions:
            self.params[id(function)] = entry_origins(function)
        self.waiting = functions
        while self.waiting:
            function = self.waiting.pop(0)
            self.run(function)

    def run(self, function):
        scope = {}
        for pattern, origin in zip(function.params, self.params[id(function)], strict=True):
            bind(pattern, origin, scope)
        self.module = function.module
        self.questions = self.questions_in(function)
        if function.body is not None:
            for body in keywords(function.body).values():
                self.body(body, scope)

    def questions_in(self, function):
        """`{variable: the calls that look it up in what is allowed}`

        `when column in @columns`, `Map.has_key?(allowed, column)`, or a question that
        the project has a function for: `sortable?(column)`.
        """
        questions = {}
        # `def sortable?(column)` is no question, and neither is the `when` around it.
        definition = function.node.children[0]
        heading = {id(definition), *map(id, definition.children[:1])}
        for node in function.node.walk():
            if node.kind != "call" or id(node) in heading:
                continue
            if node.value == "in" or node.base_name in {"has_key?", "member?"}:
                about = list(node.walk())
            elif node.base_name.endswith("?") and self.called_in(
                function.module, node, len(node.children)
            ):
                # `parsed?(Code.string_to_quoted(text))` asks nothing about the text itself.
                about = node.children
            else:
                continue
            for name in {asked.value for asked in about if asked.kind == "var"}:
                questions.setdefault(name, []).append(node)
        return questions

    def is_checked(self, variable):
        """Is there a question about it, other than one that this is a part of?"""
        questions = self.questions.get(variable.value)
        if not questions:
            return False
        around = {id(ancestor) for ancestor, _ in variable.ancestors()}
        return any(id(question) not in around for question in questions)

    # ---- Expressions ---------------------------------------------------------

    def body(self, node, scope):
        """A `do` block, or the clauses of a `rescue` or an `else`."""
        if node.kind in {"block", "list"} and node.children and node.children[0].kind == "clause":
            return self.clauses(node, [], scope)
        return self.value(node, scope)

    def value(self, node, scope):
        """The origin of an expression. It also records what its calls are given."""
        kind = node.kind
        if kind in {"atom", "string", "number", "attribute", "module", "capture", "other"}:
            return FIXED
        if kind == "var":
            origin = scope.get(node.value, UNKNOWN)
            if isinstance(origin, Outside) and self.is_checked(node):
                return replace(origin, is_checked=True)
            return origin
        if kind == "block":
            origin = FIXED
            for statement in node.children:
                origin = self.value(statement, scope)
            return origin
        if kind in {"map", "struct"}:
            return self.map(node, scope)
        if kind == "fn":
            return self.function(node, [], scope)
        if kind == "call":
            return self.call(node, scope)
        return joined([self.value(child, scope) for child in node.children])

    def map(self, node, scope):
        if node.children and node.children[0].is_call("|"):
            base, changes = node.children[0].children
            return self.overwritten(self.value(base, scope), changes, scope)
        return self.pairs(node.children, scope)

    def pairs(self, items, scope):
        """A map written out: only the keys with such a value can hold one."""
        keys, origins = set(), []
        for item in items:
            if item.kind != "tuple" or len(item.children) != 2:
                origins.append(self.value(item, scope))
                continue
            key, value = item.children
            origin = self.value(value, scope)
            origins += [origin, self.value(key, scope)]
            if isinstance(origin, Outside):
                keys.add(key.value if key.kind in {"atom", "string"} else None)
        origin = joined(origins)
        if isinstance(origin, Outside) and None not in keys:
            return origin.within(frozenset(keys), frozenset())
        return origin

    def overwritten(self, base, changes, scope):
        """A map after `Map.merge(base, changes)` with changes that are written out."""
        added = self.pairs(changes.children, scope)
        if not isinstance(base, Outside):
            return joined([base, added])
        given = {
            item.children[0].value
            for item in changes.children
            if item.kind == "tuple" and item.children[0].kind in {"atom", "string"}
        }
        if isinstance(added, Outside):
            given -= added.only or given
        return base.within(base.only, base.without | given)

    def function(self, node, given, scope):
        """What an `fn` returns when it gets these."""
        inner = dict(scope)
        if node.value == "&":
            inner.update({f"&{index}": origin for index, origin in enumerate(given, 1)})
            return self.value(node.children[0], inner)
        return self.clauses(node, given, scope)

    def clauses(self, node, given, scope):
        origins = []
        for patterns, guard, body in clauses(node):
            inner = dict(scope)
            for index, pattern in enumerate(patterns):
                bind(pattern, given[index] if index < len(given) else UNKNOWN, inner)
            if guard is not None:
                self.value(guard, inner)
            origins.append(self.value(body, inner))
        return joined(origins)

    # ---- Calls ---------------------------------------------------------------

    def call(self, node, scope):
        name = self.module.full_name(node)
        if name == "quote":
            return UNKNOWN
        form = getattr(self, f"form_{name}", None) if name.isalpha() else None
        if form is not None:
            return form(node, scope)
        if name == "=":
            origin = self.value(node.children[1], scope)
            bind(node.children[0], origin, scope)
            return origin
        given = [
            UNKNOWN if child.kind == "fn" else self.value(child, scope) for child in node.children
        ]
        returned = self.functions_given(node, name, given, scope)
        self.record(node, given)
        self.hand_over(node, given)
        return self.result(node, name, given, returned, scope)

    def functions_given(self, node, name, given, scope):
        """Run the functions among the arguments with what the call hands them."""
        # `Enum.reduce(items, start, fn item, so_far -> .. end)`
        handed = given[:2] if name.endswith("reduce") else given[:1]
        passes_on = name.startswith(PASSES_ON) or name in {"then", "tap"}
        returned = []
        for child in node.children:
            if child.kind == "fn":
                returned.append(self.function(child, handed if passes_on else [], scope))
            elif child.kind == "capture" and passes_on:
                self.record(child, handed)
                self.hand_over(child, handed)
                returned.append(joined(handed))
        return returned

    def record(self, node, given):
        before = self.arguments.get(id(node))
        if before and len(before) == len(given):
            given = [joined(pair) for pair in zip(before, given, strict=True)]
        self.arguments[id(node)] = given

    def hand_over(self, node, given):
        """Give the project's function that this calls what it is called with."""
        if not any(isinstance(origin, Outside) for origin in given):
            return
        for function in self.called(node, len(given)):
            before = self.params[id(function)]
            after = [
                joined([old, new]) if isinstance(new, Outside) else old
                for old, new in zip(before, given + [UNKNOWN] * len(before), strict=False)
            ]
            if after != before:
                self.params[id(function)] = after
                if function not in self.waiting:
                    self.waiting.append(function)

    def called(self, node, count):
        return self.called_in(self.module, node, count)

    def called_in(self, module, node, count):
        """The project's functions that a call in this module can mean."""
        holder, _, name = module.full_name(node).rpartition(".")
        owners = [self.workspace.by_name.get(holder)] if holder else [module]
        if not holder and name not in module.function_names:
            owners = [self.workspace.by_name.get(other) for other in sorted(module.imports)]
        return [
            function
            for owner in owners
            if owner
            for function in owner.function(name)
            if id(function) in self.params and takes(function, count)
        ]

    def result(self, node, name, given, returned, scope):
        last = node.base_name
        if name in ANSWERS_YES_OR_NO or last.endswith("?") or name in OWN_PATHS:
            return FIXED
        if name.startswith("."):
            return self.field(node, last, given)
        source = read_from_outside(self.module, node, name, given)
        if source:
            return Outside(f"{source} at {self.module.where(node)}")
        if name in LOOKUPS and len(node.children) > 1:
            return joined([at_key(given[0], node.children[1]), *given[2:]])
        if name in {"Map.merge", "Map.put", "Map.put_new"} and isinstance(given[0], Outside):
            return self.changed_map(node, name, given, scope)
        if name in {"Map.drop", "Map.take"} and isinstance(given[0], Outside):
            return restricted(self.module, given[0], name, node.children[1])
        if name.startswith(PASSES_ON) or name in PASSES_ON_BARE or name == "then":
            if returned and last in BUILDS_WITH_FUNCTION:
                return joined([*returned, *given[1:-1]])
            return joined(given[:1] if returned else given)
        return UNKNOWN

    def field(self, node, name, given):
        receiver = node.children[0]
        if name in REQUEST_FIELDS and receiver.kind == "var" and receiver.value == "conn":
            return Outside(f"conn.{name} at {self.module.where(node)}")
        if len(node.children) > 1:
            return UNKNOWN
        origin = given[0]
        if isinstance(origin, Outside):
            return origin.at(name)
        return origin

    def changed_map(self, node, name, given, scope):
        base = given[0]
        if name == "Map.merge":
            changes = node.children[1]
            if changes.kind == "map" and not isinstance(given[1], Outside):
                return self.overwritten(base, changes, scope)
            return joined(given)
        key = node.children[1]
        if name == "Map.put" and key.kind in {"atom", "string"}:
            if isinstance(given[2], Outside):
                return base.within(base.only, base.without - {key.value})
            return base.within(base.only, base.without | {key.value})
        return joined([base, given[2]])

    # ---- Special forms -------------------------------------------------------

    def form_case(self, node, scope):
        subject = self.value(node.children[0], scope)
        return self.clauses(node.options().get("do") or node, [subject], scope)

    def form_cond(self, node, scope):
        origins = []
        for conditions, _, body in clauses(node.options().get("do") or node):
            inner = dict(scope)
            for condition in conditions:
                self.value(condition, inner)
            origins.append(self.value(body, inner))
        return joined(origins)

    def form_if(self, node, scope):
        inner = dict(scope)
        self.value(node.children[0], inner)
        return joined([self.value(body, dict(inner)) for body in node.options().values()])

    form_unless = form_if

    def form_with(self, node, scope):
        inner = dict(scope)
        for step in node.arguments():
            self.step(step, inner)
        blocks = node.options()
        origins = [self.value(blocks["do"], inner)] if "do" in blocks else []
        if "else" in blocks:
            origins.append(self.clauses(blocks["else"], [], scope))
        return joined(origins)

    def form_for(self, node, scope):
        inner = dict(scope)
        for step in node.arguments():
            if not keywords(step):
                self.step(step, inner)
        body = node.options().get("do")
        return self.body(body, inner) if body else UNKNOWN

    def step(self, node, scope):
        """`pattern <- value` in a `with` or a `for`."""
        if node.is_call("<-") and len(node.children) == 2:
            pattern, value = node.children
            bind(pattern, self.value(value, scope), scope)
        else:
            self.value(node, scope)

    def form_try(self, node, scope):
        return joined([self.body(body, dict(scope)) for body in node.options().values()])

    def form_receive(self, node, scope):
        for body in node.options().values():
            self.body(body, dict(scope))
        return UNKNOWN


# --------------------------------------------------------------------------
# Patterns and sources
# --------------------------------------------------------------------------


def bind(pattern, origin, scope, is_request=False):
    """Give the variables of a pattern what the value they match is."""
    if pattern.kind == "var":
        scope[pattern.value] = origin
    elif pattern.is_call("when"):
        bind(pattern.children[0], origin, scope)
    elif pattern.is_call("="):
        # `"name" = field` leaves one value for the variable.
        exact = any(side.kind in {"atom", "number", "string"} for side in pattern.children)
        # `%{params: params} = conn`
        is_request = any(side.kind == "var" and side.value == "conn" for side in pattern.children)
        for side in pattern.children:
            bind(side, FIXED if exact else origin, scope, is_request)
    elif pattern.is_call("^"):
        return
    elif pattern.is_call("\\\\", "::"):
        bind(pattern.children[0], origin, scope)
    elif pattern.kind in {"map", "struct"}:
        is_request = is_request or pattern.value == "Plug.Conn"
        for item in pattern.children:
            if item.kind != "tuple" or len(item.children) != 2:
                continue
            key, value = item.children
            if is_request and key.value in REQUEST_FIELDS:
                bind(value, Outside(f"the {key.value} of a request, line {key.line}"), scope)
            else:
                bind(value, at_key(origin, key), scope)
    else:
        for part in pattern.children:
            bind(part, origin, scope)


def at_key(origin, key):
    """What a map of this origin holds at a key."""
    if not isinstance(origin, Outside):
        return origin
    if key.kind in {"atom", "string"}:
        return origin.at(key.value)
    return origin.within(None, frozenset())


def restricted(module, origin, name, keys):
    """A map after `Map.take(map, ~w(name email))` or `Map.drop`."""
    named = key_names(module, keys)
    if named is None:
        return origin if name == "Map.drop" else UNKNOWN
    if name == "Map.drop":
        return origin.within(origin.only, origin.without | named)
    return origin.within(frozenset(key for key in named if origin.can_set(key)), frozenset())


def key_names(module, node):
    """The names in a list of atoms or strings, read through module attributes.

    None when some of the list is made in a way that cannot be read here.
    """
    if node is None:
        return None
    if node.kind == "attribute":
        return key_names(module, module.attributes.get(node.value))
    if node.kind == "list":
        names = set()
        for item in node.children:
            if item.kind in {"atom", "string"}:
                names.add(item.value)
            elif item.is_call("|"):
                first, rest = item.children
                others = key_names(module, rest)
                if first.kind not in {"atom", "string"} or others is None:
                    return None
                names |= {first.value} | others
            else:
                return None
        return frozenset(names)
    if node.is_call("++", "--"):
        left, right = (key_names(module, side) for side in node.children)
        if left is None or right is None:
            return None
        return left | right if node.value == "++" else left - right
    if node.is_call("Enum.concat") and len(node.children) == 2:
        sides = [key_names(module, side) for side in node.children]
        return None if None in sides else sides[0] | sides[1]
    return None


def takes(function, count):
    """Can this clause be called with so many arguments?"""
    optional = sum(param.is_call("\\\\") for param in function.params)
    return len(function.params) - optional <= count <= len(function.params)


def entry_origins(function):
    """What the parameters of a function hold when a framework calls it."""
    module, count = function.module, len(function.params)
    origins = [UNKNOWN] * count
    if function.kind != "def":
        return origins
    for used, callbacks in CALLBACKS.items():
        for index in callbacks.get((function.name, count), ()) if module.uses(used) else ():
            source = f"the parameters of {function.name} at {module.where(function.node)}"
            origins[index] = Outside(source)
    if module.uses("Phoenix.Controller") and count == 2 and names_the_request(function.params[0]):
        source = f"the parameters of the request at {module.where(function.node)}"
        origins[1] = Outside(source)
    return origins


def names_the_request(param):
    return any(
        (node.kind == "var" and node.value.lstrip("_") == "conn") or node.value == "Plug.Conn"
        for node in param.walk()
    )


def read_from_outside(module, node, name, given):
    """What this call reads that somebody else wrote, or None."""
    if name in DECODERS:
        return None if given[:1] == [FIXED] else "decoded JSON"
    if name in FILE_READS:
        return None if given[:1] == [FIXED] else "a file"
    if module.names(node, REQUEST_READS):
        return "the request"
    if name.startswith(HTTP_CLIENTS):
        return "an HTTP response"
    return None
