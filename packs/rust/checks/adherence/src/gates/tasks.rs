//! The recipes of a `Makefile` or a `justfile`, as far as they are plain.
//!
//! A file with an include, a condition or a pattern gives nothing, and so does a recipe in
//! another language than the shell. The caller then says that it cannot follow the task.

use std::collections::BTreeMap;

/// One task.
#[derive(Clone, Debug, Default, PartialEq, Eq)]
pub struct Task {
    /// The tasks that run before it.
    pub needs: Vec<String>,
    /// Its lines, each with its number.
    pub lines: Vec<(usize, String)>,
}

/// Every task of a file.
#[derive(Debug, Default, PartialEq, Eq)]
pub struct Tasks {
    /// The one that runs when none is named.
    pub first: Option<String>,
    tasks: BTreeMap<String, Task>,
}

impl Tasks {
    /// A task by its name.
    pub fn get(&self, name: &str) -> Option<&Task> {
        self.tasks.get(name)
    }

    /// Read a `Makefile`.
    pub fn of_makefile(text: &str) -> Option<Self> {
        let refuses = [
            "include ",
            "-include ",
            "sinclude ",
            "ifeq",
            "ifneq",
            "ifdef",
            "ifndef",
            "define ",
            ".ONESHELL",
            ".SHELLFLAGS",
            "SHELL",
            "$(eval",
            "vpath",
        ];
        let mut read = Self::default();
        let mut variables = Vec::new();
        let mut current: Vec<String> = Vec::new();
        for (number, line) in joined(text) {
            if let Some(command) = line.strip_prefix('\t') {
                for name in &current {
                    let task = read.tasks.entry(name.clone()).or_default();
                    let command = expand(command, &variables, "$(", ")");
                    let command = expand(&command, &variables, "${", "}").replace("$$", "$");
                    task.lines.push((number, command));
                }
                continue;
            }
            if line.trim().is_empty() || line.starts_with('#') {
                continue;
            }
            if refuses.iter().any(|word| line.starts_with(word)) || line.contains("$(eval") {
                return None;
            }
            if let Some((name, value)) = assignment(&line, &[":=", "?=", "+=", "="]) {
                variables.push((name, value));
                continue;
            }
            let (names, needs) = line.split_once(':')?;
            if names.contains('%') || needs.starts_with(':') {
                return None;
            }
            let needs = needs.split('#').next().unwrap_or_default();
            let (needs, inline) = needs.split_once(';').unwrap_or((needs, ""));
            current = names.split_whitespace().map(str::to_string).collect();
            for name in &current {
                if read.first.is_none() && !name.starts_with('.') {
                    read.first = Some(name.clone());
                }
                let task = read.tasks.entry(name.clone()).or_default();
                let needs = needs.split_whitespace().filter(|word| *word != "|");
                task.needs.extend(needs.map(str::to_string));
                if !inline.trim().is_empty() {
                    task.lines.push((number, inline.trim().to_string()));
                }
            }
        }
        Some(read)
    }

    /// Read a `justfile`.
    pub fn of_justfile(text: &str) -> Option<Self> {
        let mut read = Self::default();
        let mut variables = Vec::new();
        let mut current = None;
        for (number, line) in joined(text) {
            if line.trim().is_empty() || line.starts_with('#') || line.starts_with('[') {
                continue;
            }
            if line.starts_with([' ', '\t']) {
                let task = read.tasks.get_mut(current.as_ref()?)?;
                let command = line.trim();
                if task.lines.is_empty() && command.starts_with("#!") {
                    return None;
                }
                let command = expand(command, &variables, "{{", "}}");
                task.lines.push((number, command));
                continue;
            }
            if ["import", "mod ", "set shell", "set windows"]
                .iter()
                .any(|word| line.starts_with(word))
            {
                return None;
            }
            if line.starts_with("set ") {
                continue;
            }
            let line = line.strip_prefix("export ").unwrap_or(&line);
            if let Some(alias) = line.strip_prefix("alias ") {
                let (name, target) = assignment(alias, &[":="])?;
                let task = Task {
                    needs: vec![target],
                    lines: Vec::new(),
                };
                read.tasks.insert(name, task);
                continue;
            }
            if let Some((name, value)) = assignment(line, &[":="]) {
                variables.push((name, value));
                continue;
            }
            let (head, needs) = line.rsplit_once(':')?;
            if needs.contains(['(', '"', '\'']) {
                return None;
            }
            let name = head.split_whitespace().next()?;
            let name = name.trim_start_matches('@').to_string();
            let needs = needs.split('#').next().unwrap_or_default();
            let needs = needs.split_whitespace().filter(|word| *word != "&&");
            let task = Task {
                needs: needs.map(str::to_string).collect(),
                lines: Vec::new(),
            };
            read.first.get_or_insert_with(|| name.clone());
            read.tasks.insert(name.clone(), task);
            current = Some(name);
        }
        Some(read)
    }
}

/// The lines, with those that end in a backslash put together.
fn joined(text: &str) -> Vec<(usize, String)> {
    let mut found: Vec<(usize, String)> = Vec::new();
    let mut goes_on = false;
    for (index, line) in text.lines().enumerate() {
        let (part, more) = match line.strip_suffix('\\') {
            Some(part) => (part, true),
            None => (line, false),
        };
        match found.last_mut().filter(|_| goes_on) {
            Some((_, whole)) => {
                whole.push(' ');
                whole.push_str(part.trim_start());
            }
            None => found.push((index + 1, part.to_string())),
        }
        goes_on = more;
    }
    found
}

fn assignment(line: &str, operators: &[&str]) -> Option<(String, String)> {
    let (at, operator) = operators
        .iter()
        .filter_map(|operator| Some((line.find(operator)?, *operator)))
        .min_by_key(|(at, operator)| (*at, usize::MAX - operator.len()))?;
    let name = line[..at].trim();
    let is_name = !name.is_empty()
        && name
            .chars()
            .all(|c| c == '_' || c == '-' || c.is_ascii_alphanumeric());
    let value = line[at + operator.len()..].trim();
    is_name.then(|| {
        (
            name.to_string(),
            value.trim_matches(['"', '\'']).to_string(),
        )
    })
}

/// Put in the values of plain variables. What is left has no value here.
fn expand(text: &str, variables: &[(String, String)], open: &str, close: &str) -> String {
    variables
        .iter()
        .rev()
        .fold(text.to_string(), |text, (name, value)| {
            text.replace(&format!("{open}{name}{close}"), value)
                .replace(&format!("{open} {name} {close}"), value)
        })
}

#[cfg(test)]
mod tests {
    use super::Tasks;

    fn lines(tasks: &Tasks, name: &str) -> Vec<String> {
        let lines = &tasks.get(name).unwrap().lines;
        lines
            .iter()
            .map(|(at, line)| format!("{at}:{line}"))
            .collect()
    }

    #[test]
    fn a_plain_makefile_is_read() {
        let text = "CARGO ?= cargo\n.PHONY: ci\nci: lint test ## All\n\nlint:\n\t@$(CARGO) clippy \\\n\t  --all\n\
                    test:\n\techo $$HOME\n";
        let tasks = Tasks::of_makefile(text).unwrap();
        assert_eq!(tasks.first.as_deref(), Some("ci"));
        assert_eq!(tasks.get("ci").unwrap().needs, ["lint", "test"]);
        assert_eq!(lines(&tasks, "lint"), ["6:@cargo clippy  --all"]);
        assert_eq!(lines(&tasks, "test"), ["9:echo $HOME"]);
    }

    #[test]
    fn a_plain_justfile_is_read() {
        let text = "flags := '--all'\nset dotenv-load\n\n# Everything\ndefault: lint\n\n[private]\n@lint \
                    level='x': fmt\n    cargo clippy {{flags}}\nfmt:\n    -cargo fmt --check\nalias l := lint\n";
        let tasks = Tasks::of_justfile(text).unwrap();
        assert_eq!(tasks.first.as_deref(), Some("default"));
        assert_eq!(tasks.get("lint").unwrap().needs, ["fmt"]);
        assert_eq!(lines(&tasks, "lint"), ["9:cargo clippy --all"]);
        assert_eq!(lines(&tasks, "fmt"), ["11:-cargo fmt --check"]);
        assert_eq!(tasks.get("l").unwrap().needs, ["lint"]);
    }

    #[test]
    fn a_file_that_decides_something_gives_nothing() {
        for text in [
            "include x.mk",
            "ifeq ($(A),b)\nendif",
            "%.o: %.c\n\tcc",
            "a:: b",
        ] {
            assert_eq!(Tasks::of_makefile(text), None, "{text}");
        }
        for text in [
            "import 'x.just'",
            "a:\n  #!/usr/bin/env python3\n  x",
            "a: (b 'c')",
        ] {
            assert_eq!(Tasks::of_justfile(text), None, "{text}");
        }
    }
}
