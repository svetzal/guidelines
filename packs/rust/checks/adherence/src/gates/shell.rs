//! The commands in a script of a shell, and what becomes of the failure of each.
//!
//! This is no shell. It knows quotes, comments, here-documents, groups and the operators
//! between commands. Where a script decides at run time, the command is in doubt.

use crate::folder::HERE;

/// What happens when a command fails.
#[derive(Clone, Copy, Debug, PartialEq, Eq, PartialOrd, Ord)]
pub enum Force {
    /// The gate fails too.
    Stops,
    /// The text does not settle whether the command runs, or whether its failure counts.
    Doubtful(&'static str),
    /// The gate goes on as if nothing happened.
    Passes(&'static str),
}

/// One command, with quotes and redirections taken off.
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct Command {
    /// The program and its arguments.
    pub words: Vec<String>,
    /// The variables that are set for it.
    pub env: Vec<(String, String)>,
    /// One-based, from the start of the script.
    pub line: usize,
    /// What its failure does.
    pub force: Force,
    /// The folder that it runs in, from the one that the script starts in. It starts with
    /// a `/` when it is from the root of the repository. `None` when nobody can tell.
    pub folder: Option<String>,
}

/// How a shell is started.
#[derive(Clone, Copy)]
pub struct Shell {
    /// `-e`: a command that fails ends the script.
    pub stops: bool,
    /// `-o pipefail`: a pipe fails when any part of it does.
    pub pipefail: bool,
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
enum Join {
    And,
    Or,
    Pipe,
    Background,
    End,
}

#[derive(Debug)]
enum Token {
    Word(String),
    Join(Join),
    Open,
    Close,
}

#[derive(Debug)]
enum Part {
    Simple {
        words: Vec<String>,
        line: usize,
        doubt: Option<&'static str>,
    },
    Group {
        items: Vec<Item>,
        is_function: bool,
        /// Is it between round brackets, so that a `cd` in it ends with it?
        is_apart: bool,
    },
}

#[derive(Debug)]
struct Item {
    part: Part,
    join: Join,
}

const BRANCH: &str = "it is inside an if, a loop or a function";
const AFTER_OR: &str = "it runs only when another command fails";
const NOT_LAST: &str = "a later command decides how the script ends";

/// Every command of a script, in order.
pub fn commands(script: &str, shell: Shell) -> Vec<Command> {
    let letters: Vec<char> = script.chars().collect();
    let mut lexer = Lexer {
        letters: &letters,
        at: 0,
        line: 1,
        tokens: Vec::new(),
        nested: Vec::new(),
    };
    lexer.run();
    let (mut tokens, nested) = (lexer.tokens.into_iter().peekable(), lexer.nested);
    let mut items = Vec::new();
    while tokens.peek().is_some() {
        items.extend(parse(&mut tokens));
    }
    let mut walk = Walk {
        shell,
        exported: Vec::new(),
        folder: Some(HERE.to_string()),
        found: Vec::new(),
    };
    walk.items(&items, Force::Stops, true);
    for (script, line) in nested {
        let why = Force::Doubtful("its output is used, and its failure may not count");
        walk.found
            .extend(commands(&script, shell).into_iter().map(|mut command| {
                command.line += line - 1;
                command.force = command.force.max(why);
                command
            }));
    }
    walk.found
}

struct Lexer<'t> {
    letters: &'t [char],
    at: usize,
    line: usize,
    tokens: Vec<(Token, usize)>,
    nested: Vec<(String, usize)>,
}

impl Lexer<'_> {
    fn peek(&self, ahead: usize) -> Option<char> {
        self.letters.get(self.at + ahead).copied()
    }

    fn next(&mut self) -> Option<char> {
        let letter = self.peek(0)?;
        self.at += 1;
        self.line += usize::from(letter == '\n');
        Some(letter)
    }

    fn run(&mut self) {
        let mut heredocs: Vec<String> = Vec::new();
        // The next word is where a redirection goes, or what ends a here-document.
        let (mut is_target, mut is_delimiter) = (false, false);
        while let Some(letter) = self.peek(0) {
            let line = self.line;
            let token = match letter {
                ' ' | '\t' | '\r' => {
                    self.next();
                    continue;
                }
                '\\' if self.peek(1) == Some('\n') => {
                    self.next();
                    self.next();
                    continue;
                }
                '#' => {
                    while self.peek(0).is_some_and(|letter| letter != '\n') {
                        self.next();
                    }
                    continue;
                }
                '\n' => {
                    self.next();
                    for end in heredocs.drain(..) {
                        self.skip_heredoc(&end);
                    }
                    Token::Join(Join::End)
                }
                ';' => {
                    while self.peek(0) == Some(';') {
                        self.next();
                    }
                    Token::Join(Join::End)
                }
                '&' if self.peek(1) == Some('>') => {
                    self.next();
                    continue;
                }
                '&' | '|' => {
                    self.next();
                    let twice = self.peek(0) == Some(letter);
                    if twice || (letter == '|' && self.peek(0) == Some('&')) {
                        self.next();
                    }
                    Token::Join(match (letter, twice) {
                        ('&', true) => Join::And,
                        ('|', true) => Join::Or,
                        ('&', false) => Join::Background,
                        _ => Join::Pipe,
                    })
                }
                '(' => {
                    self.next();
                    Token::Open
                }
                ')' => {
                    self.next();
                    Token::Close
                }
                '<' | '>' if self.peek(1) != Some('(') => {
                    let mut operator = String::new();
                    while let Some(letter @ ('<' | '>' | '&' | '|')) = self.peek(0) {
                        operator.push(letter);
                        self.next();
                    }
                    is_delimiter = operator == "<<";
                    if is_delimiter && self.peek(0) == Some('-') {
                        self.next();
                    }
                    is_target = !is_delimiter;
                    // A number in front, as in `2>&1`, says what is redirected.
                    let before = self.at - operator.len();
                    let touches = before > 0 && self.letters[before - 1].is_ascii_digit();
                    if let Some((Token::Word(word), _)) = self.tokens.last() {
                        if touches && word.chars().all(|letter| letter.is_ascii_digit()) {
                            self.tokens.pop();
                        }
                    }
                    continue;
                }
                _ => {
                    let word = self.word();
                    if is_delimiter {
                        heredocs.push(word);
                        is_delimiter = false;
                        continue;
                    }
                    if is_target {
                        is_target = false;
                        continue;
                    }
                    Token::Word(word)
                }
            };
            is_target = false;
            self.tokens.push((token, line));
        }
    }

    fn skip_heredoc(&mut self, end: &str) {
        while self.peek(0).is_some() {
            let mut line = String::new();
            while let Some(letter) = self.next() {
                if letter == '\n' {
                    break;
                }
                line.push(letter);
            }
            if line.trim() == end {
                break;
            }
        }
    }

    fn word(&mut self) -> String {
        let mut word = String::new();
        while let Some(letter) = self.peek(0) {
            match letter {
                ' ' | '\t' | '\r' | '\n' | ';' | '|' | ')' => break,
                '(' => break,
                '&' => break,
                '<' | '>' if self.peek(1) == Some('(') => {
                    self.next();
                    self.next();
                    self.substitution(')', &mut word);
                }
                '<' | '>' => break,
                '\\' => {
                    self.next();
                    match self.next() {
                        Some('\n') | None => {}
                        Some(letter) => word.push(letter),
                    }
                }
                '\'' => {
                    self.next();
                    while let Some(letter) = self.next().filter(|letter| *letter != '\'') {
                        word.push(letter);
                    }
                }
                '"' => {
                    self.next();
                    self.quoted(&mut word);
                }
                _ => self.plain(&mut word),
            }
        }
        word
    }

    fn quoted(&mut self, word: &mut String) {
        while let Some(letter) = self.peek(0) {
            match letter {
                '"' => {
                    self.next();
                    return;
                }
                '\\' => {
                    self.next();
                    if let Some(letter) = self.next() {
                        if !matches!(letter, '"' | '\\' | '$' | '`' | '\n') {
                            word.push('\\');
                        }
                        if letter != '\n' {
                            word.push(letter);
                        }
                    }
                }
                _ => self.plain(word),
            }
        }
    }

    /// One letter, or everything in a `$(..)`, a `` `..` ``, a `${..}` or a `{{..}}`.
    fn plain(&mut self, word: &mut String) {
        let Some(letter) = self.next() else { return };
        word.push(letter);
        match (letter, self.peek(0)) {
            ('$', Some('(')) => {
                self.next();
                word.push('(');
                self.substitution(')', word);
            }
            ('$', Some('{')) => {
                self.next();
                word.push('{');
                self.braces(word);
            }
            ('{', Some('{')) => {
                self.next();
                word.push('{');
                self.braces(word);
                if self.peek(0) == Some('}') {
                    self.next();
                    word.push('}');
                }
            }
            ('`', _) => self.substitution('`', word),
            _ => {}
        }
    }

    fn braces(&mut self, word: &mut String) {
        let mut depth = 1;
        while let Some(letter) = self.next() {
            word.push(letter);
            match letter {
                '{' => depth += 1,
                '}' => depth -= 1,
                _ => {}
            }
            if depth == 0 {
                return;
            }
        }
    }

    fn substitution(&mut self, end: char, word: &mut String) {
        let line = self.line;
        let mut script = String::new();
        let mut depth = 1;
        while let Some(letter) = self.next() {
            if letter == end {
                depth -= 1;
            } else if letter == '(' {
                depth += 1;
            }
            if depth == 0 || (end == '`' && letter == end) {
                break;
            }
            script.push(letter);
        }
        word.push_str(&script);
        word.push(end);
        self.nested.push((script, line));
    }
}

type Tokens = std::iter::Peekable<std::vec::IntoIter<(Token, usize)>>;

/// The commands up to the end of the group that they are in.
fn parse(tokens: &mut Tokens) -> Vec<Item> {
    let mut items: Vec<Item> = Vec::new();
    let mut words: Vec<String> = Vec::new();
    let mut start = 0;
    let mut depth = 0_usize;
    let mut is_function = false;
    let mut ends = |items: &mut Vec<Item>, words: &mut Vec<String>, line, join| {
        let found = std::mem::take(words);
        if found.is_empty() {
            // What joins a group to the next command comes after its end.
            if let Some(last) = items.last_mut().filter(|last| last.join == Join::End) {
                last.join = join;
            }
            return;
        }
        let (words, doubt) = without_keywords(found, &mut depth);
        items.push(Item {
            part: Part::Simple { words, line, doubt },
            join,
        });
    };
    while let Some((token, line)) = tokens.next() {
        match token {
            Token::Join(join) => ends(&mut items, &mut words, start, join),
            Token::Close => {
                ends(&mut items, &mut words, start, Join::End);
                return items;
            }
            Token::Word(word) if words.is_empty() && word == "}" => return items,
            Token::Word(word) if words.is_empty() && word == "{" => {
                items.push(Item {
                    part: Part::Group {
                        items: parse(tokens),
                        is_function: std::mem::take(&mut is_function),
                        is_apart: false,
                    },
                    join: Join::End,
                });
            }
            Token::Open if !words.is_empty() => {
                // `name()` declares a function. Its body follows.
                is_function = true;
                words.clear();
                parse(tokens);
            }
            Token::Open => items.push(Item {
                part: Part::Group {
                    items: parse(tokens),
                    is_function: false,
                    is_apart: true,
                },
                join: Join::End,
            }),
            Token::Word(word) => {
                if words.is_empty() {
                    start = line;
                }
                words.push(word);
            }
        }
    }
    ends(&mut items, &mut words, start, Join::End);
    items
}

fn without_keywords(words: Vec<String>, depth: &mut usize) -> (Vec<String>, Option<&'static str>) {
    let mut doubt = None;
    let mut words = words.into_iter().peekable();
    while let Some(word) = words.peek() {
        match word.as_str() {
            "if" | "while" | "until" => *depth += 1,
            "for" | "case" | "select" => {
                *depth += 1;
                return (Vec::new(), None);
            }
            "fi" | "done" | "esac" => {
                *depth = depth.saturating_sub(1);
                return (Vec::new(), None);
            }
            "then" | "else" | "elif" | "do" => {}
            "!" => doubt = Some("its result is turned around"),
            _ => break,
        }
        words.next();
    }
    (words.collect(), doubt.or((*depth > 0).then_some(BRANCH)))
}

struct Walk {
    shell: Shell,
    exported: Vec<(String, String)>,
    folder: Option<String>,
    found: Vec<Command>,
}

impl Walk {
    fn items(&mut self, items: &[Item], outer: Force, is_last: bool) {
        let mut start = 0;
        while start < items.len() {
            let ends = |item: &Item| matches!(item.join, Join::End | Join::Background);
            let end = items[start..]
                .iter()
                .position(ends)
                .map_or(items.len(), |at| start + at + 1);
            let is_last = is_last && items[end..].iter().all(is_nothing);
            let list = &items[start..end];
            for (at, item) in list.iter().enumerate() {
                let force = outer.max(self.force(list, at, is_last));
                self.part(&item.part, force, is_last && at + 1 == list.len());
            }
            start = end;
        }
    }

    /// What the failure of one command does to the list that it is in.
    fn force(&self, list: &[Item], at: usize, is_last: bool) -> Force {
        let pipe = list[at..].iter().take_while(|item| item.join == Join::Pipe);
        let end = at + pipe.count();
        let after = &list[end.min(list.len() - 1)..];
        let mut force = Force::Stops;
        if list[at].join == Join::Pipe && !self.shell.pipefail {
            force = Force::Doubtful("it is in a pipe, which takes the result of its last command");
        }
        if list[..at].iter().any(|item| item.join == Join::Or) {
            force = force.max(Force::Doubtful(AFTER_OR));
        }
        if list
            .last()
            .is_some_and(|item| item.join == Join::Background)
        {
            force = force.max(Force::Doubtful("it runs in the background"));
        }
        let or = after.iter().position(|item| item.join == Join::Or);
        let then = match or.and_then(|or| after.get(or + 1)) {
            Some(other) => match first_word(&other.part) {
                Some("true" | ":" | "echo" | "printf") => {
                    Force::Passes("a || after it lets a failure through")
                }
                Some("exit" | "return" | "false") => Force::Stops,
                _ => Force::Doubtful("a || after it handles a failure"),
            },
            None if is_last => Force::Stops,
            None if !self.shell.stops => Force::Passes(NOT_LAST),
            None if after.len() > 1 => {
                Force::Doubtful("a shell goes on when a command before && fails")
            }
            None => Force::Stops,
        };
        force.max(then)
    }

    fn part(&mut self, part: &Part, force: Force, is_last: bool) {
        let (words, line, doubt) = match part {
            Part::Group {
                items,
                is_function,
                is_apart,
            } => {
                let own = if *is_function {
                    Force::Doubtful(BRANCH)
                } else {
                    Force::Stops
                };
                let folder = self.folder.clone();
                self.items(items, force.max(own), is_last);
                if *is_apart || *is_function {
                    self.folder = folder;
                }
                return;
            }
            Part::Simple { words, line, doubt } => (words, *line, *doubt),
        };
        let is_setting = |word: &&String| {
            word.split_once('=').is_some_and(|(name, _)| {
                !name.is_empty() && name.chars().all(|c| c == '_' || c.is_ascii_alphanumeric())
            })
        };
        let settings = words.iter().take_while(is_setting);
        let own: Vec<(String, String)> = settings.filter_map(|word| split(word)).collect();
        let words = &words[own.len()..];
        match words.first().map(String::as_str) {
            None => {}
            Some("export") => self
                .exported
                .extend(words.iter().filter_map(|word| split(word))),
            Some("set") => self.set(&words[1..]),
            Some(_) => self.found.push(Command {
                words: words.to_vec(),
                env: self.exported.iter().cloned().chain(own).collect(),
                line,
                folder: self.folder.clone(),
                force: force.max(doubt.map_or(Force::Stops, Force::Doubtful)),
            }),
        }
        self.go(
            words,
            doubt.is_none() && !matches!(force, Force::Doubtful(BRANCH | AFTER_OR)),
        );
    }

    /// Follow a `cd`. Nobody can tell where one leads that may not run.
    fn go(&mut self, words: &[String], is_sure: bool) {
        match words.first().map(String::as_str) {
            Some("cd" | "pushd") => {
                let target = words[1..].iter().find(|word| !word.starts_with('-'));
                self.folder = target
                    .filter(|_| is_sure)
                    .and_then(|target| gone_to(self.folder.as_deref(), target));
            }
            Some("popd") => self.folder = None,
            _ => {}
        }
    }

    fn set(&mut self, words: &[String]) {
        for word in words {
            let is_on = word.starts_with('-');
            if word == "pipefail" {
                self.shell.pipefail = !words.iter().any(|word| word == "+o");
            } else if (is_on || word.starts_with('+')) && word.contains('e') {
                self.shell.stops = is_on;
            }
        }
    }
}

/// Where a `cd` leads to. Some paths are known to be the root of the repository.
fn gone_to(from: Option<&str>, target: &str) -> Option<String> {
    let roots = [
        "$GITHUB_WORKSPACE",
        "${GITHUB_WORKSPACE}",
        "${{ github.workspace }}",
        "$(git rev-parse --show-toplevel)",
    ];
    if let Some(rest) = roots.iter().find_map(|root| target.strip_prefix(root)) {
        return Some(format!("/{}", rest.trim_start_matches('/')));
    }
    if target.starts_with(['/', '~']) || target.contains(['$', '`']) || target.contains("{{") {
        return None;
    }
    Some(format!("{}/{target}", from?.trim_end_matches('/')))
}

fn split(setting: &str) -> Option<(String, String)> {
    let (name, value) = setting.split_once('=')?;
    Some((name.to_string(), value.to_string()))
}

fn first_word(part: &Part) -> Option<&str> {
    match part {
        Part::Simple { words, .. } => words.first().map(String::as_str),
        // `|| { echo ..; exit 1; }` stops as `|| exit 1` does.
        Part::Group { items, .. } => items.last().and_then(|item| first_word(&item.part)),
    }
}

fn is_nothing(item: &Item) -> bool {
    matches!(&item.part, Part::Simple { words, .. } if words.is_empty())
}

#[cfg(test)]
mod tests {
    use super::{commands, Force, Shell};

    const STOPS: Shell = Shell {
        stops: true,
        pipefail: false,
    };
    const GOES_ON: Shell = Shell {
        stops: false,
        pipefail: false,
    };

    fn said(script: &str, shell: Shell) -> Vec<String> {
        commands(script, shell)
            .iter()
            .map(|command| {
                let mark = match command.force {
                    Force::Stops => "",
                    Force::Doubtful(_) => "?",
                    Force::Passes(_) => "-",
                };
                format!("{mark}{}:{}", command.line, command.words.join(" "))
            })
            .collect()
    }

    #[test]
    fn a_command_is_not_its_mention() {
        let script =
            "# cargo audit\necho \"cargo audit\" # cargo audit\ncat > x <<'EOF'\ncargo audit\n\
                      EOF\ncargo \\\n  deny check 2>&1 >log\n";
        assert_eq!(
            said(script, STOPS),
            ["2:echo cargo audit", "3:cat", "6:cargo deny check"]
        );
    }

    #[test]
    fn a_failure_counts_when_the_script_ends_on_it() {
        for (script, expected) in [
            ("a\nb", ["1:a", "2:b"]),
            ("a && b", ["1:a", "1:b"]),
            ("a || true\nb", ["-1:a", "?1:true"]),
            ("a || exit 1", ["1:a", "?1:exit 1"]),
            ("a | b", ["?1:a", "1:b"]),
            ("set -o pipefail; a | b", ["1:a", "1:b"]),
            ("set -euo pipefail\na | b", ["2:a", "2:b"]),
            ("a &\nb", ["?1:a", "2:b"]),
            ("(cd x && a)", ["1:cd x", "1:a"]),
            ("(a; b) || true", ["-1:a", "-1:b"]),
            ("a && b || { echo no; exit 1; }", ["1:a", "1:b"]),
            ("set +e\na\nb", ["-2:a", "3:b"]),
            ("if a; then b; fi", ["?1:a", "?1:b"]),
            ("f() { a; }\nb", ["?1:a", "2:b"]),
            ("for x in 1 2; do a; done\nb", ["?1:a", "2:b"]),
            ("! a\nb", ["?1:a", "2:b"]),
        ] {
            let found = said(script, STOPS);
            assert_eq!(found[..2], expected, "{script}");
        }
    }

    #[test]
    fn a_shell_that_goes_on_counts_only_the_last_command() {
        assert_eq!(said("a; b", GOES_ON), ["-1:a", "1:b"]);
        assert_eq!(said("cd x && a && b", GOES_ON), ["1:cd x", "1:a", "1:b"]);
        assert_eq!(said("set -e; a; b", GOES_ON), ["1:a", "1:b"]);
    }

    #[test]
    fn settings_in_front_and_exported_ones_belong_to_the_command() {
        let found = commands("export A=1\nRUSTFLAGS='-D warnings' cargo doc", STOPS);
        let pair = |name: &str, value: &str| (name.to_string(), value.to_string());
        assert_eq!(found[0].words, ["cargo", "doc"]);
        assert_eq!(
            found[0].env,
            [pair("A", "1"), pair("RUSTFLAGS", "-D warnings")]
        );
    }

    #[test]
    fn a_command_whose_output_is_used_is_in_doubt() {
        let script = "V=$(cargo audit)\ncargo test ${{ matrix.flags }} \"$(date)\"";
        assert_eq!(
            said(script, STOPS),
            [
                "2:cargo test ${{ matrix.flags }} $(date)",
                "?1:cargo audit",
                "?2:date"
            ]
        );
    }

    #[test]
    fn a_command_runs_where_the_last_cd_leads() {
        for (script, folder) in [
            ("run", Some(".")),
            ("cd a/b && run", Some("./a/b")),
            ("cd a\ncd ../b || exit 1\nrun", Some("./a/../b")),
            ("(cd a && make); run", Some(".")),
            ("{ cd a; }; run", Some("./a")),
            ("cd \"$GITHUB_WORKSPACE/a\"; run", Some("/a")),
            ("cd $(git rev-parse --show-toplevel); run", Some("/")),
            ("cd $DIR; run", None),
            ("cd /tmp; run", None),
            ("if x; then cd a; fi; run", None),
        ] {
            let found = commands(script, STOPS);
            assert_eq!(
                found
                    .iter()
                    .rfind(|c| c.words == ["run"])
                    .unwrap()
                    .folder
                    .as_deref(),
                folder,
                "{script}"
            );
        }
    }
}
