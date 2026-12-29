//! What a `deny.toml` says about advisories.

use toml::Spanned;
use toml::de::{DeTable, DeValue};

/// The names that `cargo deny` looks for in a folder, in its order. It takes the first that
/// it finds in the folder of the `Cargo.toml`, and then in each one above it.
pub const NAMES: [&str; 4] = [
    "deny.toml",
    ".deny.toml",
    ".cargo/deny.toml",
    ".config/deny.toml",
];

/// The kinds of advisory that `cargo deny` looks for only in the direct dependencies, unless
/// the setting of the same name is `all`.
pub const KINDS: [&str; 2] = ["unmaintained", "unsound"];

/// How far `cargo deny` looks for one kind of advisory.
#[derive(Debug, PartialEq, Eq)]
pub struct Reach {
    pub kind: &'static str,
    /// What the setting is, if it is there.
    pub value: Option<String>,
    /// The line of the setting, or else of `[advisories]`. Zero when neither is there.
    pub line: usize,
}

impl Reach {
    /// Does such a crate count, wherever it is in the graph?
    pub fn is_whole_graph(&self) -> bool {
        self.value.as_deref() == Some("all")
    }
}

/// The `[advisories]` of one file. Every line is one-based.
#[derive(Debug, PartialEq, Eq)]
pub struct Advisories {
    /// One for each of `KINDS`, in that order.
    pub reaches: [Reach; 2],
    /// The entries of `ignore` that give no reason, each with its line.
    pub without_a_reason: Vec<(String, usize)>,
}

impl Advisories {
    /// Read them from the text of the file, or say why that is not possible.
    pub fn read(text: &str) -> Result<Self, String> {
        let document = DeTable::parse(text).map_err(|fault| fault.message().to_string())?;
        let line_of = |at: usize| 1 + text[..at].matches('\n').count();
        let mut found = Self {
            reaches: KINDS.map(|kind| Reach {
                kind,
                value: None,
                line: 0,
            }),
            without_a_reason: Vec::new(),
        };
        let Some((name, advisories)) = document.get_ref().get_key_value("advisories") else {
            return Ok(found);
        };
        for reach in &mut found.reaches {
            reach.line = line_of(name.span().start);
        }
        let Some(advisories) = advisories.get_ref().as_table() else {
            return Ok(found);
        };
        for reach in &mut found.reaches {
            if let Some((name, value)) = advisories.get_key_value(reach.kind) {
                reach.line = line_of(name.span().start);
                let value = value.get_ref();
                let value = value.as_str().unwrap_or(value.type_str());
                reach.value = Some(value.to_string());
            }
        }
        let ignored = advisories
            .get("ignore")
            .and_then(|ignored| ignored.get_ref().as_array());
        for entry in ignored.into_iter().flat_map(|entries| entries.iter()) {
            if !has_reason(entry.get_ref()) && !has_comment(text, entry) {
                let line = line_of(entry.span().start);
                found
                    .without_a_reason
                    .push((name_of(entry.get_ref()), line));
            }
        }
        Ok(found)
    }

    /// Does each kind of advisory count, wherever the crate is in the graph?
    pub fn look_at_the_whole_graph(&self) -> bool {
        self.reaches.iter().all(Reach::is_whole_graph)
    }
}

fn has_reason(entry: &DeValue<'_>) -> bool {
    let reason = entry.get("reason").and_then(|it| it.get_ref().as_str());
    reason.is_some_and(|reason| !reason.trim().is_empty())
}

/// What the entry is about: an advisory, or a crate that was yanked.
fn name_of(entry: &DeValue<'_>) -> String {
    let inner = ["id", "crate", "name"]
        .iter()
        .find_map(|key| entry.get(*key)?.get_ref().as_str());
    let name = entry.as_str().or(inner);
    name.unwrap_or("an entry").to_string()
}

/// Is there a comment behind the entry on its line, or on the line directly above it?
fn has_comment(text: &str, entry: &Spanned<DeValue<'_>>) -> bool {
    let span = entry.span();
    let behind = text[span.end..].lines().next().unwrap_or_default();
    let above = text[..span.start].rsplit('\n').nth(1).unwrap_or_default();
    let above = above.trim_start().strip_prefix('#');
    comment_in(behind).or(above).is_some_and(says_something)
}

/// The comment in the rest of a line. A `#` in a string starts none.
fn comment_in(rest: &str) -> Option<&str> {
    let mut quote = None;
    let mut is_escaped = false;
    for (at, letter) in rest.char_indices() {
        match (quote, letter) {
            _ if is_escaped => is_escaped = false,
            (Some('"'), '\\') => is_escaped = true,
            (Some(open), _) if open == letter => quote = None,
            (None, '"' | '\'') => quote = Some(letter),
            (None, '#') => return Some(&rest[at + 1..]),
            _ => {}
        }
    }
    None
}

/// An empty comment gives no reason. Neither does an entry that is commented out, as in the
/// file that `cargo deny init` writes.
fn says_something(comment: &str) -> bool {
    let comment = comment.trim_start_matches('#').trim();
    !comment.is_empty() && !comment.starts_with(['"', '\'', '{'])
}

#[cfg(test)]
mod tests {
    use super::Advisories;

    fn setting(text: &str) -> (Option<String>, usize) {
        let [unmaintained, _] = Advisories::read(text).unwrap().reaches;
        (unmaintained.value, unmaintained.line)
    }

    #[test]
    fn each_kind_of_advisory_has_its_own_setting() {
        let text = "[advisories]\nunsound = \"all\"\nunmaintained = \"none\"";
        let found = Advisories::read(text).unwrap();
        let read = found.reaches.each_ref();
        assert_eq!(
            read.map(|reach| (reach.kind, reach.value.as_deref(), reach.line)),
            [
                ("unmaintained", Some("none"), 3),
                ("unsound", Some("all"), 2)
            ]
        );
        assert!(!found.look_at_the_whole_graph());
        let both = "advisories = { unmaintained = \"all\", unsound = \"all\" }";
        assert!(Advisories::read(both).unwrap().look_at_the_whole_graph());
    }

    #[test]
    fn the_setting_for_unmaintained_crates_has_its_line() {
        for (text, value, line) in [
            ("[advisories]\nunmaintained = \"all\"", Some("all"), 2),
            ("\nadvisories.unmaintained = \"none\"", Some("none"), 2),
            ("[advisories]\nunmaintained = true", Some("boolean"), 2),
            ("[bans]\n\n[advisories]\nversion = 2", None, 3),
            ("[bans]\n# unmaintained = \"all\"", None, 0),
            ("[bans]\nunmaintained = \"all\"", None, 0),
            ("", None, 0),
        ] {
            let value = value.map(str::to_string);
            assert_eq!(setting(text), (value, line), "{text}");
        }
        assert!(Advisories::read("[advisories").is_err());
    }

    /// The lines of the entries without a reason.
    fn unexplained(ignore: &str) -> Vec<usize> {
        let text = format!("[advisories]\nignore = {ignore}\n");
        let found = Advisories::read(&text).unwrap().without_a_reason;
        found.into_iter().map(|(_, line)| line).collect()
    }

    #[test]
    fn a_reason_is_in_the_table_behind_the_entry_or_directly_above_it() {
        for ignore in [
            "[]",
            "[{ id = \"R-1\", reason = \"why\" }]",
            "[\"R-1\"] # why",
            "[\n  \"R-1\", # why\n  # why\n  \"R-2\",\n]",
            "[\n  { id = \"R-1\" }, # why\n]",
            "[\n  \"R-1\", \"R#2\", # why\n]",
        ] {
            assert_eq!(unexplained(ignore), [0; 0], "{ignore}");
        }
    }

    #[test]
    fn an_entry_without_a_reason_is_found_at_its_line() {
        for (ignore, lines) in [
            ("[\"R-1\"]", &[2][..]),
            (
                "[\n  \"R-1\",\n  { id = \"R-2\", reason = \" \" },\n]",
                &[3, 4],
            ),
            // The comment is about the first one, and there is an empty line in between.
            ("[\n  # why\n  \"R-1\",\n  \"R-2\",\n]", &[5]),
            ("[\n  # why\n\n  \"R-1\",\n]", &[5]),
            ("[\n  \"R-1\", # why\n  \"R-2\",\n]", &[4]),
            ("[\n  \"R-1\", \"R#2\",\n]", &[3, 3]),
            ("[\n  \"R-1\", #\n  #\"R-0\",\n  \"R-2\",\n]", &[3, 5]),
        ] {
            assert_eq!(unexplained(ignore), lines, "{ignore}");
        }
    }

    #[test]
    fn an_ignored_entry_is_named() {
        let text = "[advisories]\nignore = [\"R-1\", { id = \"R-2\" }, { crate = \"a@1\" }]";
        let found = Advisories::read(text).unwrap().without_a_reason;
        let names: Vec<&str> = found.iter().map(|(name, _)| name.as_str()).collect();
        assert_eq!(names, ["R-1", "R-2", "a@1"]);
    }
}
