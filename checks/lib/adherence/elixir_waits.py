"""How the tests of an Elixir workspace wait for other processes."""

import re

from .elixir_facts import TEST_MACROS
from .elixir_tests import Outcomes

SLEEPS = {":timer.sleep", "Process.sleep"}

# Functions that run the function they are given at once, so that a sleep in it is a
# sleep of the test. Any other `fn` is code that something else runs, such as a stub.
RUNS_AT_ONCE = re.compile(
    r"^((Enum|Stream)\.\w+[!?]?|(ExUnit\.\w+\.)?(capture_io|capture_log|with_io|with_log)"
    r"|assert_raise|catch_(error|exit|throw)|on_exit|then|tap|\.\(\))$"
)

# What a loop asks when it waits for a process to start or to end. A monitor or a
# reply says the same without asking again.
PROCESS_STATE = {
    "DynamicSupervisor.count_children",
    "DynamicSupervisor.which_children",
    "GenServer.whereis",
    "Process.alive?",
    "Process.info",
    "Process.whereis",
    "Registry.lookup",
    "Registry.whereis_name",
    "Supervisor.count_children",
    "Supervisor.which_children",
}

PROCESS_WORK = re.compile(
    r"^((Agent|DynamicSupervisor|GenServer|Process|Registry|Supervisor|Task)\.\w+[!?]?"
    r"|Task\.Supervisor\.\w+|:(sys|timer|gen_server|gen_statem)\.\w+"
    r"|(assert|refute)_receive|receive|send|spawn(_link|_monitor)?"
    r"|start_(link_)?supervised!?|stop_supervised!?)$"
)


class Waits:
    """Every sleep in test code, sorted by what it does there.

    `fixed`          the test stops for a time and goes on, whatever has happened
    `process_polls`  a loop that asks for the state of a process and sleeps in between
    `other_polls`    a loop that sleeps between looks at something else, such as a port
                     or another program, which may have no signal to wait for
    `not_the_test`   code that a test hands to something else, such as a slow stub
    """

    def __init__(self, workspace):
        self.workspace = workspace
        self.outcomes = Outcomes(workspace)
        self.fixed, self.process_polls, self.other_polls = [], [], []
        self.seen = set()
        self.loop_callers = {}
        starts = [(test.module, test.node) for test in workspace.tests()]
        starts += [
            (module, node)
            for module in workspace.test_modules
            for node in module.walk()
            if node.is_call("setup", "setup_all") and "do" in node.options()
        ]
        for module, node in starts:
            self.follow(module, node, None)
        for module, node, function in self.loop_callers.pop("sleeps", []):
            asked = [function.node, *self.loop_callers.get(id(function), [])]
            is_process = any(asks_for_process(function.module, code) for code in asked)
            (self.process_polls if is_process else self.other_polls).append(found(module, node))
        self.not_the_test = [
            found(module, node)
            for module in workspace.test_modules
            for node in module.walk()
            if is_sleep(module, node) and id(node) not in self.seen
        ]
        for group in (self.fixed, self.process_polls, self.other_polls):
            group.sort(key=in_reading_order)

    def follow(self, module, start, function):
        """Walk what a test runs itself, and the helpers it calls."""
        for node in own_flow(module, start):
            if is_sleep(module, node) and id(node) not in self.seen:
                self.seen.add(id(node))
                self.sort(module, node, function)
            if node.kind != "call":
                continue
            for called in self.outcomes.functions_for(node, module):
                if not called.module.file.is_test_code:
                    continue
                self.loop_callers.setdefault(id(called), []).extend(node.children)
                if id(called) not in self.seen:
                    self.seen.add(id(called))
                    self.follow(called.module, called.node, called)

    def sort(self, module, node, function):
        if function and calls_itself(function):
            self.loop_callers.setdefault("sleeps", []).append((module, node, function))
            return
        loop = enclosing_loop(node)
        if loop is None:
            self.fixed.append(found(module, node))
        elif asks_for_process(module, loop):
            self.process_polls.append(found(module, node))
        else:
            self.other_polls.append(found(module, node))


def found(module, node):
    call = "receive with only an after" if node.is_call("receive") else node.value
    return {"where": module.where(node), "call": call}


def in_reading_order(finding):
    path, _, line = finding["where"].rpartition(":")
    return path, int(line)


def is_sleep(module, node):
    """A call that stops for a time. `:infinity` keeps a process alive instead."""
    if node.kind != "call":
        return False
    if module.names(node, SLEEPS):
        return bool(node.children) and not node.children[0].is_atom("infinity")
    return is_bare_after(node)


def is_bare_after(node):
    """`receive do after 100 -> :ok end`"""
    if not node.is_call("receive"):
        return False
    blocks = node.options()
    if "after" not in blocks or (blocks.get("do") and blocks["do"].children):
        return False
    limits = [clause.children[0].children for clause in blocks["after"].children]
    return bool(limits) and not any(
        limit and (limit[0].is_atom("infinity") or limit[0].value == "0") for limit in limits
    )


def own_flow(module, start):
    """The nodes of this code that run when it does, not the functions it passes on."""
    waiting = [start]
    while waiting:
        node = waiting.pop()
        yield node
        for child in reversed(node.children):
            if child.kind == "defmodule" or child.is_call("quote"):
                continue
            if child.kind == "fn" and not runs_at_once(module, node):
                continue
            waiting.append(child)


def runs_at_once(module, call):
    return call.kind == "call" and bool(RUNS_AT_ONCE.match(module.full_name(call)))


def calls_itself(function):
    return any(
        node.kind == "call" and node.value == function.name
        for node in (function.body.walk() if function.body else ())
    )


def enclosing_loop(node):
    """The `Enum` or `Stream` call whose function holds this node, up to the test."""
    for ancestor, child in node.ancestors():
        if ancestor.is_call(*TEST_MACROS):
            return None
        if (
            ancestor.kind == "call"
            and child.kind == "fn"
            and ancestor.value.startswith(("Enum.", "Stream."))
            # `Enum.each` goes through a list to its end. The others can stop.
            and ancestor.value != "Enum.each"
        ):
            return ancestor
    return None


def asks_for_process(module, code):
    return any(module.names(node, PROCESS_STATE) for node in code.walk())


def works_with_processes(workspace):
    """Does any test code start, message or wait for a process?"""
    return any(
        node.kind == "call" and PROCESS_WORK.match(module.full_name(node))
        for module in workspace.test_modules
        for node in module.walk()
    )
