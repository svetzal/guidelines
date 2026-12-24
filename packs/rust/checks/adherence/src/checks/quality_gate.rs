//! Do the gates run each command of the default gate, or does the project write about the
//! ones that it leaves out?

use std::path::Path;

use serde_json::json;

use super::answer::Answer;
use super::zero_warnings::denies_warnings;
use crate::crates::own_files;
use crate::gates::{Cargo, Gates, Run};
use crate::refusal::Refusal;
use crate::tree::SourceTree;
use crate::verdict::{Place, Verdict};
use crate::workspace::Workspace;

/// One command of the default gate.
struct Part {
    what: &'static str,
    /// What a project writes when it says why it leaves the command out.
    words: &'static [&'static str],
}

const FORMAT: Part = Part {
    what: "cargo fmt --check",
    words: &["cargo fmt", "rustfmt"],
};
const CLIPPY: Part = Part {
    what: "cargo clippy with warnings denied",
    words: &["clippy"],
};
const TEST: Part = Part {
    what: "cargo test",
    words: &["cargo test", "nextest"],
};
const DOC: Part = Part {
    what: "cargo doc",
    words: &["cargo doc", "rustdoc"],
};
const COVERAGE: Part = Part {
    what: "cargo llvm-cov",
    words: &["llvm-cov", "tarpaulin", "coverage"],
};
const AUDIT: Part = Part {
    what: "cargo audit",
    words: &["cargo audit", "cargo-audit"],
};
const DENY: Part = Part {
    what: "cargo deny check",
    words: &["cargo deny", "cargo-deny"],
};

/// A file in which a project can say why it leaves something out.
pub struct Prose {
    path: String,
    text: String,
}

/// Read what a project writes about itself: its Markdown, but not its history, and the
/// files of its gates.
pub fn prose(tree: &dyn SourceTree, root: &Path, gates: &Gates) -> Result<Vec<Prose>, Refusal> {
    let is_prose = |name: &str| {
        let name = name.to_lowercase();
        name.ends_with(".md") && !name.starts_with("changelog")
    };
    let mut paths = own_files(tree, root, is_prose);
    paths.extend(gates.files.iter().cloned());
    let mut found = Vec::new();
    for path in paths {
        if let Some(text) = crate::gates::text_of(tree, root, &path)? {
            let text = text.to_lowercase();
            found.push(Prose { path, text });
        }
    }
    Ok(found)
}

/// Judge the project.
pub fn check(workspace: &Workspace, gates: &Gates, prose: &[Prose]) -> Verdict {
    let manifests = &workspace.manifests;
    let has_library = workspace.production().any(|module| {
        let declared = manifests.of(&module.package).library_path();
        module.path_in_package == declared.unwrap_or("src/lib.rs")
    });
    let has_tests = workspace.modules.iter().any(|module| {
        module.path_in_package.starts_with("tests/") || !module.facts.test_spans.is_empty()
    });
    let depends = workspace
        .packages()
        .any(|package| manifests.of(package).has_external_dependencies(manifests));

    let is = |subcommand: &'static str| move |cargo: &Cargo| cargo.is(subcommand);
    let mut answer = Answer::default();
    let mut left_out = Vec::new();
    let mut look = |part: &Part, applies: bool, fits: &dyn Fn(&Run) -> bool| {
        if !applies {
            return;
        }
        let search = gates.search(fits);
        let is_missing =
            search.sure.is_empty() && search.doubtful.is_empty() && gates.unseen().is_none();
        let mentions: Vec<Place> = prose
            .iter()
            .filter(|file| part.words.iter().any(|word| file.text.contains(word)))
            .map(|file| Place::file(&file.path))
            .collect();
        if is_missing {
            left_out.push(part.what);
        }
        if is_missing && !mentions.is_empty() {
            let text = format!(
                "no gate runs {}, and the project writes about it: does it say why it leaves it out?",
                part.what
            );
            answer.question(text, mentions);
        } else {
            answer.look(gates, &search, part.what);
        }
    };
    let by = |fits: &dyn Fn(&Cargo) -> bool, run: &Run| run.cargo.as_ref().is_some_and(fits);
    look(&FORMAT, true, &super::formatting::checks_format);
    look(&CLIPPY, true, &|run| {
        by(&is("clippy"), run) && denies_warnings(run, workspace, gates)
    });
    look(&TEST, true, &|run| by(&Cargo::tests, run));
    look(&DOC, has_library, &|run| {
        by(&is("doc"), run) || by(&is("rustdoc"), run)
    });
    look(&COVERAGE, has_tests, &|run| {
        by(&is("llvm-cov"), run) || by(&is("tarpaulin"), run)
    });
    look(&AUDIT, depends, &|run| by(&is("audit"), run));
    look(&DENY, depends, &|run| by(&is("deny"), run));

    let signals = json!({"gates": gates.signals(), "left_out": left_out});
    answer.into_verdict(
        signals,
        "A check cannot tell whether the commands pass, or whether a reason to leave one out \
         is a good one.",
    )
}

#[cfg(test)]
mod tests {
    use serde_json::json;

    use super::{check, Prose};
    use crate::testing::{gates, read};

    const ALL: [&str; 7] = [
        "cargo fmt --check",
        "cargo clippy -- -D warnings",
        "cargo test",
        "cargo doc",
        "cargo llvm-cov",
        "cargo audit",
        "cargo deny check",
    ];

    fn judged(source: (&str, &str), commands: &[&str], prose: &str) -> serde_json::Value {
        let manifest = "[package]\nname = \"a\"\n[dependencies]\nserde = \"1\"";
        let workspace = read(&[("Cargo.toml", manifest), source]).unwrap();
        let prose = Prose {
            path: "README.md".to_string(),
            text: prose.to_string(),
        };
        check(&workspace, &gates(commands), &[prose]).into_json()
    }

    const TESTED: (&str, &str) = ("src/lib.rs", "#[cfg(test)]\nmod tests {}");

    #[test]
    fn a_command_that_nothing_runs_or_mentions_is_a_fault() {
        assert_eq!(judged(TESTED, &ALL, "")["followed"], json!(null));
        for (index, missing) in ALL.iter().enumerate() {
            let mut commands = ALL.to_vec();
            commands.remove(index);
            // Coverage runs the tests too.
            let expected = if *missing == "cargo test" {
                json!(null)
            } else {
                json!(false)
            };
            assert_eq!(
                judged(TESTED, &commands, "")["followed"],
                expected,
                "{missing}"
            );
        }
    }

    #[test]
    fn a_command_that_the_project_writes_about_is_for_a_person() {
        let verdict = judged(TESTED, &ALL[..6], "we do not run cargo deny, because");
        assert_eq!(verdict["followed"], json!(null));
        assert_eq!(
            verdict["to_judge"][0]["locations"],
            json!([{"path": "README.md"}])
        );
    }

    #[test]
    fn a_program_without_tests_needs_no_documentation_and_no_coverage() {
        let commands = [ALL[0], ALL[1], ALL[2], ALL[5], ALL[6]];
        let verdict = judged(("src/main.rs", "fn main() {}"), &commands, "");
        assert_eq!(verdict["followed"], json!(null));
    }
}
