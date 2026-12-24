//! Does each public item have documentation, and does something build it?

use std::collections::{BTreeSet, HashSet};
use std::path::Path;
use std::sync::LazyLock;

use regex::Regex;
use serde_json::json;

use super::paths;
use crate::facts::{Item, Kind, Visibility};
use crate::gates::Gates;
use crate::refusal::Refusal;
use crate::tree::SourceTree;
use crate::verdict::Verdict;
use crate::words::{fixed, WORD};
use crate::workspace::Workspace;

const WORKFLOWS: &str = ".github/workflows";

/// Where else a project says what its gates run.
const GATE_FILES: [&str; 4] = [".gitlab-ci.yml", ".hone-gates.json", "Makefile", "justfile"];

static CARGO_DOC: LazyLock<Regex> = LazyLock::new(|| {
    fixed(&format!(
        r"(^|[^{WORD}])cargo\s+(\+\S+\s+)?doc([^{WORD}]|$)"
    ))
});

/// A file that says what the gates of a project run.
pub struct GateFile {
    path: String,
    text: String,
}

/// Read the gate files of the project in this folder.
pub fn gate_files(tree: &dyn SourceTree, root: &Path) -> Result<Vec<GateFile>, Refusal> {
    let workflows = tree
        .entries(&root.join(WORKFLOWS))
        .into_iter()
        .map(|entry| entry.name)
        .filter(|name| name.ends_with(".yml") || name.ends_with(".yaml"))
        .map(|name| format!("{WORKFLOWS}/{name}"));
    let mut found = Vec::new();
    for path in workflows.chain(GATE_FILES.map(String::from)) {
        let place = root.join(&path);
        let unreadable = |fault: String| Refusal::Unreadable(place.display().to_string(), fault);
        if tree.is_folder(&place) {
            return Err(unreadable("it is a folder".to_string()));
        }
        let text = tree
            .read(&place)
            .map_err(|fault| unreadable(fault.to_string()))?;
        if let Some(text) = text {
            let text = String::from_utf8_lossy(&text).into_owned();
            found.push(GateFile { path, text });
        }
    }
    Ok(found)
}

/// The gates above the folder of the project that build its documentation.
pub fn gates_above(gates: &Gates) -> impl Iterator<Item = GateFile> + '_ {
    let runs = gates.search(|run| run.is("doc") && run.at.place.is_above());
    runs.sure.into_iter().map(|run| GateFile {
        path: run.at.place.label(),
        text: run.text(),
    })
}

impl GateFile {
    /// Does it run `cargo doc`, apart from lines that are comments?
    fn builds_documentation(&self) -> bool {
        self.text
            .split(is_line_end)
            .filter(|line| !line.trim_start().starts_with('#'))
            .any(|line| CARGO_DOC.is_match(line))
    }
}

fn is_line_end(letter: char) -> bool {
    matches!(
        letter,
        '\n'..='\r' | '\u{1c}'..='\u{1e}' | '\u{85}' | '\u{2028}' | '\u{2029}'
    )
}

/// Judge the workspace. `inherited` has the public items that were there before the
/// work that is judged.
pub fn check(workspace: &Workspace, gates: &[GateFile], inherited: &BTreeSet<String>) -> Verdict {
    // `pub mod card;` carries no doc comment of its own: rustdoc takes the documentation
    // of the module from the `//!` at the top of the file it loads.
    let documented_files = paths(
        workspace
            .production()
            .filter(|module| !module.facts.crate_doc.trim().is_empty()),
    );
    let known: HashSet<&str> = documented_files.iter().copied().collect();

    let mut public = Vec::new();
    let mut undocumented = Vec::new();
    let mut locations = Vec::new();
    for module in workspace.production() {
        for item in module.production_items().filter(|item| needs_doc(item)) {
            let label = module.label_of(item);
            if inherited.contains(&label) {
                continue;
            }
            if !is_documented(item, &known) {
                undocumented.push(label.clone());
                locations.push(module.at(item.line));
            }
            public.push(label);
        }
    }

    let gates: BTreeSet<&str> = gates
        .iter()
        .filter(|gate| gate.builds_documentation())
        .map(|gate| gate.path.as_str())
        .collect();
    let shown = json!({
        "public_items": public,
        "undocumented_public_items": undocumented,
        "crate_documented_files": documented_files,
        "documentation_gates": gates,
        "inherited_from_skeleton": inherited,
    });
    if !undocumented.is_empty() {
        let fault = format!("{} public item(s) carry no doc comment", undocumented.len());
        return Verdict::refuted(shown, vec![fault], locations);
    }
    if public.is_empty() {
        let reason = "the project has no public items to document";
        return Verdict::not_applicable(shown, reason, Vec::new());
    }
    if gates.is_empty() {
        return Verdict::unproven(
            shown,
            vec![
                format!(
                    "each of the {} public item(s) carries a doc comment, and no workflow or \
                     gate file here runs cargo doc",
                    public.len()
                ),
                "A check cannot tell whether the documentation builds, or whether something \
                 else builds it."
                    .to_string(),
            ],
        );
    }
    Verdict::decided(true, shown, Vec::new(), Vec::new())
}

/// Externally visible only. `missing_docs` does not fire on `pub(crate)` and rustdoc
/// does not emit it, so demanding a doc comment there is stricter than the gate the
/// intent names.
fn needs_doc(item: &Item) -> bool {
    item.visibility == Visibility::Public
        && !matches!(item.kind, Kind::TraitFunction { .. } | Kind::Impl { .. })
}

fn is_documented(item: &Item, documented_files: &HashSet<&str>) -> bool {
    let loads_documentation = match &item.kind {
        Kind::Module { file: Some(file) } => documented_files.contains(file.as_str()),
        _ => false,
    };
    loads_documentation || !item.doc.trim().is_empty()
}

#[cfg(test)]
mod tests {
    use std::collections::BTreeSet;
    use std::path::Path;

    use serde_json::json;

    use super::{check, gate_files, GateFile};
    use crate::refusal::Refusal;
    use crate::testing::{krate, Written, ROOT};

    fn gate(text: &str) -> GateFile {
        GateFile {
            path: "Makefile".to_string(),
            text: text.to_string(),
        }
    }

    #[test]
    fn a_gate_runs_cargo_doc_outside_its_comments() {
        for text in [
            "docs:\n\tcargo doc --no-deps",
            "run: cargo +nightly  doc",
            "x;cargo doc",
        ] {
            assert!(gate(text).builds_documentation(), "{text}");
        }
        for text in [
            "  # cargo doc",
            "cargo docs",
            "mycargo doc",
            "cargo\ndoc",
            "",
        ] {
            assert!(!gate(text).builds_documentation(), "{text}");
        }
    }

    #[test]
    fn workflows_and_gate_files_are_read() {
        let tree = Written::new(&[
            (".github/workflows/ci.yml", ""),
            (".github/workflows/notes.md", ""),
            ("justfile", ""),
            ("ci.yml", ""),
        ]);
        let found = gate_files(&tree, Path::new(ROOT)).unwrap();
        let paths: Vec<&str> = found.iter().map(|gate| &*gate.path).collect();
        assert_eq!(paths, [".github/workflows/ci.yml", "justfile"]);
    }

    #[test]
    fn a_folder_with_the_name_of_a_gate_file_is_refused() {
        let tree = Written::new(&[("Makefile/part", "")]);
        let refusal = gate_files(&tree, Path::new(ROOT)).err();
        let fault = "it is a folder".to_string();
        let place = format!("{ROOT}/Makefile");
        assert_eq!(refusal, Some(Refusal::Unreadable(place, fault)));
    }

    fn undocumented(files: &[(&str, &str)], inherited: &[&str]) -> serde_json::Value {
        let inherited: BTreeSet<String> = inherited.iter().map(ToString::to_string).collect();
        let verdict = check(&krate(files), &[], &inherited).into_json();
        verdict["signals"]["undocumented_public_items"].clone()
    }

    #[test]
    fn only_what_others_can_name_needs_documentation() {
        let source = "/// Shown.\npub struct A;\npub struct B;\npub(crate) struct C;\nstruct D;";
        assert_eq!(
            undocumented(&[("src/lib.rs", source)], &[]),
            json!(["src/lib.rs::B"])
        );
        assert_eq!(
            undocumented(&[("src/lib.rs", source)], &["src/lib.rs::B"]),
            json!([])
        );
    }

    #[test]
    fn a_module_can_be_documented_in_its_own_file() {
        let files = [
            ("src/lib.rs", "pub mod shown;\npub mod bare;"),
            ("src/shown.rs", "//! Shown."),
            ("src/bare.rs", ""),
        ];
        assert_eq!(undocumented(&files, &[]), json!(["src/lib.rs::bare"]));
    }

    #[test]
    fn a_gate_that_builds_the_documentation_settles_it() {
        let workspace = krate(&[("src/lib.rs", "/// Shown.\npub struct A;")]);
        let none = BTreeSet::new();
        let followed =
            |gates: &[GateFile]| check(&workspace, gates, &none).into_json()["followed"].clone();
        assert_eq!(followed(&[gate("cargo doc")]), json!(true));
        assert_eq!(followed(&[]), json!(null));
    }
}
