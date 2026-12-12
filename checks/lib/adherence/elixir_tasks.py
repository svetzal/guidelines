"""Work that an Elixir workspace starts beside its own, and what keeps hold of it."""

from .elixir_facts import DEFINITIONS
from .elixir_tests import is_statement, names_an_assertion, uses

# Nothing hears of it when one of these fails, and nothing stops it.
DETACHED = {":erlang.spawn", "Node.spawn", "Task.start", "spawn"}

# Their failure reaches the process that started them.
LINKED = {":erlang.spawn_link", "Node.spawn_link", "Task.start_link", "spawn_link"}

WATCHED = {":erlang.spawn_monitor", "spawn_monitor"}

AWAITED = {"Task.async"}

SUPERVISED = {
    "Task.Supervisor.async",
    "Task.Supervisor.async_nolink",
    "Task.Supervisor.start_child",
}

# `{call: the argument that is its time limit, or None for the option timeout}`
WAITS = {
    "Task.Supervisor.async_stream": None,
    "Task.Supervisor.async_stream_nolink": None,
    "Task.async_stream": None,
    "Task.await": 1,
    "Task.await_many": 1,
    "Task.shutdown": 1,
    "Task.yield": 1,
    "Task.yield_many": 1,
}

ALL = DETACHED | LINKED | WATCHED | AWAITED | SUPERVISED | set(WAITS)

# Watching a process by hand: then somebody hears of its end.
WATCHES = {":erlang.link", ":erlang.monitor", "Process.link", "Process.monitor"}


class TaskUse:
    """Where the running system starts work of its own, and the faults in that.

    `detached`        nothing notices when it fails, or ends it with the system
    `never_awaited`   `Task.async` whose task the code drops, so its answer and its
                      time limit are nobody's
    `endless_waits`   a wait for a task with `:infinity` as its limit
    `unseen_asserts`  in a test, an assertion in a process that the test does not hear of
    `linked_by_hand`  no fault: the failure reaches the process that started the work
    """

    def __init__(self, workspace):
        self.started = self.waits = 0
        self.detached, self.never_awaited, self.endless_waits = [], [], []
        self.unseen_asserts, self.linked_by_hand = [], []
        for module, node, name in task_calls(workspace.running_modules):
            self.started += name not in WAITS or WAITS[name] is None
            self.waits += name in WAITS
            entry = {"where": module.where(node), "call": node.value}
            if name in DETACHED and not is_watched(module, node):
                self.detached.append(entry)
            elif name in LINKED and not starts_the_module(node):
                self.linked_by_hand.append(entry)
            elif name in AWAITED and is_dropped(node) and not takes_task_messages(module):
                self.never_awaited.append(entry)
            elif name in WAITS and waits_for_ever(module, node, WAITS[name]):
                self.endless_waits.append(entry)
        for module, node, name in task_calls(workspace.test_modules):
            if name in DETACHED and not is_watched(module, node):
                if any(map(names_an_assertion, node.walk())):
                    entry = {"where": module.where(node), "call": node.value}
                    self.unseen_asserts.append(entry)


def task_calls(modules):
    for module in modules:
        for node in module.walk():
            if node.kind != "call" or node.inside("quote"):
                continue
            name = module.names(node, ALL)
            if name is None and node.value in ALL and node.value not in module.function_names:
                name = node.value  # `spawn` needs no import.
            if name:
                yield module, node, name


def is_watched(module, node):
    """Does the function that starts it also monitor or link a process?"""
    holder = next(
        (above for above, _ in node.ancestors() if above.is_call(*DEFINITIONS, "test")), None
    )
    return holder is not None and any(module.names(inner, WATCHES) for inner in holder.walk())


def starts_the_module(node):
    """`def start_link(_), do: Task.start_link(&run/0)`: a supervisor calls this."""
    definitions = [above for above, _ in node.ancestors() if above.is_call("def")]
    return any(
        head.value == "start_link" for above in definitions for head in above.children[0].walk()
    )


def is_dropped(node):
    """Does nothing get the task: no variable that is read, no caller, no list?"""
    holder = node.parent
    if holder.is_call("=") and holder.children[1] is node:
        pattern = holder.children[0]
        if pattern.kind != "var":
            return False
        scope = next((above for above, _ in node.ancestors() if above.is_call(*DEFINITIONS)), None)
        unread = pattern.value.startswith("_") or (
            scope is not None and uses(scope, pattern.value) < 2
        )
        return unread and not is_last(holder)
    if holder.kind in {"clause", "fn"}:
        # `Enum.each` drops what its function returns.
        function = holder if holder.kind == "fn" else holder.parent
        return function.kind == "fn" and function.parent.is_call("Enum.each")
    return is_statement(node) and not is_last(node)


def is_last(node):
    """Is it the value of the body it is in?"""
    return node.parent.kind != "block" or node.parent.children[-1] is node


def takes_task_messages(module):
    """Does it receive the answer itself, with `handle_info({ref, answer}, state)`?"""
    return any(
        function.params and function.params[0].kind == "tuple"
        for function in module.function("handle_info")
    ) or any(node.is_call("receive") for node in module.walk())


def waits_for_ever(module, node, position):
    if position is None:
        limit = node.options().get("timeout")
    else:
        limit = node.children[position] if len(node.children) > position else None
        options = node.options()
        limit = options.get("timeout") or options.get("limit") or limit
    if limit is not None and limit.kind == "attribute":
        limit = module.attributes.get(limit.value)
    return limit is not None and limit.is_atom("infinity")
