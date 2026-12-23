//! One Rust source file of a crate.

use crate::facts::{FileFacts, Item, Kind};
use crate::reach::{is_io_call, is_io_import};
use crate::verdict::Place;

/// One Rust source file of a crate, with its facts and its text.
pub struct Module {
    /// Its path from the workspace.
    pub path: String,
    /// The folder of its crate, from the workspace. `.` for the workspace itself.
    pub package: String,
    /// Its path from the folder of its crate.
    pub path_in_package: String,
    /// Its text.
    pub source: String,
    /// What it holds. Nothing when it cannot be parsed.
    pub facts: FileFacts,
    /// Why it cannot be parsed, when that is so.
    pub unread: Option<Unread>,
}

/// Why a file cannot be parsed.
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct Unread {
    /// The line that the parser stopped at. Zero when it did not start.
    pub line: usize,
    /// What the parser said.
    pub fault: String,
}

impl Module {
    /// Is it built as a test or benchmark target of its own, outside the crate it
    /// uses?
    pub fn is_integration_test(&self) -> bool {
        ["tests/", "benches/"]
            .iter()
            .any(|folder| self.path_in_package.starts_with(folder))
    }

    /// Does Cargo take it for the start of a test target, from its place alone?
    pub fn starts_a_test_target(&self) -> bool {
        let place = self.path_in_package.strip_prefix("tests/");
        place.is_some_and(|place| match place.split_once('/') {
            Some((_, inner)) => inner == "main.rs",
            None => true,
        })
    }

    /// Is it below the `src` folder of its crate?
    pub fn is_under_src(&self) -> bool {
        self.path_in_package.starts_with("src/")
    }

    /// Is the whole file test code: an integration test, or a module that only test
    /// code declares? `#[cfg(test)]` items in a file are judged one by one.
    pub fn is_test(&self) -> bool {
        self.is_integration_test() || self.facts.in_test_scope
    }

    /// Does it ship?
    pub fn is_production(&self) -> bool {
        self.is_under_src() && !self.facts.in_test_scope
    }

    /// Does Cargo build a program from it, or from a file beside it in `src/bin/`?
    pub fn is_part_of_a_program(&self) -> bool {
        self.path_in_package == "src/main.rs" || self.path_in_package.starts_with("src/bin/")
    }

    /// Is this item of the file test code?
    pub fn has_in_tests(&self, item: &Item) -> bool {
        item.in_test_scope || self.is_test()
    }

    /// The items of the file that ship.
    pub fn production_items(&self) -> impl Iterator<Item = &Item> {
        self.facts
            .items
            .iter()
            .filter(|item| !self.has_in_tests(item))
    }

    /// The paths that the file imports, without those that only tests import.
    pub fn uses(&self) -> impl Iterator<Item = &str> {
        self.facts
            .uses
            .iter()
            .filter(|import| !import.in_test_scope)
            .map(|import| import.path.as_str())
    }

    /// The text with nothing on the lines of test-gated items.
    pub fn production_source(&self) -> String {
        if self.facts.in_test_scope {
            return String::new();
        }
        let mut lines: Vec<&str> = self.source.split('\n').collect();
        for [first, last] in &self.facts.test_spans {
            for line in lines.iter_mut().take(*last).skip(first - 1) {
                *line = "";
            }
        }
        lines.join("\n")
    }

    /// Does it hold a `#[cfg(test)]` module, or declare one?
    pub fn has_inline_test_module(&self) -> bool {
        self.facts
            .items
            .iter()
            .any(|item| item.in_test_scope && matches!(item.kind, Kind::Module { .. }))
    }

    /// Does the file reach outside the process?
    ///
    /// `self.open()` is the file's own method, whatever its name suggests. If it does
    /// reach outside, its body says so.
    pub fn performs_io(&self) -> bool {
        self.uses().any(is_io_import)
            || self.facts.calls.iter().any(|call| {
                !call.in_test_scope
                    && is_io_call(&call.name)
                    && call.full.strip_prefix("self.") != Some(&call.name)
            })
    }

    /// A line of the file.
    pub fn at(&self, line: usize) -> Place {
        Place::new(&self.path, line)
    }

    /// An item of the file, as the signals name it.
    pub fn label_of(&self, item: &Item) -> String {
        format!("{}::{}", self.path, item.name)
    }
}

#[cfg(test)]
mod tests {
    use super::Module;
    use crate::testing::module;

    fn performs_io(source: &str) -> bool {
        module("src/lib.rs", source).performs_io()
    }

    #[test]
    fn an_import_or_a_call_can_reach_outside() {
        assert!(performs_io("use std::{fs, io};"));
        assert!(performs_io("fn f(file: &Path) { File::open(file); }"));
        assert!(performs_io("impl A { fn f(&self) { self.disk.open(); } }"));
    }

    #[test]
    fn tests_exit_codes_and_own_methods_do_not_reach_outside() {
        assert!(!performs_io("use std::process::ExitCode;"));
        assert!(!performs_io("impl A { fn f(&self) { self.open(); } }"));
        assert!(!performs_io(
            "#[cfg(test)] mod tests { use std::fs; fn f() { fs::write(a, b); } }"
        ));
    }

    #[test]
    fn the_lines_of_tests_are_empty_in_the_production_source() {
        let module = module("src/lib.rs", "fn a() {}\n#[test]\nfn b() {}\nfn c() {}\n");
        assert_eq!(module.production_source(), "fn a() {}\n\n\nfn c() {}\n");
    }

    #[test]
    fn a_test_target_starts_directly_in_the_folder_of_tests_or_in_a_main_file() {
        let starts = |path| module(path, "").starts_a_test_target();
        assert!(starts("tests/a.rs"));
        assert!(starts("tests/a/main.rs"));
        for path in ["tests/common/mod.rs", "tests/a/b/main.rs", "src/main.rs"] {
            assert!(!starts(path), "{path}");
        }
    }

    #[test]
    fn the_folder_in_the_crate_says_what_a_file_is_for() {
        let is = |path| {
            let module: Module = module(path, "");
            (module.is_production(), module.is_test())
        };
        assert_eq!(is("src/tests/a.rs"), (true, false));
        assert_eq!(is("tests/a.rs"), (false, true));
        assert_eq!(is("benches/a.rs"), (false, true));
    }
}
