//! What a project writes about itself, where it can say why it leaves something out.

use super::answer::Answer;
use crate::crates::own_files;
use crate::folder;
use crate::gates::{Gates, Search};
use crate::refusal::Refusal;
use crate::repository::Repository;
use crate::tree::EntryKind;
use crate::verdict::Place;

/// One such file.
pub struct Prose {
    /// Which one.
    pub place: Place,
    /// Its text, in lower case.
    pub text: String,
    /// Is it a file that says what the gates run?
    pub is_gate: bool,
}

/// Read the Markdown of a project, but not its history, and the files of its gates. Of a
/// folder above the project, only the Markdown directly in it.
pub fn prose(repository: &Repository<'_>, gates: &Gates) -> Result<Vec<Prose>, Refusal> {
    let is_prose = |name: &str| {
        let name = name.to_lowercase();
        name.ends_with(".md") && !name.starts_with("changelog")
    };
    let project = &repository.project;
    let own = own_files(repository.tree, &repository.root.join(project), is_prose);
    let mut paths: Vec<String> = own.iter().map(|path| folder::join(project, path)).collect();
    for above in folder::with_parents(project).skip(1) {
        let entries = repository.tree.entries(&repository.root.join(above));
        let files = entries
            .into_iter()
            .filter(|entry| entry.kind == EntryKind::File);
        let prose = files.filter(|entry| is_prose(&entry.name));
        paths.extend(prose.map(|entry| folder::join(above, &entry.name)));
    }
    paths.extend(gates.files.iter().cloned());
    paths.sort();
    paths.dedup();
    let mut found = Vec::new();
    for path in paths {
        if let Some(text) = repository.text(&path)? {
            let text = text.to_lowercase();
            let place = repository.place(&path, 0);
            let is_gate = gates.files.contains(&path);
            found.push(Prose {
                place,
                text,
                is_gate,
            });
        }
    }
    Ok(found)
}

/// Say what a search for an extra gate came to, as [`Answer::look`] does. When no gate runs
/// it and the project writes about it, that text can have the reason, so a person reads it.
pub fn look_or_read(
    answer: &mut Answer,
    gates: &Gates,
    search: &Search<'_>,
    what: &str,
    about: Vec<Place>,
) {
    if search.is_empty() && !about.is_empty() {
        let text = format!(
            "it is not seen that a gate runs {what}, and the project writes about it: is that \
             a good reason to leave it out?"
        );
        answer.question(text, about);
    } else {
        answer.look(gates, search, what);
    }
}

/// Where the project writes about one of these.
pub fn mentions(prose: &[Prose], words: &[&str]) -> Vec<Place> {
    let names = |file: &&Prose| words.iter().any(|word| file.text.contains(word));
    prose
        .iter()
        .filter(names)
        .map(|file| file.place.clone())
        .collect()
}

/// Where the project can say why it leaves one of these out. In a file of a gate only a
/// comment can: a command there says what is run.
pub fn reasons(prose: &[Prose], words: &[&str]) -> Vec<Place> {
    let names = |text: &str| words.iter().any(|word| text.contains(word));
    let comments = |line: &str| line.split_once('#').is_some_and(|(_, text)| names(text));
    prose
        .iter()
        .filter(|file| {
            if file.is_gate {
                file.text.lines().any(comments)
            } else {
                names(&file.text)
            }
        })
        .map(|file| file.place.clone())
        .collect()
}

#[cfg(test)]
mod tests {
    use super::{Prose, reasons};
    use crate::verdict::Place;

    #[test]
    fn a_command_is_no_reason_and_a_comment_can_be_one() {
        let count = |text: &str, is_gate| {
            let place = Place::file("a");
            let text = text.to_string();
            let prose = Prose {
                place,
                text,
                is_gate,
            };
            reasons(&[prose], &["miri"]).len()
        };
        assert_eq!(count("- run: cargo miri setup", true), 0);
        assert_eq!(
            count("- run: cargo test # miri has no such target", true),
            1
        );
        assert_eq!(count("we leave miri out", false), 1);
    }
}
