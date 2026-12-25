//! Which functions in test code can fail a test, directly or through others.
//!
//! This looks for tests that cannot fail, and leaves out what a reader could doubt. So
//! a helper is matched by name, and a name that could be an assertion is one.

use std::collections::{HashMap, HashSet};
use std::sync::LazyLock;

use regex::Regex;

use crate::facts::Call;
use crate::functions::{
    Function, base_type, could_assert, enclosing_path, production_functions, test_functions,
};
use crate::imports::without_generics;
use crate::module::Module;
use crate::words::{fixed, words_in_code};

/// A macro that is not defined in the workspace could assert, unless it is one of
/// these.
const SILENT_MACROS: [&str; 35] = [
    "cfg",
    "column",
    "compile_error",
    "concat",
    "dbg",
    "debug",
    "env",
    "eprint",
    "eprintln",
    "error",
    "event",
    "file",
    "format",
    "format_args",
    "include",
    "include_bytes",
    "include_str",
    "info",
    "json",
    "line",
    "matches",
    "module_path",
    "option_env",
    "print",
    "println",
    "quote",
    "smallvec",
    "span",
    "stringify",
    "thread_local",
    "trace",
    "vec",
    "warn",
    "write",
    "writeln",
];

/// A name that says its function checks something. It decides only where the function
/// cannot be read: `trybuild::TestCases` runs its cases when it goes out of scope, and
/// the `get_by_label` of a user interface harness panics when the widget is missing.
static CHECKS_BY_NAME: LazyLock<Regex> = LazyLock::new(|| {
    fixed(concat!(
        r"^(check|verify|expect|ensure|must|should|compile_fail|get_by|get_all_by|snapshot)",
        r"(_|$)|[Tt]est",
    ))
});

/// The functions in test code that can fail a test.
///
/// A function reaches another of the same crate by name: a free function or a macro
/// when its name appears, a method when a call has its name and, for `Type::method`,
/// its type. A double whose trait method asserts or panics counts for every function
/// that names the double, because the code under test is what calls it.
pub fn asserting_functions(modules: &[Module]) -> Vec<Function<'_>> {
    let unseen = UnseenChecks::of(modules);
    let macros = DefinedMacro::all(modules);
    let (mut asserting, mut others): (Vec<_>, Vec<_>) = test_functions(modules)
        .into_iter()
        .partition(|function| function.fails_by_itself() || unseen.are_used_by(function));
    let words_of = |function: &Function<'_>| function.words();
    let mut others_words: Vec<HashSet<String>> = others.iter().map(words_of).collect();
    loop {
        let names = AssertingNames::of(&asserting, &macros);
        let reaching: Vec<bool> = others
            .iter()
            .zip(&others_words)
            .map(|(function, words)| names.are_used_by(function, words))
            .collect();
        if !reaching.contains(&true) {
            return asserting;
        }
        let mut remaining = Vec::new();
        let mut remaining_words = Vec::new();
        for ((function, words), reaches) in others.into_iter().zip(others_words).zip(reaching) {
            if reaches {
                asserting.push(function);
            } else {
                remaining.push(function);
                remaining_words.push(words);
            }
        }
        (others, others_words) = (remaining, remaining_words);
    }
}

/// Checks a test can use that are not in the test code of its crate.
///
/// What another package defines cannot be read, so a macro counts, and a function
/// counts when its name says that it checks. A function of the workspace outside test
/// code counts when it asserts, and either its name says that it checks or it is in a
/// different crate, as the helpers of a test support crate are.
struct UnseenChecks<'w> {
    defined: HashSet<&'w str>,
    defined_macros: HashSet<&'w str>,
    /// The crates in which a function of this name asserts.
    outside_tests: HashMap<&'w str, HashSet<&'w str>>,
}

impl<'w> UnseenChecks<'w> {
    fn of(modules: &'w [Module]) -> Self {
        let items = modules.iter().flat_map(|module| &module.facts.items);
        let macros = modules.iter().flat_map(|module| &module.facts.macros);
        let mut outside_tests: HashMap<&str, HashSet<&str>> = HashMap::new();
        for function in production_functions(modules) {
            if function.names_an_assertion() {
                outside_tests
                    .entry(&function.item.name)
                    .or_default()
                    .insert(&function.module.package);
            }
        }
        Self {
            defined: items.map(|item| item.name.as_str()).collect(),
            defined_macros: macros
                .filter_map(|found| found.defines.as_deref())
                .collect(),
            outside_tests,
        }
    }

    fn are_used_by(&self, function: &Function<'_>) -> bool {
        let package = function.module.package.as_str();
        function
            .macros
            .iter()
            .any(|found| self.macro_checks(&found.name))
            || function
                .calls
                .iter()
                .any(|call| self.call_checks(call, package))
    }

    fn macro_checks(&self, name: &str) -> bool {
        let is_known = SILENT_MACROS.contains(&name) || self.defined_macros.contains(name);
        !is_known || CHECKS_BY_NAME.is_match(name)
    }

    fn call_checks(&self, call: &Call, package: &str) -> bool {
        let name = call.name.as_str();
        if !self.defined.contains(name) {
            return if call.is_method {
                CHECKS_BY_NAME.is_match(name)
            } else {
                CHECKS_BY_NAME.is_match(&without_generics(&call.full))
            };
        }
        self.outside_tests.get(name).is_some_and(|homes| {
            CHECKS_BY_NAME.is_match(name) || homes.iter().any(|home| *home != package)
        })
    }
}

/// A macro that the workspace defines.
struct DefinedMacro<'w> {
    package: &'w str,
    name: &'w str,
    could_assert: bool,
    words: HashSet<String>,
}

impl<'w> DefinedMacro<'w> {
    fn all(modules: &'w [Module]) -> Vec<Self> {
        let defined_in = |module: &'w Module| {
            module.facts.macros.iter().filter_map(|found| {
                Some(Self {
                    package: &module.package,
                    name: found.defines.as_deref()?,
                    could_assert: could_assert(&found.arguments),
                    words: words_in_code(&found.arguments),
                })
            })
        };
        modules.iter().flat_map(defined_in).collect()
    }
}

/// The names, crate by crate, that lead to an assertion.
#[derive(Default)]
struct AssertingNames<'w> {
    /// Free functions, macros and doubles.
    words: HashMap<&'w str, HashSet<String>>,
    methods: HashSet<(&'w str, &'w str)>,
    typed_methods: HashSet<(&'w str, String, &'w str)>,
}

impl<'w> AssertingNames<'w> {
    fn of(asserting: &[Function<'w>], macros: &[DefinedMacro<'w>]) -> Self {
        let mut names = Self::default();
        for helper in asserting.iter().filter(|function| !function.is_test()) {
            let (package, name) = (helper.module.package.as_str(), helper.item.name.as_str());
            let Some(implemented) = helper.implemented_type() else {
                names.add_word(package, name);
                continue;
            };
            names.methods.insert((package, name));
            if helper.implements_trait() && helper.names_an_assertion() {
                names.add_word(package, &implemented);
            }
            names.typed_methods.insert((package, implemented, name));
        }
        // A macro can use another one that is defined after it.
        let mut is_growing = true;
        while is_growing {
            is_growing = false;
            for defined in macros {
                if defined.could_assert || names.has_any_word(defined.package, &defined.words) {
                    is_growing |= names.add_word(defined.package, defined.name);
                }
            }
        }
        names
    }

    fn add_word(&mut self, package: &'w str, word: &str) -> bool {
        self.words
            .entry(package)
            .or_default()
            .insert(word.to_string())
    }

    fn has_any_word(&self, package: &str, words: &HashSet<String>) -> bool {
        self.words
            .get(package)
            .is_some_and(|known| !known.is_disjoint(words))
    }

    fn are_used_by(&self, function: &Function<'_>, words: &HashSet<String>) -> bool {
        self.has_any_word(&function.module.package, words)
            || function
                .calls
                .iter()
                .any(|call| self.are_reached_by(call, function))
    }

    fn are_reached_by(&self, call: &Call, function: &Function<'_>) -> bool {
        let (package, name) = (function.module.package.as_str(), call.name.as_str());
        if call.is_method {
            return self.methods.contains(&(package, name));
        }
        let mut holder = base_type(enclosing_path(&without_generics(&call.full)));
        if holder == "Self" {
            match function.implemented_type() {
                Some(implemented) => holder = implemented,
                None => return false,
            }
        }
        self.typed_methods.contains(&(package, holder, name))
    }
}

#[cfg(test)]
mod tests {
    use super::asserting_functions;
    use crate::testing::{krate, read};
    use crate::workspace::Workspace;

    fn asserting(workspace: &Workspace) -> Vec<String> {
        let mut found: Vec<String> = asserting_functions(&workspace.modules)
            .iter()
            .filter(|function| function.is_test())
            .map(|function| function.item.name.clone())
            .collect();
        found.sort();
        found
    }

    fn in_one_file(source: &str) -> Vec<String> {
        asserting(&krate(&[("tests/subject.rs", source)]))
    }

    #[test]
    fn a_test_asserts_through_helpers_of_helpers() {
        assert_eq!(
            in_one_file(
                "#[test] fn reaches() { outer(); }
                 #[test] fn does_not() { idle(); /* outer */ }
                 fn outer() { inner() }
                 fn inner() { assert!(ok) }
                 fn idle() {}"
            ),
            ["reaches"]
        );
    }

    #[test]
    fn a_method_asserts_for_the_calls_that_name_it() {
        assert_eq!(
            in_one_file(
                "#[test] fn by_value() { page.shows(1); }
                 #[test] fn by_type() { Page::shows(1); }
                 #[test] fn other_type() { Book::shows(1); }
                 impl Page { fn shows(n: u8) { assert!(ok) } }"
            ),
            ["by_type", "by_value"]
        );
    }

    #[test]
    fn a_double_that_panics_asserts_for_every_test_that_names_it() {
        assert_eq!(
            in_one_file(
                "#[test] fn uses_it() { run(Never); }
                 #[test] fn does_not() { run(Always); }
                 impl Port for Never { fn call(&self) { panic!() } }
                 impl Port for Always { fn call(&self) {} }"
            ),
            ["uses_it"]
        );
    }

    #[test]
    fn a_macro_asserts_when_it_does_or_cannot_be_read() {
        assert_eq!(
            in_one_file(
                "#[test] fn own() { outer!(); }
                 #[test] fn silent() { idle!(); println!(); writeln!(out); }
                 #[test] fn unknown() { proptest!(x in y); }
                 macro_rules! outer { () => { inner!() } }
                 macro_rules! inner { () => { assert!(ok) } }
                 macro_rules! idle { () => { run() } }"
            ),
            ["own", "unknown"]
        );
    }

    #[test]
    fn an_unknown_function_asserts_when_its_name_says_that_it_checks() {
        assert_eq!(
            in_one_file(
                "#[test] fn a() { verify_all(x); }
                 #[test] fn b() { trybuild::TestCases::new(); }
                 #[test] fn c() { page.get_by_label(x); }
                 #[test] fn d() { checkout(x); }"
            ),
            ["a", "b", "c"]
        );
    }

    #[test]
    fn a_shipped_function_asserts_for_other_crates_or_by_its_name() {
        let manifest = "[package]\nname = \"x\"";
        let source = "pub fn compare() { assert!(ok) } pub fn check_all() { assert!(ok) }";
        let workspace = read(&[
            ("a/Cargo.toml", manifest),
            ("a/src/lib.rs", source),
            (
                "a/tests/t.rs",
                "#[test] fn near() { compare(); } #[test] fn near_check() { check_all(); }",
            ),
            ("b/Cargo.toml", manifest),
            ("b/tests/t.rs", "#[test] fn far() { compare(); }"),
        ])
        .unwrap();
        assert_eq!(asserting(&workspace), ["far", "near_check"]);
    }
}
