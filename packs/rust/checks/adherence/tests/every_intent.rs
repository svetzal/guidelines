//! Runs each check the way the program does, on a project that is held in memory.

use std::collections::BTreeMap;
use std::ffi::OsString;
use std::io;
use std::path::Path;

use rust_adherence::protocol::Request;
use rust_adherence::refusal::Refusal;
use rust_adherence::tree::{Entry, EntryKind, SourceTree};

/// What each folder has in it, and what each file says.
struct Memory {
    folders: BTreeMap<&'static str, Vec<(&'static str, EntryKind)>>,
    files: BTreeMap<&'static str, &'static str>,
}

impl SourceTree for Memory {
    fn is_folder(&self, path: &Path) -> bool {
        path.to_str()
            .is_some_and(|path| self.folders.contains_key(path))
    }

    fn entries(&self, folder: &Path) -> Vec<Entry> {
        let found = folder.to_str().and_then(|path| self.folders.get(path));
        let entry = |(name, kind): &(&str, EntryKind)| Entry {
            name: (*name).to_string(),
            kind: *kind,
        };
        found.into_iter().flatten().map(entry).collect()
    }

    fn read(&self, path: &Path) -> io::Result<Option<Vec<u8>>> {
        let text = path.to_str().and_then(|path| self.files.get(path));
        Ok(text.map(|text| text.as_bytes().to_vec()))
    }
}

const WORKFLOW: &str = "\
on: push
jobs:
  test:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: Swatinem/rust-cache@v2
      - run: cargo fmt --check
      - run: cargo clippy --all-targets -- -D warnings
      - run: cargo nextest run
      - run: cargo test --doc
      - run: cargo doc --no-deps
      - run: cargo llvm-cov
      - run: cargo deny check
";

/// A project that holds each intent, or shows no fault.
fn project() -> Memory {
    use EntryKind::{File, Folder};
    Memory {
        folders: BTreeMap::from([
            (
                "/p",
                vec![
                    (".github", Folder),
                    ("Cargo.toml", File),
                    ("Makefile", File),
                    ("deny.toml", File),
                    ("src", Folder),
                    ("tests", Folder),
                ],
            ),
            ("/p/.github", vec![("workflows", Folder)]),
            ("/p/.github/workflows", vec![("ci.yml", File)]),
            ("/p/src", vec![("lib.rs", File), ("disk.rs", File)]),
            ("/p/tests", vec![("rates.rs", File)]),
        ]),
        files: BTreeMap::from([
            (
                "/p/Cargo.toml",
                "[package]\nname = \"rates\"\n[dependencies]\ntracing = \"1\"\n\
                 [lints.clippy]\npanic = \"deny\"",
            ),
            ("/p/.github/workflows/ci.yml", WORKFLOW),
            ("/p/deny.toml", "[advisories]\nunmaintained = \"all\""),
            ("/p/Makefile", "docs:\n\tcargo doc --no-deps\n"),
            (
                "/p/src/lib.rs",
                "//! Rates.
                 pub mod disk;
                 /// The rate for a weight.
                 ///
                 /// ```
                 /// assert_eq!(rates::rate(&rates::disk::Disk), Ok(20));
                 /// ```
                 pub fn rate(store: &dyn Store) -> Result<u32, Missing> {
                     tracing::info!(limit = 500, \"looked up\");
                     pick(20).expect(\"in range, checked above\")
                 }
                 #[cfg(test)]
                 mod tests {
                     struct Fake;
                     impl Store for Fake {}
                     #[test]
                     fn there_is_a_rate() { assert_eq!(super::rate(&Fake), Ok(20)); }
                 }",
            ),
            (
                "/p/src/disk.rs",
                "//! Rates on disk.
                 use std::fs;
                 /// Holds rates.
                 pub trait Store {}
                 /// The disk.
                 pub struct Disk;
                 impl Store for Disk {}",
            ),
            (
                "/p/tests/rates.rs",
                "#[test] fn a_gap_is_named() { assert_eq!(rates::rate(&None), Err(Missing)); }",
            ),
            (
                "/c.json",
                r#"{"business_rule_pattern": "\\b(?:20|500)\\b"}"#,
            ),
        ]),
    }
}

fn answer(intent: &str) -> Result<String, Refusal> {
    let arguments = [intent, "--workspace", "/p", "--config", "/c.json"];
    let document = Request::parse(arguments.map(OsString::from))?.answer(&project())?;
    Ok(String::from_utf8(document).unwrap())
}

#[test]
fn each_intent_has_a_check_that_reads_the_whole_project() {
    for (intent, followed) in [
        ("craftsperson/cover-edge-cases-and-failure-paths", "null"),
        ("craftsperson/test-observable-behavior", "null"),
        ("craftsperson/rust/centralize-curated-lint-policy", "true"),
        ("craftsperson/rust/compile-public-documentation", "true"),
        (
            "craftsperson/rust/isolate-functional-core-from-effects",
            "true",
        ),
        ("craftsperson/rust/prefer-fakes-at-boundaries", "null"),
        (
            "craftsperson/rust/put-gateways-at-effect-boundaries",
            "true",
        ),
        ("craftsperson/rust/use-purpose-specific-test-layers", "null"),
        (
            "craftsperson/rust/use-results-for-recoverable-library-errors",
            "null",
        ),
        ("craftsperson/rust/use-structured-tracing", "null"),
    ] {
        let document = answer(intent).unwrap();
        assert!(
            document.starts_with("{\"applicable\": true, \"evidence\": "),
            "{intent}: {document}"
        );
        assert!(
            document.contains(&format!("], \"followed\": {followed}, \"locations\": ")),
            "{intent}: {document}"
        );
    }
}

#[test]
fn a_gate_that_runs_everything_shows_no_fault() {
    for intent in [
        "audit-dependencies-and-policy",
        "cache-rust-ci-artifacts",
        "enforce-zero-curated-warnings",
        "fuzz-adversarial-input-surfaces",
        "preserve-edition-and-resolver",
        "preserve-msrv",
        "preserve-public-api-semantics",
        "prevent-formatting-edition-churn",
        "run-complete-default-quality-gate",
        "run-doctests-alongside-nextest",
        "use-lockfiles-and-semver-ranges-by-artifact",
    ] {
        let document = answer(&format!("craftsperson/rust/{intent}")).unwrap();
        for part in ["{\"applicable\": true, ", "], \"followed\": null, "] {
            assert!(document.contains(part), "{intent}: {document}");
        }
    }
}

#[test]
fn what_a_plain_crate_has_no_need_of_does_not_apply() {
    for intent in [
        "aggregate-errors-only-at-boundaries",
        "avoid-new-async-std-usage",
        "centralize-workspace-dependencies",
        "detect-memory-and-race-faults-with-sanitizers",
        "detect-undefined-behavior-with-miri",
        "document-ffi-assumptions",
        "encapsulate-unsafe-behind-safe-apis",
        "keep-blocking-work-out-of-async-tasks",
        "preserve-async-runtime",
        "preserve-feature-semantics",
    ] {
        let document = answer(&format!("craftsperson/rust/{intent}")).unwrap();
        assert!(
            document.starts_with("{\"applicable\": false, "),
            "{document}"
        );
    }
}

#[test]
fn an_intent_without_a_check_is_named() {
    let intent = "craftsperson/rust/use-tabs";
    assert_eq!(
        answer(intent),
        Err(Refusal::UnknownIntent(intent.to_string()))
    );
}
