//! The part of YAML that workflows are written in.
//!
//! A text that uses anything else, such as an anchor, an alias or a tag, gives nothing.
//! The caller then says that it cannot follow the file, and guesses nothing about it.

/// A value, with the line that it starts on.
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct Node {
    /// One-based. For a text over several lines, the line where the text itself starts.
    pub line: usize,
    /// What is there.
    pub value: Value,
}

/// What a node holds.
#[derive(Clone, Debug, PartialEq, Eq)]
pub enum Value {
    /// Nothing is written.
    Null,
    /// Any scalar, as text: `true` and `1.85` too.
    Text(String),
    /// Keys in the order they are written.
    Map(Vec<(String, Node)>),
    /// A list.
    List(Vec<Node>),
}

impl Node {
    /// The value of a key.
    pub fn get(&self, key: &str) -> Option<&Self> {
        self.entries()
            .iter()
            .find(|(name, _)| name == key)
            .map(|(_, node)| node)
    }

    /// The text, when it is one.
    pub fn text(&self) -> Option<&str> {
        match &self.value {
            Value::Text(text) => Some(text),
            _ => None,
        }
    }

    /// The keys and values, when it is a map.
    pub fn entries(&self) -> &[(String, Self)] {
        match &self.value {
            Value::Map(entries) => entries,
            _ => &[],
        }
    }

    /// The items, when it is a list.
    pub fn items(&self) -> &[Self] {
        match &self.value {
            Value::List(items) => items,
            _ => &[],
        }
    }
}

struct Line {
    number: usize,
    indent: usize,
    text: String,
}

impl Line {
    fn is_empty(&self) -> bool {
        self.text.is_empty()
    }

    fn says_nothing(&self) -> bool {
        self.is_empty() || self.text.starts_with('#')
    }
}

struct Parser {
    lines: Vec<Line>,
    at: usize,
}

/// Read a text, or give `None` when it uses more than this module knows.
pub fn parse(text: &str) -> Option<Node> {
    let lines = text
        .lines()
        .enumerate()
        .map(|(index, line)| {
            let text = line.trim_start_matches(' ');
            Line {
                number: index + 1,
                indent: line.len() - text.len(),
                text: text.trim_end().to_string(),
            }
        })
        .collect();
    let mut parser = Parser { lines, at: 0 };
    parser.skip();
    if parser.peek().is_some_and(|line| line.text == "---") {
        parser.at += 1;
    }
    let node = parser.block(0)?;
    parser.skip();
    parser.peek().is_none().then_some(node)
}

impl Parser {
    fn peek(&self) -> Option<&Line> {
        self.lines.get(self.at)
    }

    fn skip(&mut self) {
        while self.peek().is_some_and(Line::says_nothing) {
            self.at += 1;
        }
    }

    /// The list, map or scalar that starts on the next line, at this indent or deeper.
    fn block(&mut self, least: usize) -> Option<Node> {
        self.skip();
        let line = self.peek()?;
        let (number, indent) = (line.number, line.indent);
        if indent < least || line.text.starts_with(['\t', '%']) {
            return None;
        }
        if is_item(&line.text) {
            return self.list(indent, number);
        }
        if split_key(&line.text).is_some() {
            return self.map(indent, number);
        }
        let text = line.text.clone();
        self.at += 1;
        self.scalar(&text, number, least.checked_sub(1))
    }

    fn list(&mut self, indent: usize, number: usize) -> Option<Node> {
        let mut items = Vec::new();
        loop {
            self.skip();
            let Some(line) = self.peek() else { break };
            if line.indent < indent || (line.indent == indent && !is_item(&line.text)) {
                break;
            }
            if line.indent > indent || line.text.starts_with('\t') {
                return None;
            }
            let rest = line.text[1..].trim_start().to_string();
            let inner = indent + line.text.len() - rest.len();
            let number = line.number;
            if is_item(&rest) || split_key(&rest).is_some() {
                // The item is a block of its own, that starts further along this line.
                let line = &mut self.lines[self.at];
                line.indent = inner;
                line.text = rest;
                items.push(self.block(inner)?);
            } else {
                self.at += 1;
                items.push(self.value(&rest, number, indent, false)?);
            }
        }
        Some(Node {
            line: number,
            value: Value::List(items),
        })
    }

    fn map(&mut self, indent: usize, number: usize) -> Option<Node> {
        let mut entries: Vec<(String, Node)> = Vec::new();
        loop {
            self.skip();
            let Some(line) = self.peek() else { break };
            if line.indent < indent || (line.indent == indent && is_item(&line.text)) {
                break;
            }
            if line.indent > indent || line.text.starts_with('\t') {
                return None;
            }
            let (key, rest) = split_key(&line.text)?;
            if key == "<<" || entries.iter().any(|(known, _)| *known == key) {
                return None;
            }
            let (rest, number) = (rest.to_string(), line.number);
            self.at += 1;
            entries.push((key, self.value(&rest, number, indent, true)?));
        }
        Some(Node {
            line: number,
            value: Value::Map(entries),
        })
    }

    /// What follows a key or a dash. A list can be as deep as the key it is for.
    fn value(&mut self, rest: &str, number: usize, indent: usize, of_key: bool) -> Option<Node> {
        if !rest.is_empty() && !rest.starts_with('#') {
            return self.scalar(rest, number, Some(indent));
        }
        self.skip();
        let nested = self.peek().is_some_and(|line| {
            line.indent > indent || (of_key && line.indent == indent && is_item(&line.text))
        });
        if nested {
            let least = self.peek().map_or(indent, |line| line.indent);
            return self.block(least);
        }
        Some(Node {
            line: number,
            value: Value::Null,
        })
    }

    /// A scalar or a flow collection. Its next lines are deeper than `outer`.
    fn scalar(&mut self, first: &str, number: usize, outer: Option<usize>) -> Option<Node> {
        match first.chars().next()? {
            '|' | '>' => self.block_scalar(first, number, outer),
            '&' | '*' | '!' | '%' | '@' | '`' => None,
            '"' | '\'' | '[' | '{' => {
                let mut text = first.to_string();
                loop {
                    let letters: Vec<char> = text.chars().collect();
                    let mut flow = Flow {
                        letters: &letters,
                        at: 0,
                        line: number,
                    };
                    if let Some(node) = flow.node() {
                        let rest: String = letters[flow.at..].iter().collect();
                        let rest = rest.trim_start();
                        return (rest.is_empty() || rest.starts_with('#')).then_some(node);
                    }
                    let next = self.peek()?;
                    text.push(' ');
                    if !next.text.starts_with('#') {
                        text.push_str(&next.text);
                    }
                    self.at += 1;
                }
            }
            _ => {
                let mut text = without_comment(first).to_string();
                while let Some(line) = self.peek() {
                    let is_deeper = outer.is_none_or(|outer| line.indent > outer);
                    if line.says_nothing() || !is_deeper {
                        break;
                    }
                    let more = without_comment(&line.text);
                    if more.contains(": ") || more.ends_with(':') {
                        // YAML has no key inside such a text, so this is a mistake.
                        return None;
                    }
                    text.push(' ');
                    text.push_str(more);
                    self.at += 1;
                }
                Some(Node {
                    line: number,
                    value: Value::Text(text),
                })
            }
        }
    }

    fn block_scalar(&mut self, header: &str, number: usize, outer: Option<usize>) -> Option<Node> {
        let folds = header.starts_with('>');
        let marks = without_comment(&header[1..]);
        if marks.contains(|mark: char| !matches!(mark, '+' | '-')) {
            return None;
        }
        let mut lines = Vec::new();
        let mut indent = None;
        let mut start = number;
        while let Some(line) = self.peek() {
            if line.is_empty() {
                lines.push(String::new());
            } else {
                if outer.is_some_and(|outer| line.indent <= outer) {
                    break;
                }
                if indent.is_none() {
                    start = line.number - lines.len();
                }
                let base = *indent.get_or_insert(line.indent);
                if line.indent < base {
                    return None;
                }
                lines.push(format!("{}{}", " ".repeat(line.indent - base), line.text));
            }
            self.at += 1;
        }
        Some(Node {
            line: start,
            value: Value::Text(lines.join(if folds { " " } else { "\n" })),
        })
    }
}

fn is_item(text: &str) -> bool {
    text == "-" || text.starts_with("- ")
}

/// The key that a line starts with, and what follows it.
fn split_key(text: &str) -> Option<(String, &str)> {
    let first = text.chars().next()?;
    if matches!(first, '"' | '\'') {
        let end = text[1..].find(first)? + 1;
        let rest = text[end + 1..].strip_prefix(':')?;
        return (rest.is_empty() || rest.starts_with(' '))
            .then(|| (text[1..end].to_string(), rest.trim_start()));
    }
    if matches!(first, '[' | '{' | '|' | '>' | '#' | '?' | '&' | '*' | '!') {
        return None;
    }
    let bare = without_comment(text);
    let end = match text.find(": ").filter(|end| *end < bare.len()) {
        Some(end) => end,
        None => bare.strip_suffix(':')?.len(),
    };
    Some((text[..end].to_string(), text[end + 1..].trim_start()))
}

fn without_comment(text: &str) -> &str {
    if text.starts_with('#') {
        return "";
    }
    text.find(" #").map_or(text, |at| &text[..at]).trim_end()
}

/// `[a, b]`, `{a: b}` and quoted texts.
struct Flow<'t> {
    letters: &'t [char],
    at: usize,
    line: usize,
}

impl Flow<'_> {
    fn peek(&self) -> Option<char> {
        self.letters.get(self.at).copied()
    }

    fn space(&mut self) {
        while self.peek().is_some_and(char::is_whitespace) {
            self.at += 1;
        }
    }

    fn takes(&mut self, letter: char) -> bool {
        self.space();
        let is_next = self.peek() == Some(letter);
        self.at += usize::from(is_next);
        is_next
    }

    fn node(&mut self) -> Option<Node> {
        self.space();
        let value = match self.peek()? {
            '[' => {
                self.at += 1;
                let mut items = Vec::new();
                while !self.takes(']') {
                    let item = self.node()?;
                    items.push(match item.value {
                        // `[a: b]` is a list with a map of one key.
                        Value::Text(key) if self.takes(':') => {
                            let value = self.node()?;
                            self.of(Value::Map(vec![(key, value)]))
                        }
                        value => self.of(value),
                    });
                    if !self.takes(',') && self.peek() != Some(']') {
                        return None;
                    }
                }
                Value::List(items)
            }
            '{' => {
                self.at += 1;
                let mut entries = Vec::new();
                while !self.takes('}') {
                    let key = self.word()?;
                    let value = if self.takes(':') {
                        self.node()?
                    } else {
                        self.of(Value::Null)
                    };
                    entries.push((key, value));
                    if !self.takes(',') && self.peek() != Some('}') {
                        return None;
                    }
                }
                Value::Map(entries)
            }
            '&' | '*' | '!' => return None,
            _ => Value::Text(self.word()?),
        };
        Some(self.of(value))
    }

    fn of(&self, value: Value) -> Node {
        Node {
            line: self.line,
            value,
        }
    }

    fn word(&mut self) -> Option<String> {
        self.space();
        let quote = self.peek()?;
        if !matches!(quote, '"' | '\'') {
            let start = self.at;
            while let Some(letter) = self.peek() {
                let ends_key = letter == ':'
                    && self
                        .letters
                        .get(self.at + 1)
                        .is_none_or(|c| c.is_whitespace());
                if ends_key || matches!(letter, ',' | '[' | ']' | '{' | '}') {
                    break;
                }
                self.at += 1;
            }
            let word: String = self.letters[start..self.at].iter().collect();
            let word = word.trim().to_string();
            return (!word.is_empty()).then_some(word);
        }
        self.at += 1;
        let mut word = String::new();
        loop {
            let letter = self.peek()?;
            self.at += 1;
            if letter == quote {
                if quote == '\'' && self.peek() == Some('\'') {
                    self.at += 1;
                    word.push('\'');
                    continue;
                }
                return Some(word);
            }
            if letter == '\\' && quote == '"' {
                let escaped = self.peek()?;
                self.at += 1;
                word.push(match escaped {
                    'n' => '\n',
                    't' => '\t',
                    '"' | '\\' | '/' | ' ' => escaped,
                    _ => return None,
                });
                continue;
            }
            word.push(letter);
        }
    }
}

#[cfg(test)]
mod tests {
    use super::{Node, parse};

    fn at<'n>(node: &'n Node, path: &[&str]) -> &'n Node {
        path.iter().fold(node, |node, key| match key.parse() {
            Ok(index) => {
                let index: usize = index;
                &node.items()[index]
            }
            Err(_) => node.get(key).unwrap(),
        })
    }

    #[test]
    fn a_workflow_is_read_with_its_lines() {
        let node = parse(
            "# About\nname: CI\non:\n  push:\n    branches: [main, 'release/*']\njobs:\n  test:\n    \
             steps:\n    - uses: actions/checkout@v5  # pinned\n    # A comment\n    - name: Tests\n      \
             run: |\n        cargo test\n\n        cargo doc\n    - run: >-\n        cargo\n        fmt\n",
        )
        .unwrap();
        let text = |path: &[&str]| at(&node, path).text().unwrap().to_string();
        assert_eq!(text(&["on", "push", "branches", "1"]), "release/*");
        let steps = ["jobs", "test", "steps"];
        let step = |rest: &[&'static str]| [&steps[..], rest].concat();
        assert_eq!(text(&step(&["0", "uses"])), "actions/checkout@v5");
        assert_eq!(text(&step(&["1", "run"])), "cargo test\n\ncargo doc");
        assert_eq!(at(&node, &step(&["1", "run"])).line, 13);
        assert_eq!(text(&step(&["2", "run"])), "cargo fmt");
    }

    #[test]
    fn a_scalar_can_go_on_over_lines_and_hold_what_looks_like_a_key() {
        let node = parse(
            "a: cargo test\n  --all\nb: \"x: y\"\nc: echo 'a: b' # no\nd: {k: v, e: [1,\n  2]}\ne:\nf: a#b\n\
             g: [cron: '0 0 * * *']\nh: \"sed '/ # x$/d'\" # no\ni: # no\n  j: 1",
        )
        .unwrap();
        assert_eq!(at(&node, &["a"]).text(), Some("cargo test --all"));
        assert_eq!(at(&node, &["b"]).text(), Some("x: y"));
        assert_eq!(at(&node, &["c"]).text(), Some("echo 'a: b'"));
        assert_eq!(at(&node, &["d", "e", "1"]).text(), Some("2"));
        assert_eq!(at(&node, &["e"]).text(), None);
        assert_eq!(at(&node, &["f"]).text(), Some("a#b"));
        assert_eq!(at(&node, &["g", "0", "cron"]).text(), Some("0 0 * * *"));
        assert_eq!(at(&node, &["h"]).text(), Some("sed '/ # x$/d'"));
        assert_eq!(at(&node, &["i", "j"]).text(), Some("1"));
    }

    #[test]
    fn what_this_module_does_not_know_gives_nothing() {
        for text in [
            "a: &x 1\nb: *x",
            "a: !tag b",
            "<<: *base",
            "a: 1\na: 2",
            "a: 1\n\tb: 2",
            "a: 1\n   b: 2\n  c: 3",
            "a: \"open",
            "a: 1\n---\nb: 2",
            "- a\n b: 1",
            "",
        ] {
            assert_eq!(parse(text), None, "{text}");
        }
    }
}
