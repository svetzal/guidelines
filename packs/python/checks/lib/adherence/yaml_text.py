"""Reads the part of YAML that workflows are written in.

What it does not know, such as an anchor or a tag, is an error and never a guess, so that a
check can say it cannot tell.
"""

import re
from typing import NamedTuple


class Unreadable(Exception):
    """The text has a part that these checks cannot read."""


class Node(NamedTuple):
    """A `value` is a dict of nodes, a list of nodes, or the text of any other value.

    A block of text has the line where its text starts.
    """

    line: int
    value: "dict[str, Node] | list[Node] | str"

    def at(self, *keys: str) -> "Node | None":
        node: Node | None = self
        for key in keys:
            if node is None or not isinstance(node.value, dict):
                return None
            node = node.value.get(key)
        return node

    def text(self, *keys: str) -> str | None:
        node = self.at(*keys)
        return node.value if node is not None and isinstance(node.value, str) else None

    def items(self, *keys: str) -> "list[Node]":
        node = self.at(*keys)
        return node.value if node is not None and isinstance(node.value, list) else []

    def texts(self) -> list[str]:
        """Every text below this node."""
        if isinstance(self.value, str):
            return [self.value]
        inside = self.value if isinstance(self.value, list) else list(self.value.values())
        return [text for node in inside for text in node.texts()]


class _Line(NamedTuple):
    indent: int
    text: str
    number: int

    @property
    def is_blank(self) -> bool:
        return self.text == "" or self.text.startswith("#")


KEY = re.compile(
    r"""(?:"([^"\\]*)"|'([^']*)'|([\w$./][^\s:#'"]*(?: [^\s:#'"]+)*))\s*:(?:\s+(.*))?$"""
)
ITEM = re.compile(r"-(?:(\s+)(.*))?$")
QUOTED = re.compile(r"""(?:"((?:[^"\\]|\\.)*)"|'((?:[^']|'')*)')\s*(?:#.*)?$""")
FLOW = re.compile(
    r"""\s+|\$\{\{.*?\}\}[^,\[\]{}]*|"(?:[^"\\]|\\.)*"|'(?:[^']|'')*'|[\[\]{},]|:(?=\s)"""
    r"""|[^\s,\[\]{}:"'](?:[^,\[\]{}:]|:(?!\s))*"""
)


def parse_yaml(source: str) -> Node:
    lines = [
        _Line(len(text) - len(text.lstrip(" ")), text.strip(" ").rstrip(), number)
        for number, text in enumerate(source.removeprefix("\ufeff").splitlines(), start=1)
    ]
    return _Reader(lines).document()


class _Reader:
    """Takes lines away from the front. An item of a list puts back what follows its dash."""

    def __init__(self, lines: list[_Line]):
        self.rest = lines[::-1]

    def document(self) -> Node:
        first = self._next()
        if first is not None and first.text == "---":
            self.rest.pop()
        value = self._block(0, 1)
        left = self._next()
        if left is not None:
            raise _fault(left)
        return value

    def _next(self) -> _Line | None:
        """The next line that says something, after those before it are taken away."""
        while self.rest and self.rest[-1].is_blank:
            self.rest.pop()
        return self.rest[-1] if self.rest else None

    def _block(self, least: int, line: int) -> Node:
        """The list or map that is indented this much or more, or an empty text."""
        first = self._next()
        if first is None or first.indent < least:
            return Node(line, "")
        return self._list(first) if ITEM.match(first.text) else self._map(first)

    def _list(self, first: _Line) -> Node:
        items = []
        while (line := self._next()) is not None:
            item = ITEM.match(line.text)
            if line.indent < first.indent or (line.indent == first.indent and item is None):
                break
            if line.indent > first.indent or item is None:
                raise _fault(line)
            self.rest.pop()
            items.append(self._item(line, item[1] or "", item[2] or ""))
        return Node(first.number, items)

    def _item(self, line: _Line, space: str, text: str) -> Node:
        if text == "" or text.startswith("#"):
            return self._block(line.indent + 1, line.number)
        if not ITEM.match(text) and not KEY.match(text):
            return self._after(line, text)
        inside = _Line(line.indent + 1 + len(space), text, line.number)
        self.rest.append(inside)
        return self._block(inside.indent, line.number)

    def _map(self, first: _Line) -> Node:
        entries: dict[str, Node] = {}
        while (line := self._next()) is not None and line.indent >= first.indent:
            match = KEY.match(line.text)
            if line.indent > first.indent or match is None:
                raise _fault(line)
            key = next(name for name in match.groups()[:3] if name is not None)
            if key in entries:
                raise _fault(line)
            self.rest.pop()
            entries[key] = self._after(line, match[4] or "")
        return Node(first.number, entries)

    def _after(self, line: _Line, text: str) -> Node:
        """What follows `key:` or a dash."""
        if text == "" or text.startswith("#"):
            return self._below(line)
        if re.fullmatch(r"[|>][-+\d]*(?:\s+#.*)?", text):
            return self._text_block(line, is_folded=text[0] == ">")
        if text[0] in "[{":
            return self._flow(line, text)
        if text[0] in "\"'":
            return Node(line.number, _unquoted(line, text))
        if text[0] in "&*!|>%@`":
            raise _fault(line)
        return self._plain(line, text)

    def _plain(self, line: _Line, text: str) -> Node:
        parts = [_without_comment(text)]
        while (more := self._next()) is not None and more.indent > line.indent:
            parts.append(_without_comment(more.text))
            self.rest.pop()
        if any(re.search(r":(?:\s|$)", part) for part in parts):
            raise _fault(line)
        return Node(line.number, " ".join(parts))

    def _below(self, line: _Line) -> Node:
        """A list can have the indentation of the key that it belongs to."""
        first = self._next()
        is_level = first is not None and first.indent == line.indent and ITEM.match(first.text)
        return self._block(line.indent if is_level else line.indent + 1, line.number)

    def _text_block(self, line: _Line, is_folded: bool) -> Node:
        """The lines of `|` and of `>`.

        Those that `>` makes one are joined as in a shell, so that each keeps its number.
        """
        lines = []
        while self.rest and (self.rest[-1].text == "" or self.rest[-1].indent > line.indent):
            lines.append(self.rest.pop())
        indent = next((one.indent for one in lines if one.text), 0)
        text = ""
        for at, one in enumerate(lines):
            before = lines[at - 1] if at else one
            is_one = is_folded and before.text and one.text and before.indent == one.indent
            text += (" \\\n" if is_one else "\n") if at else ""
            text += " " * max(0, one.indent - indent) + one.text
        return Node(line.number + 1, text.rstrip())

    def _flow(self, line: _Line, text: str) -> Node:
        """`[a, b]` and `{ a: b }`, also when they go on over the next lines."""
        whole = _without_comment(text)
        while not _is_closed(whole):
            if not self.rest:
                raise _fault(line)
            whole += " " + _without_comment(self.rest.pop().text)
        tokens = _flow_tokens(line, whole)[::-1]
        value = _flow_value(line, tokens)
        if tokens:
            raise _fault(line)
        return value


def _fault(line: _Line) -> Unreadable:
    return Unreadable(f"line {line.number} has YAML that this check cannot read")


def _without_comment(text: str) -> str:
    return re.sub(r"(?:^|\s+)#.*$", "", text)


def _unquoted(line: _Line, text: str) -> str:
    match = QUOTED.match(text)
    if match is None:
        raise _fault(line)
    if match[1] is None:
        return match[2].replace("''", "'")
    return re.sub(r"\\(.)", lambda found: "\n" if found[1] == "n" else found[1], match[1])


def _is_closed(text: str) -> bool:
    marks = re.sub(r"""\$\{\{.*?\}\}|"[^"]*"|'[^']*'""", "", text)
    return len(re.findall(r"[\[{]", marks)) <= len(re.findall(r"[\]}]", marks))


def _flow_tokens(line: _Line, text: str) -> list[str]:
    tokens = []
    at = 0
    while at < len(text):
        match = FLOW.match(text, at)
        if match is None:
            raise _fault(line)
        tokens.append(match[0].strip())
        at = match.end()
    return [token for token in tokens if token]


def _flow_value(line: _Line, tokens: list[str]) -> Node:
    token = tokens.pop() if tokens else "]"
    if token[0] in "],:}&*!":
        raise _fault(line)
    if token == "[":
        items = []
        while _goes_on(line, tokens, "]"):
            items.append(_flow_value(line, tokens))
            _separator(line, tokens, "]")
        return Node(line.number, items)
    if token == "{":
        entries = {}
        while _goes_on(line, tokens, "}"):
            key = _flow_value(line, tokens)
            if not isinstance(key.value, str) or not tokens or tokens.pop() != ":":
                raise _fault(line)
            entries[key.value] = _flow_value(line, tokens)
            _separator(line, tokens, "}")
        return Node(line.number, entries)
    return Node(line.number, _unquoted(line, token) if token[0] in "\"'" else token)


def _goes_on(line: _Line, tokens: list[str], end: str) -> bool:
    if not tokens:
        raise _fault(line)
    if tokens[-1] != end:
        return True
    tokens.pop()
    return False


def _separator(line: _Line, tokens: list[str], end: str) -> None:
    if tokens and tokens[-1] == ",":
        tokens.pop()
    elif not tokens or tokens[-1] != end:
        raise _fault(line)
