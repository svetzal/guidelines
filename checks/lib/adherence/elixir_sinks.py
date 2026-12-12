"""Calls that must not be given what somebody else wrote: they run it or keep it."""

from .elixir_facts import DEFINITIONS
from .elixir_origins import UNKNOWN, Origins, Outside

# `{call: the argument that holds the code}`
EVALUATIONS = {
    ":compile.forms": 0,
    ":erl_eval.expr": 0,
    ":erl_eval.exprs": 0,
    "Code.compile_file": 0,
    "Code.compile_quoted": 0,
    "Code.compile_string": 0,
    "Code.eval_file": 0,
    "Code.eval_quoted": 0,
    "Code.eval_quoted_with_env": 0,
    "Code.eval_string": 0,
    "Code.load_file": 0,
    "Code.require_file": 0,
    "EEx.eval_file": 0,
    "EEx.eval_string": 0,
    "Module.create": 1,
    "Module.eval_quoted": 1,
}

# `{call: the argument that holds the names}`. Interpolation in an atom, `:"a_#{b}"`,
# is a call of `:erlang.binary_to_atom`.
ATOM_MAKERS = {
    ":erlang.binary_to_atom": 0,
    ":erlang.list_to_atom": 0,
    ":xmerl_scan.string": 0,
    "List.to_atom": 0,
    "Module.concat": None,
    "String.to_atom": 0,
}

# These make an atom of every key of a document when their options ask for it.
DECODES_WITH_KEYS = {"Jason.decode", "Jason.decode!", "Poison.decode", "Poison.decode!"}

# These make an atom of every name in source code unless their options say otherwise.
PARSERS = {"Code.string_to_quoted", "Code.string_to_quoted!"}

PARSER_LIMITS = {"existing_atoms_only", "static_atoms_encoder"}


class Sinks:
    """The calls of one kind in a workspace, by where their argument comes from.

    `outside`       it visibly comes from outside
    `checked`       it does, and a function on its way looks it up in what is allowed
    `unknown`       the code does not show where it comes from
    `fixed`         how many have an argument that is written in the code
    `compile_time`  in a module body or a macro: it runs when the project is built, on
                    what the project itself holds
    `in_tools`      in a mix task or a script, which a person runs on their own input
    """

    def __init__(self, workspace, taken):
        self.outside, self.checked, self.unknown = [], [], []
        self.compile_time, self.in_tools = [], []
        self.fixed = 0
        calls = [
            (module, node, argument)
            for module in workspace.modules
            if not module.file.is_test_code
            for node in module.walk()
            if node.kind in {"call", "capture"}
            for argument in [taken(module, node)]
            if argument is not False
        ]
        running = {id(module) for module in workspace.running_modules}
        origins = Origins(workspace) if calls else None
        for module, node, argument in calls:
            entry = {"where": module.where(node), "call": node.value}
            definition = enclosing_definition(node)
            quoted = node.inside("quote")
            if id(module) not in running:
                self.in_tools.append(entry)
            elif not quoted and (definition is None or definition.value.startswith("defmacro")):
                self.compile_time.append(entry)
            else:
                given = [] if quoted else origins.arguments.get(id(node), [])
                self.sort(entry, given, argument)

    def sort(self, entry, given, argument):
        if argument is not None:
            given = given[argument : argument + 1]
        from_outside = [origin for origin in given if isinstance(origin, Outside)]
        outside = min(from_outside, key=lambda origin: origin.is_checked, default=None)
        if outside:
            group = self.checked if outside.is_checked else self.outside
            group.append(entry | {"from": outside.source})
        elif UNKNOWN in given or not given:
            self.unknown.append(entry)
        else:
            self.fixed += 1


def enclosing_definition(node):
    return next(
        (ancestor for ancestor, _ in node.ancestors() if ancestor.is_call(*DEFINITIONS)), None
    )


def evaluation(module, node):
    """Which argument of this call is run as code, or False when it runs none."""
    return EVALUATIONS.get(module.names(node, EVALUATIONS), False)


def atom_maker(module, node):
    """Which argument of this call becomes atoms, or False when none does."""
    name = module.names(node, ATOM_MAKERS.keys() | DECODES_WITH_KEYS | PARSERS)
    if name in ATOM_MAKERS:
        return ATOM_MAKERS[name]
    options = node.options()
    if name in DECODES_WITH_KEYS and "keys" in options:
        return 0 if makes_atoms(options["keys"]) else False
    if name in PARSERS and not PARSER_LIMITS & options.keys():
        return 0
    return False


def makes_atoms(keys):
    return keys.is_atom("atoms") or (keys.kind == "capture" and keys.value == "String.to_atom")
