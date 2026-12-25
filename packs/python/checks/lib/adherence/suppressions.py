"""The `noqa` comments, which hide problems from Ruff."""

import io
import re
import tokenize
from typing import NamedTuple

from .predicates import judged, location, not_applicable, unproven

NOQA = re.compile(
    r"#\s*(?P<file>(?:ruff|flake8)\s*:\s*)?noqa(?P<codes>\s*:\s*[A-Z][A-Z0-9]*"
    r"(?:[\s,]+[A-Z]+[0-9]+)*)?",
    re.IGNORECASE,
)


class Suppression(NamedTuple):
    path: str
    line: int
    #: The rules that it names, or none when it hides everything.
    rules: tuple[str, ...]
    has_reason: bool


def suppressions_of(workspace) -> list[Suppression]:
    return [one for module in workspace.modules for one in read_suppressions(module)]


def read_suppressions(module) -> list[Suppression]:
    """The comments of one file. Text in a string is none."""
    if "noqa" not in module.source.lower() or module.parse_error:
        return []
    comments: dict[int, tuple[str, bool]] = {}
    try:
        for token in tokenize.generate_tokens(io.StringIO(module.source).readline):
            if token.type == tokenize.COMMENT:
                is_alone = token.line[: token.start[1]].strip() == ""
                comments[token.start[0]] = (token.string, is_alone)
    except (tokenize.TokenError, SyntaxError):
        return []
    return [
        Suppression(
            module.relative,
            line,
            tuple(re.findall(r"[A-Z]+[0-9]+", (match["codes"] or "").upper())),
            _has_reason(text, match, comments, line),
        )
        for line, (text, _) in comments.items()
        if (match := NOQA.search(text))
    ]


def _has_reason(
    text: str, match: re.Match, comments: dict[int, tuple[str, bool]], line: int
) -> bool:
    """In the comment itself, or in a comment on a line of its own just above."""
    if _says_something(text[: match.start()] + " " + text[match.end() :]):
        return True
    above, is_alone = comments.get(line - 1, ("", False))
    return is_alone and NOQA.search(above) is None and _says_something(above)


def _says_something(text: str) -> bool:
    """A word of three letters, without the marks of tools such as `type: ignore`."""
    rest = re.sub(r"(?:type:\s*ignore(?:\[[^\]]*\])?|pragma:\s*no\s*cover|nosec\s*\w*)", "", text)
    return re.search(r"[^\W\d_]{3,}", rest) is not None


def suppression_faults(found: list[Suppression]) -> list[tuple[str, list[dict]]]:
    """Ruff refuses a `noqa` that names no rule (PGH004)."""
    silent = [one for one in found if one.rules and not one.has_reason]
    if not silent:
        return []
    text = f"{len(silent)} `noqa` comment(s) have no reason in the comment or just above it"
    return [(text, [location(one.path, one.line) for one in silent])]


def check_suppressions(workspace, config):
    """uv/gate-lint-suppressions"""
    found = suppressions_of(workspace)
    signals = {
        "suppressions": [
            {"where": f"{one.path}:{one.line}", "rules": one.rules, "has_reason": one.has_reason}
            for one in found
        ]
    }
    if not workspace.modules:
        return not_applicable(signals, ["no Python code to look at"])
    if not found:
        return unproven(
            signals,
            [
                "no `noqa` comment hides a problem",
                "The settings of Ruff can leave out rules too. This check does not read them.",
            ],
        )
    return judged(
        signals,
        suppression_faults(found),
        [],
        [
            f"{len(found)} `noqa` comment(s), and each that names a rule has a reason",
            "A check cannot tell whether the reasons are good ones.",
        ],
    )
