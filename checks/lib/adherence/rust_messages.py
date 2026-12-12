"""What the messages in Rust source say: reasons, prints and trace events.

`rustfacts` gives the arguments of a call or a macro as token text. These
predicates read the string literals in it. A message that is held somewhere else,
such as in a constant, is not read.
"""

import re
from itertools import takewhile

LITERAL = re.compile(
    r'r(?P<fence>#*)"(?P<raw>.*?)"(?P=fence)|"(?P<text>(?:\\.|[^"\\])*)"', re.DOTALL
)

PLACEHOLDER = re.compile(r"\{[^{}]*\}")


def literal_text(tokens):
    """The string literals in these tokens as one text, or None when there are none."""
    found = [match["raw"] or match["text"] or "" for match in LITERAL.finditer(tokens)]
    if not found:
        return None
    joined = re.sub(r"\\\n\s*", "", " ".join(found))
    return re.sub(r"\\[nrt]", " ", joined)


# --------------------------------------------------------------------------
# A reason why something cannot fail
# --------------------------------------------------------------------------

# Says that this is a fault in the program, before it says what the fault is.
BUG_LABEL = re.compile(r"^\s*(bug|ice|internal error|unreachable)\s*:\s*", re.IGNORECASE)

NAMES_A_FAILURE = re.compile(
    r"^\W*(failed|failure|failing|error|could not|couldn't|unable|invalid|missing|no such"
    r"|unexpected|unknown|unsupported|unrecogni[sz]ed|something went wrong"
    r"|(cannot|can't|can not)(?! (be|fail|happen|panic)\b))\b",
    re.IGNORECASE,
)

ENDS_IN_A_FAILURE = re.compile(r"\b(failed|missing|not found|panicked|poisoned)\W*$", re.IGNORECASE)

NEGATION = re.compile(r"\b(cannot|never|not (be|have))\b|n't\b", re.IGNORECASE)


def states_a_reason(tokens):
    """Does this message say why the code cannot fail, as far as its form shows?

    It does not when it is empty, is one word, is not written in place, or only
    names the failure. Whether the reason is true is for a reader to judge.
    """
    text = BUG_LABEL.sub("", PLACEHOLDER.sub(" ", literal_text(tokens) or ""))
    if len(re.findall(r"\w+", text)) < 2 or NAMES_A_FAILURE.search(text):
        return False
    return not ENDS_IN_A_FAILURE.search(text) or bool(NEGATION.search(text))


# --------------------------------------------------------------------------
# Prints and trace events
# --------------------------------------------------------------------------

PRINT_MACROS = {"println", "print", "eprintln", "eprint", "dbg"}

# `[debug]`, `DEBUG:`, `trace:`, with a time or a colour before it. `warning:`,
# `error:` and `info:` are how a program speaks to the person who runs it.
LOG_TAG = re.compile(
    r"^(\{[^{}]*\}|[^\w\[{])*"
    r"(\[\s*(?i:trace|debug|info|warn|error)\s*\]|(?i:trace|debug)\s*:|(INFO|WARN)\s*:"
    r"|(TRACE|DEBUG)\b)"
)

# `debug: {}` on standard output is a setting and its value.
SETTING = re.compile(r"^\s*(trace|debug)\s*:\s*\{[^{}]*\}\s*$")


def is_diagnostic_print(name, arguments):
    """Does this print stand in for a trace event, whoever runs the program?"""
    if name == "dbg":
        return True
    text = literal_text(arguments) or ""
    if not name.startswith("e") and SETTING.match(text):
        return False
    return bool(LOG_TAG.match(text))


def speaks_to_cargo(arguments):
    """Is this an instruction from a build script, such as `cargo:rustc-cfg=..`?"""
    return (literal_text(arguments) or "").startswith("cargo:")


FIELD = re.compile(r"^\{?\s*([\w.\s]+=(?!=)|[%?]?\s*[a-z_][\w.\s]*$)")


def has_named_fields(name, arguments):
    """Does this trace event or span carry a value under a name of its own?

    The fields of an event come before its message. What follows the message fills
    the placeholders in it. A span has its name first.
    """
    parts = [part.strip() for part in LITERAL.sub('""', arguments).split(",")]
    if not name.endswith("span"):
        parts = takewhile(lambda part: part != '""', parts)
    return any(FIELD.match(part) for part in parts)


def interpolates(arguments):
    return bool(PLACEHOLDER.search(literal_text(arguments) or ""))
