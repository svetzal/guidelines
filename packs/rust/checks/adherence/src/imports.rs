//! The full paths behind the names that a file uses.

use std::collections::{HashMap, HashSet};
use std::sync::LazyLock;

use regex::Regex;

use crate::facts::{Call, Kind};
use crate::module::Module;
use crate::reach::{Reach, is_io_call, reached_by_path};
use crate::words::fixed;

static GENERICS: LazyLock<Regex> = LazyLock::new(|| fixed(r"(::)?<[^<>]*>"));

/// `Vec::new` for `Vec::<Option<u8>>::new`.
pub fn without_generics(path: &str) -> String {
    let mut path = path.to_string();
    while path.contains('<') {
        let shorter = GENERICS.replace_all(&path, "");
        if shorter == path {
            break;
        }
        path = shorter.into_owned();
    }
    path
}

/// The path behind one that a file writes: `std::fs::read` for `fs::read` after
/// `use std::fs`. `None` when the file imports the name twice, for different things.
///
/// What a glob import brings in is not looked at, and neither is test code.
pub fn full_path(module: &Module, path: &str) -> Option<String> {
    let path = path.strip_prefix("::").unwrap_or(path);
    let first = path.split("::").next().unwrap_or(path);
    let uses = module.facts.uses.iter();
    let mut paths = uses
        .filter(|import| !import.in_test_scope && import.name == first)
        .map(|import| import.path.trim_start_matches("::"));
    let Some(full) = paths.next() else {
        return Some(path.to_string());
    };
    paths
        .all(|other| other == full)
        .then(|| format!("{full}{}", &path[first.len()..]))
}

/// What the files of a workspace import, and which file declares which.
pub struct Imports<'w> {
    modules: HashMap<&'w str, &'w Module>,
    declared_by: HashMap<&'w str, &'w str>,
}

/// The names that one file can use.
pub struct Names<'w> {
    paths: HashMap<&'w str, &'w str>,
    /// What comes before a name that a glob import brings in: `std::fs::`.
    globs: Vec<&'w str>,
}

impl<'w> Imports<'w> {
    /// Read them from the facts of each file.
    pub fn of(modules: &'w [Module]) -> Self {
        let mut declared_by = HashMap::new();
        for module in modules {
            for item in &module.facts.items {
                if let Kind::Module { file: Some(file) } = &item.kind {
                    declared_by.insert(file.as_str(), module.path.as_str());
                }
            }
        }
        Self {
            modules: modules
                .iter()
                .map(|module| (module.path.as_str(), module))
                .collect(),
            declared_by,
        }
    }

    /// The names that a file can use, with its own before those of its parent.
    ///
    /// `use super::*` brings in what the file that declares this one imports, so a
    /// `tests.rs` is read with the imports of its parent.
    pub fn names(&self, module: &'w Module) -> Names<'w> {
        let mut names = Names {
            paths: HashMap::new(),
            globs: Vec::new(),
        };
        for module in self.with_declarers(module) {
            let uses = &module.facts.uses;
            for import in uses {
                if import.name == "*" {
                    let prefix = import.path.strip_suffix('*').unwrap_or(&import.path);
                    names.globs.push(prefix);
                } else {
                    names.paths.entry(&import.name).or_insert(&import.path);
                }
            }
            if !uses.iter().any(|import| import.path == "super::*") {
                break;
            }
        }
        names
    }

    /// The nearest file above a test file that is not test code itself.
    pub fn implementation_of(&self, module: &'w Module) -> Option<&'w Module> {
        self.with_declarers(module)
            .into_iter()
            .find(|module| !module.facts.in_test_scope)
    }

    /// The file, the one that declares it, and so on. Files can declare each other.
    fn with_declarers(&self, module: &'w Module) -> Vec<&'w Module> {
        let mut seen = HashSet::new();
        let mut found = Vec::new();
        let mut next = Some(module);
        while let Some(module) = next.filter(|module| seen.insert(module.path.as_str())) {
            found.push(module);
            next = self
                .declared_by
                .get(module.path.as_str())
                .and_then(|path| self.modules.get(path))
                .copied();
        }
        found
    }
}

impl Names<'_> {
    /// What a call reaches, when its path says so. A method call never does: nothing
    /// says whether `files.write(..)` is a disk or a fake.
    pub fn reached(&self, call: &Call) -> Option<Reach> {
        if call.is_method {
            return None;
        }
        let path = without_generics(&call.full);
        let path = path.strip_prefix("::").unwrap_or(&path);
        let first = path.split("::").next().unwrap_or(path);
        if let Some(full) = self.paths.get(first) {
            return reached_by_path(&format!("{full}{}", &path[first.len()..]));
        }
        let through_globs = || {
            self.globs
                .iter()
                .find_map(|prefix| reached_by_path(&format!("{prefix}{path}")))
        };
        if first != path {
            return reached_by_path(path).or_else(through_globs);
        }
        // A bare name under a glob import could be any function in scope.
        (is_io_call(path) || path == "sleep")
            .then(through_globs)
            .flatten()
    }
}

#[cfg(test)]
mod tests {
    use super::{Imports, without_generics};
    use crate::reach::Reach;
    use crate::testing::krate;

    #[test]
    fn generics_are_taken_out_of_a_path() {
        for (path, plain) in [
            ("Vec::<Option<u8>>::new", "Vec::new"),
            ("std::fs::read::<&str>", "std::fs::read"),
            ("<TasPort>::open", "::open"),
            ("a::b", "a::b"),
        ] {
            assert_eq!(without_generics(path), plain, "{path}");
        }
    }

    fn reached(source: &str) -> Vec<Option<Reach>> {
        let workspace = krate(&[("src/lib.rs", source)]);
        let module = &workspace.modules[0];
        let names = Imports::of(&workspace.modules).names(module);
        module
            .facts
            .calls
            .iter()
            .map(|call| names.reached(call))
            .collect()
    }

    #[test]
    fn a_call_is_read_through_the_imports() {
        for call in [
            "use std::fs; fn f() { fs::write(a, b) }",
            "use std::fs as disk; fn f() { disk::write(a, b) }",
            "use std::fs::write; fn f() { write(a, b) }",
            "use std::fs::*; fn f() { write(a, b) }",
            "use std::*; fn f() { fs::write(a, b) }",
            "fn f() { ::std::fs::write::<&str, &str>(a, b) }",
        ] {
            assert_eq!(reached(call), [Some(Reach::FileSystem)], "{call}");
        }
    }

    #[test]
    fn a_method_or_a_name_from_elsewhere_reaches_nothing_that_is_known() {
        for call in [
            "use std::fs; fn f() { fs.write(a, b) }",
            "use crate::fakes as fs; fn f() { fs::write(a, b) }",
            "use std::fs::*; fn f() { helper(a) }",
            "fn f() { write(a, b) }",
        ] {
            assert_eq!(reached(call), [None], "{call}");
        }
    }

    #[test]
    fn a_test_file_is_read_with_the_imports_of_its_parent() {
        let workspace = krate(&[
            ("src/lib.rs", "use std::fs; #[cfg(test)] mod tests;"),
            ("src/tests.rs", "use super::*; fn f() { fs::read(a); }"),
        ]);
        let imports = Imports::of(&workspace.modules);
        let tests = &workspace.modules[1];
        let call = &tests.facts.calls[0];
        assert_eq!(imports.names(tests).reached(call), Some(Reach::FileSystem));
        let implementation = imports.implementation_of(tests).unwrap();
        assert_eq!(implementation.path, "src/lib.rs");
    }

    #[test]
    fn test_files_that_declare_each_other_have_no_implementation() {
        let workspace = krate(&[
            ("tests/a.rs", "#[path = \"b.rs\"] mod b;"),
            ("tests/b.rs", "#[path = \"a.rs\"] mod a;"),
        ]);
        let imports = Imports::of(&workspace.modules);
        assert!(imports.implementation_of(&workspace.modules[0]).is_none());
    }
}
