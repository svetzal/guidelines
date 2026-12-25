"""Takes the script of a gate apart into commands.

It says for each whether the script fails when the command does. It knows what gates are
written in, and not all of a shell. A script that it cannot take apart is an error, so that a
check can say it cannot tell.
"""

import re
from typing import NamedTuple

from .repository import path_from
from .yaml_text import Unreadable


class Effect(NamedTuple):
    """What becomes of a failure: it `stops` the script, is `ignored`, or `maybe`."""

    kind: str
    why: str = ""


STOPS = Effect("stops")


def maybe(why: str) -> Effect:
    """A check cannot tell."""
    return Effect("maybe", why)


def ignored(why: str) -> Effect:
    """The command can fail, and the script goes on or passes."""
    return Effect("ignored", why)


def both(outer: Effect, inner: Effect) -> Effect:
    """What becomes of a failure that has to pass both."""
    if outer.kind == "ignored" or inner.kind == "stops":
        return outer
    return inner if inner.kind == "ignored" or outer.kind == "stops" else outer


class Shell(NamedTuple):
    #: As after `set -e`.
    stops_at_failure: bool = False
    #: As after `set -o pipefail`.
    stops_in_pipes: bool = False


class Command(NamedTuple):
    words: list[str]
    #: The line in the script, counted from 0.
    line: int
    #: Where it runs, or None when the script works that out.
    folder: str | None
    effect: Effect


def commands_of(script: str, folder: str | None, shell: Shell) -> list[Command]:
    tokens = _Tokens(script).read()[::-1]
    chains = _Parser(tokens).chains_until(lambda token: False)
    if tokens:
        raise _unreadable()
    found: list[Command] = []
    _Walk(script, found, STOPS, folder, shell).walk(chains)
    return found


def _unreadable() -> Unreadable:
    return Unreadable("the script has a part that this check cannot read")


# --- Words and marks ----------------------------------------------------------------------


class _Token(NamedTuple):
    """A word, or a mark such as `&&`. The end of a line is the mark `;` too."""

    is_mark: bool
    text: str
    line: int
    inner: tuple[str, ...] = ()


MARK = re.compile(r"&&|\|\||;;&?|;&|\|&|[;&|()]")
REDIRECT = re.compile(r"&>>?|\d*(?:<<<|<<-?|<>|>>|>\||[<>]&?)")
SPACE = re.compile(r"(?:[ \t\r]|\\\r?\n)+|#[^\n]*")
PART = re.compile(
    r"\$\{\{.*?\}\}|\$\{[^}]*\}|\\.|'[^']*'|[^\s\\'\"`$;&|()<>]+|\$(?![({])"
    r"|\$'(?:[^'\\]|\\.)*'",
    re.DOTALL,
)
QUOTED_PART = re.compile(r"\$\{\{.*?\}\}|\\.|[^\"\\`$]+|\$", re.DOTALL)
INNER_PART = re.compile(r"'[^']*'|\"(?:[^\"\\]|\\.)*\"|\\.|[()]|[^'\"\\()]+", re.DOTALL)


class _Tokens:
    def __init__(self, script: str):
        self.script = script
        self.at = 0
        self.line = 0
        self.tokens: list[_Token] = []
        #: The ends of the texts that commands read, which start on the next line.
        self.endings: list[str] = []
        self.redirect = ""

    def read(self) -> list[_Token]:
        while self.at < len(self.script):
            self._step()
        if self.redirect or self.endings:
            raise _unreadable()
        return self.tokens

    def _take(self, text: str) -> None:
        self.at += len(text)
        self.line += text.count("\n")

    def _step(self) -> None:
        if space := SPACE.match(self.script, self.at):
            self._take(space[0])
        elif self.script[self.at] == "\n":
            self.tokens.append(_Token(True, ";", self.line))
            self._take("\n")
            for ending in self.endings:
                self._take(self._text_until(ending))
            self.endings = []
        elif (redirect := self._redirect()) and self.script[self.at + len(redirect) :][:1] != "(":
            self.redirect = redirect
            self._take(redirect)
        elif not redirect and (mark := MARK.match(self.script, self.at)):
            self.tokens.append(_Token(True, mark[0], self.line))
            self._take(mark[0])
        else:
            self._word(redirect)

    def _redirect(self) -> str:
        match = REDIRECT.match(self.script, self.at)
        return match[0] if match else ""

    def _word(self, redirect: str) -> None:
        raw, text, inner = _word_at(self.script, self.at + len(redirect))
        line = self.line
        self._take(redirect + raw)
        if self.redirect.endswith(("<<", "<<-")):
            self.endings.append(text)
        if not self.redirect or inner:
            self.tokens.append(_Token(False, text, line, tuple(inner)))
        self.redirect = ""

    def _text_until(self, ending: str) -> str:
        text = ""
        for line in self.script[self.at :].splitlines(keepends=True):
            text += line
            if line.strip() == ending:
                return text.removesuffix("\n")
        raise _unreadable()


def _word_at(script: str, start: int) -> tuple[str, str, list[str]]:
    """One word, with what is quoted in it, and the scripts in its `$( )`."""
    raw = text = ""
    inner: list[str] = []
    is_quoted = False
    while (at := start + len(raw)) < len(script):
        opens = not is_quoted and script[at] == "(" and (raw == "" or raw.endswith("="))
        if script[at] == '"':
            raw += '"'
            is_quoted = not is_quoted
        elif script[at] == "`" or script.startswith("$(", at) or opens:
            part = _inner_at(script, at)
            if not part.startswith("$((") and not (part.startswith("(") and raw.endswith("=")):
                inner.append(re.sub(r"^(?:\$?\(|`)|[)`]$", "", part))
            raw += part
            text += part
        else:
            match = (QUOTED_PART if is_quoted else PART).match(script, at)
            if match is None:
                break
            raw += match[0]
            text += _plain(match[0], is_quoted)
    if is_quoted or raw == "":
        raise _unreadable()
    return raw, text, inner


def _plain(part: str, is_quoted: bool) -> str:
    if is_quoted:
        return re.sub(r'^\\(["\\$`\n])$', r"\1", part)
    if part.startswith("'"):
        return part[1:-1]
    return part[1:].replace("\n", "") if part.startswith("\\") else part


def _inner_at(script: str, start: int) -> str:
    """`$( )` or a pair of backticks, with the pairs of brackets inside it."""
    if script[start] == "`":
        end = script.find("`", start + 1)
        if end < 0:
            raise _unreadable()
        return script[start : end + 1]
    depth = 0
    for part in INNER_PART.finditer(script, start):
        depth += {"(": 1, ")": -1}.get(part[0], 0)
        if depth == 0 and part[0] == ")":
            return script[start : part.end()]
    raise _unreadable()


# --- Commands and lists -------------------------------------------------------------------


class _Simple(NamedTuple):
    words: list[str]
    inner: list[str]
    line: int


class _Group(NamedTuple):
    is_subshell: bool
    chains: "list[_Chain]"


class _Block(NamedTuple):
    """What runs, how often it does, or what its failure means depends on something."""

    why: str
    lists: "list[list[_Chain]]"


class _Chain(NamedTuple):
    """Pipes with `&&` or `||` before all but the first."""

    pipes: "list[list[_Simple | _Group | _Block]]"
    marks: list[str]
    is_background: bool


ENDS = {"then", "do", "else", "elif", "fi", "done", "esac", "}"}


class _Parser:
    """Takes tokens away from the end of a list that is turned around."""

    def __init__(self, tokens: list[_Token]):
        self.tokens = tokens

    def _is_mark(self, *texts: str, at: int = 1) -> bool:
        token = self.tokens[-at] if len(self.tokens) >= at else None
        return token is not None and token.is_mark and token.text in texts

    def _is_word(self, *texts: str) -> bool:
        return bool(self.tokens) and not self.tokens[-1].is_mark and self.tokens[-1].text in texts

    def _expect(self, is_there: bool) -> None:
        if not is_there:
            raise _unreadable()
        self.tokens.pop()

    def _skip_lines(self) -> None:
        while self._is_mark(";"):
            self.tokens.pop()

    def chains_until(self, is_end) -> list[_Chain]:
        chains = []
        while self.tokens and not is_end(self.tokens[-1]):
            if self._is_mark(";"):
                self.tokens.pop()
            else:
                chains.append(self._chain())
        return chains

    def _until_word(self, *ends: str) -> list[_Chain]:
        return self.chains_until(lambda token: not token.is_mark and token.text in ends)

    def _chain(self) -> _Chain:
        pipes = [self._pipe()]
        marks = []
        while self._is_mark("&&", "||"):
            marks.append(self.tokens.pop().text)
            self._skip_lines()
            pipes.append(self._pipe())
        is_background = self._is_mark("&")
        if is_background:
            self.tokens.pop()
        return _Chain(pipes, marks, is_background)

    def _pipe(self) -> list[_Simple | _Group | _Block]:
        parts = [self._part()]
        while self._is_mark("|", "|&"):
            self.tokens.pop()
            self._skip_lines()
            parts.append(self._part())
        return parts

    def _part(self) -> _Simple | _Group | _Block:
        if self._is_mark("("):
            self.tokens.pop()
            chains = self.chains_until(lambda token: token.is_mark and token.text == ")")
            self._expect(self._is_mark(")"))
            return _Group(True, chains)
        if self._is_word("{"):
            self.tokens.pop()
            chains = self._until_word("}")
            self._expect(self._is_word("}"))
            return _Group(False, chains)
        if not self.tokens or self.tokens[-1].is_mark or self.tokens[-1].text in ENDS:
            raise _unreadable()
        return self._after_word(self.tokens[-1].text)

    def _after_word(self, word: str) -> _Simple | _Block:
        if word == "!":
            self.tokens.pop()
            return _Block("after `!`", [self._only(self._part())])
        if word == "function" or (self._is_mark("(", at=2) and self._is_mark(")", at=3)):
            return self._function(word)
        if word == "if":
            return self._if()
        if word in {"for", "while", "until", "select"}:
            return self._loop(word)
        return self._case() if word == "case" else self._simple()

    def _only(self, part: _Simple | _Group | _Block) -> list[_Chain]:
        return [_Chain([[part]], [], False)]

    def _function(self, word: str) -> _Block:
        if word == "function":
            self.tokens.pop()
        self.tokens.pop()
        while self._is_mark("(", ")", ";"):
            self.tokens.pop()
        return _Block("inside a function", [self._only(self._part())])

    def _if(self) -> _Block:
        lists = []
        while not self._is_word("fi"):
            self._expect(self._is_word("if", "then", "elif", "else"))
            lists.append(self._until_word("then", "elif", "else", "fi"))
        self.tokens.pop()
        return _Block("inside `if`", lists)

    def _loop(self, word: str) -> _Block:
        self.tokens.pop()
        lists = [] if word in {"for", "select"} else [self._until_word("do")]
        while self.tokens and not self._is_word("do"):
            self.tokens.pop()
        self._expect(self._is_word("do"))
        lists.append(self._until_word("done"))
        self._expect(self._is_word("done"))
        return _Block("inside a loop", lists)

    def _case(self) -> _Block:
        while self.tokens and not self._is_word("in"):
            self.tokens.pop()
        self._expect(self._is_word("in"))
        self._skip_lines()
        lists = []
        while not self._is_word("esac"):
            while self.tokens and not self._is_mark(")"):
                self.tokens.pop()
            self._expect(self._is_mark(")"))
            lists.append(
                self.chains_until(
                    lambda token: token.text in ({";;", ";&", ";;&"} if token.is_mark else {"esac"})
                )
            )
            if self._is_mark(";;", ";&", ";;&"):
                self.tokens.pop()
            self._skip_lines()
        self.tokens.pop()
        return _Block("inside `case`", lists)

    def _simple(self) -> _Simple:
        line = self.tokens[-1].line
        is_test = is_open = self._is_word("[[")
        words: list[str] = []
        inner: list[str] = []
        while self.tokens and (is_open or not self.tokens[-1].is_mark):
            token = self.tokens.pop()
            words.append(token.text)
            inner.extend(token.inner)
            if is_test and token.text == "]]":
                is_open = False
        if is_open:
            raise _unreadable()
        return _Simple(words, inner, line)


# --- What becomes of a failure ------------------------------------------------------------


class _Walk:
    def __init__(
        self, script: str, found: list[Command], outer: Effect, folder: str | None, shell: Shell
    ):
        self.script = script
        self.found = found
        self.outer = outer
        self.folder = folder
        self.shell = shell

    def _inside(self, outer: Effect) -> "_Walk":
        return _Walk(self.script, self.found, outer, self.folder, self.shell)

    def walk(self, chains: list[_Chain]) -> None:
        for chain in chains:
            for place, pipe in enumerate(chain.pipes):
                in_chain = both(self.outer, self._in_chain(chain, place, chain is chains[-1]))
                for count, part in enumerate(pipe, start=1):
                    effect = both(in_chain, self._in_pipe(count < len(pipe)))
                    self._part(part, effect, len(pipe) > 1)

    def _in_chain(self, chain: _Chain, place: int, is_last: bool) -> Effect:
        if chain.is_background:
            has_wait = re.search(r"(?:^|[\s;])wait\b", self.script)
            return maybe("in the background") if has_wait else ignored("it runs in the background")
        rest = chain.pipes[place + 1 :]
        for other, mark in zip(rest, chain.marks[place:], strict=True):
            if mark == "||":
                return _before(other)
        if is_last or (self.shell.stops_at_failure and not rest):
            return STOPS
        if re.search(r"\$\?|\$\{?PIPESTATUS", self.script):
            return maybe("the script looks at `$?`")
        return ignored("another command after it decides whether the script passes")

    def _in_pipe(self, is_before_last: bool) -> Effect:
        if not is_before_last or self.shell.stops_in_pipes:
            return STOPS
        return ignored("the last command of the pipe decides")

    def _part(self, part: _Simple | _Group | _Block, effect: Effect, is_piped: bool) -> None:
        if isinstance(part, _Simple):
            self._simple(part, effect)
        elif isinstance(part, _Group):
            inside = self._inside(effect)
            inside.walk(part.chains)
            if not part.is_subshell and not is_piped:
                self.folder, self.shell = inside.folder, inside.shell
        else:
            before = self.folder
            for chains in part.lists:
                inside = self._inside(both(self.outer, maybe(part.why)))
                inside.folder = before
                inside.walk(chains)
                if inside.folder != before:
                    self.folder = None

    def _simple(self, simple: _Simple, effect: Effect) -> None:
        for script in simple.inner:
            for command in commands_of(script, self.folder, self.shell):
                inside = both(effect, both(maybe("inside `$( )`"), command.effect))
                self.found.append(command._replace(line=simple.line + command.line, effect=inside))
        self.found.append(Command(simple.words, simple.line, self.folder, effect))
        name, *options = simple.words or [""]
        if name in {"cd", "pushd"}:
            self.folder = _folder_after(self.folder, options)
        elif name == "popd":
            self.folder = None
        elif name == "set":
            self.shell = _shell_after(self.shell, " ".join(options))


def _before(other: list[_Simple | _Group | _Block]) -> Effect:
    """What follows `||` decides."""
    end = _end_of(other)
    if end == "fails":
        return STOPS
    if end == "passes":
        return ignored("what follows `||` hides its failure")
    return maybe("another command follows `||`")


def _end_of(pipe: list[_Simple | _Group | _Block]) -> str:
    part = pipe[-1]
    if isinstance(part, _Group):
        return _end_of(part.chains[-1].pipes[-1]) if part.chains else "unknown"
    if not isinstance(part, _Simple):
        return "unknown"
    text = " ".join(part.words[:2])
    if re.fullmatch(r"false\b.*|(?:exit|return) [1-9]\d*", text):
        return "fails"
    return (
        "passes"
        if re.match(r"(?:true|:|echo|printf)(?: |$)|(?:exit|return) 0$", text)
        else ("unknown")
    )


def _folder_after(folder: str | None, options: list[str]) -> str | None:
    target = next((option for option in options if not option.startswith("-")), None)
    if folder is None or target is None or re.search(r"^[/~]|[$`*]", target):
        return None
    return path_from(folder, target)


def _shell_after(shell: Shell, text: str) -> Shell:
    at_failure, in_pipes = shell
    if re.search(r"(?:^|\s)-[a-z]*e|-o errexit", text):
        at_failure = True
    elif re.search(r"(?:^|\s)\+[a-z]*e", text):
        at_failure = False
    if "pipefail" in text:
        in_pipes = "+o pipefail" not in text
    return Shell(at_failure, in_pipes)
