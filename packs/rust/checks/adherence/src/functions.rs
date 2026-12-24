//! The functions of a workspace, each with what its own body contains.

use std::collections::{HashMap, HashSet};
use std::sync::LazyLock;

use regex::Regex;

use crate::facts::{Body, Call, Item, Kind, MacroCall};
use crate::imports::without_generics;
use crate::module::Module;
use crate::words::{fixed, words, words_in_code, words_of_function};

/// These fail the test when the result is not the one they need.
const UNWRAPS: [&str; 4] = ["unwrap", "expect", "unwrap_err", "expect_err"];

const PANIC_MACROS: [&str; 4] = ["panic", "unreachable", "todo", "unimplemented"];

/// `#[should_panic(expected = "..")]` and `#[should_panic = ".."]`.
static EXPECTED_PANIC: LazyLock<Regex> =
    LazyLock::new(|| fixed(r"\bshould_panic\s*(\(\s*expected\s*)?="));

/// In the signature of a function with an empty body, a bound on what it takes.
static BOUND: LazyLock<Regex> = LazyLock::new(|| fixed(r"< [^>]*\w :|\bwhere\b|\bimpl\b"));

static TEST_ATTRIBUTE: LazyLock<Regex> = LazyLock::new(|| fixed(r"^(\w+ :: )*(test|rstest)\b"));

static IGNORED: LazyLock<Regex> = LazyLock::new(|| fixed(r"^ignore\b"));

/// One function that has a body.
pub struct Function<'w> {
    /// The file it is in.
    pub module: &'w Module,
    /// Its definition.
    pub item: &'w Item,
    /// What its own body calls.
    pub calls: Vec<&'w Call>,
    /// The macros in its own body.
    pub macros: Vec<&'w MacroCall>,
    /// The type it returns, as token text.
    pub returns: Option<&'w str>,
    body: &'w Body,
    /// The trait and the type of the `impl` block that holds it.
    implementation: Option<(Option<&'w str>, &'w str)>,
    has_try: bool,
}

/// Every function in test code: the tests, and what helps them.
pub fn test_functions(modules: &[Module]) -> Vec<Function<'_>> {
    functions(modules, true)
}

/// Every function that ships.
pub fn production_functions(modules: &[Module]) -> Vec<Function<'_>> {
    functions(modules, false)
}

fn functions(modules: &[Module], in_tests: bool) -> Vec<Function<'_>> {
    modules
        .iter()
        .flat_map(|module| functions_of(module, in_tests))
        .collect()
}

fn functions_of(module: &Module, in_tests: bool) -> Vec<Function<'_>> {
    let mut implementations = HashMap::new();
    for item in &module.facts.items {
        if let Kind::Impl { of, target } = &item.kind {
            implementations.insert(item.path.as_str(), (of.as_deref(), target.as_str()));
        }
    }
    let mut calls: HashMap<&str, Vec<&Call>> = HashMap::new();
    for call in &module.facts.calls {
        calls.entry(&call.in_item).or_default().push(call);
    }
    let mut macros: HashMap<&str, Vec<&MacroCall>> = HashMap::new();
    for found in &module.facts.macros {
        macros.entry(&found.in_item).or_default().push(found);
    }
    let tries: HashSet<&str> = module.facts.tries.iter().map(String::as_str).collect();

    let mut found = Vec::new();
    for item in &module.facts.items {
        let Kind::Function { returns, body, .. } = &item.kind else {
            continue;
        };
        if module.has_in_tests(item) != in_tests {
            continue;
        }
        let path = item.path.as_str();
        found.push(Function {
            module,
            item,
            calls: calls.get(path).cloned().unwrap_or_default(),
            macros: macros.get(path).cloned().unwrap_or_default(),
            returns: returns.as_deref(),
            body,
            implementation: implementations.get(enclosing_path(path)).copied(),
            has_try: tries.contains(path),
        });
    }
    found
}

impl<'w> Function<'w> {
    fn has_attribute(&self, holds: impl Fn(&str) -> bool) -> bool {
        self.item.attrs.iter().any(|attribute| holds(attribute))
    }

    /// Is it a test, and not a helper of one?
    pub fn is_test(&self) -> bool {
        self.has_attribute(|attribute| TEST_ATTRIBUTE.is_match(attribute))
    }

    /// Is it left out of a normal run?
    pub fn is_ignored(&self) -> bool {
        self.has_attribute(|attribute| IGNORED.is_match(attribute))
    }

    /// Tokio's clock stands still here, so its sleeps take no time.
    pub fn has_paused_clock(&self) -> bool {
        self.has_attribute(|attribute| attribute.contains("start_paused = true"))
    }

    /// Does it expect a panic? Also true for
    /// `#[cfg_attr(debug_assertions, should_panic)]`.
    pub fn should_panic(&self) -> bool {
        self.has_attribute(|attribute| attribute.contains("should_panic"))
    }

    /// Does it say which panic it expects?
    pub fn says_which_panic(&self) -> bool {
        self.has_attribute(|attribute| EXPECTED_PANIC.is_match(attribute))
    }

    /// Is it in an `impl` block?
    pub fn is_method(&self) -> bool {
        self.implementation.is_some()
    }

    /// The name of the type that its `impl` block is for.
    pub fn implemented_type(&self) -> Option<String> {
        self.implementation.map(|(_, target)| base_type(target))
    }

    /// The path of the type that its `impl` block is for, as that block writes it.
    pub fn implemented_path(&self) -> Option<String> {
        self.implementation
            .map(|(_, target)| without_generics(&target.replace(' ', "")))
    }

    /// Its name, after the name of its type when it has one: `World::new`.
    pub fn name(&self) -> String {
        match self.implemented_type() {
            Some(implemented) => format!("{implemented}::{}", self.item.name),
            None => self.item.name.clone(),
        }
    }

    /// Is it what a trait asks of a type?
    pub fn implements_trait(&self) -> bool {
        self.implementation
            .is_some_and(|(implemented, _)| implemented.is_some())
    }

    /// Every name in it but its own, where it is declared.
    pub fn words(&self) -> HashSet<String> {
        let first = self.item.line;
        let lines: Vec<&str> = self
            .module
            .source
            .split('\n')
            .take(self.body.end_line)
            .skip(first - 1)
            .collect();
        words_of_function(&lines.join("\n"), &self.item.name)
    }

    /// Does it hold an assertion, or a panic written as an expectation?
    pub fn names_an_assertion(&self) -> bool {
        self.calls.iter().any(|call| is_assertion_name(&call.name))
            || self.macros.iter().any(|found| {
                is_assertion_name(&found.name) || PANIC_MACROS.contains(&found.name.as_str())
            })
    }

    /// Can something in its own body make the test fail?
    pub fn fails_by_itself(&self) -> bool {
        self.names_an_assertion()
            || self.asks_the_compiler()
            || self.has_try
            || self.should_panic()
            // `#[test_case(1 => 2)]` states the outcome in the attribute.
            || self.has_attribute(|attribute| attribute.contains("=>"))
            || self.calls.iter().any(|call| UNWRAPS.contains(&call.name.as_str()))
            || self.macros.iter().any(|found| could_assert(&found.arguments))
            || self.returns_an_outcome()
    }

    /// `fn is_send<T: Send>() {}`: a call that compiles is the assertion.
    fn asks_the_compiler(&self) -> bool {
        self.body
            .empty_signature
            .as_ref()
            .is_some_and(|signature| BOUND.is_match(signature))
    }

    /// A test that returns an error fails, so `fn t() -> Result<..> { run() }`
    /// asserts. One that ends in `Ok(..)` and never makes an `Err` does not.
    fn returns_an_outcome(&self) -> bool {
        if !self.is_test() || self.returns.is_none_or(|returned| returned == "()") {
            return false;
        }
        let ends_well = self
            .body
            .tail
            .as_ref()
            .is_some_and(|tail| tail.starts_with("Ok ("));
        !ends_well || self.calls.iter().any(|call| call.name == "Err")
    }
}

/// Is `assert` a word in this name, or the start of one?
fn is_assertion_name(name: &str) -> bool {
    name.starts_with("assert") || name.contains("_assert")
}

/// Could these macro arguments hold an assertion? They need not be Rust.
pub fn could_assert(tokens: &str) -> bool {
    words_in_code(tokens).iter().any(|word| {
        UNWRAPS.contains(&word.as_str())
            || PANIC_MACROS.contains(&word.as_str())
            || is_assertion_name(word)
    })
}

/// What is around the last name of a path.
pub fn enclosing_path(path: &str) -> &str {
    path.rsplit_once("::").map_or("", |(outer, _)| outer)
}

/// `Fake` for `& mut doubles :: Fake < 'a >`.
pub fn base_type(name: &str) -> String {
    let plain = name
        .split('<')
        .next()
        .unwrap_or(name)
        .replace("mut ", "")
        .replace("dyn ", "");
    let last = words(&plain).last().unwrap_or(name);
    last.to_string()
}

#[cfg(test)]
mod tests {
    use super::{base_type, could_assert, test_functions};
    use crate::testing::krate;

    fn first_fails(source: &str) -> bool {
        let workspace = krate(&[("tests/subject.rs", source)]);
        test_functions(&workspace.modules)[0].fails_by_itself()
    }

    #[test]
    fn a_function_can_fail_a_test_in_many_ways() {
        for source in [
            "#[test] fn t() { assert!(ok); }",
            "#[test] fn t() { insta::assert_snapshot!(shown); }",
            "#[test] fn t() { cmd.assert().success(); }",
            "#[test] fn t() { if bad { panic!() } }",
            "#[test] fn t() { run().unwrap(); }",
            "#[test] fn t() { proptest! { |x| { run(x).unwrap() } } }",
            "#[test] #[should_panic] fn t() { run(); }",
            "#[test_case(1 => 2)] fn t(n: u8) -> u8 { run(n) }",
            "#[test] fn t() -> Result<(), E> { run()?; Ok(()) }",
            "#[test] fn t() -> Result<(), E> { run() }",
            "#[test] fn t() -> Result<(), E> { if bad { return Err(E); } Ok(()) }",
            "fn is_send<T: Send>() {}",
        ] {
            assert!(first_fails(source), "{source}");
        }
    }

    #[test]
    fn a_function_that_only_runs_the_code_cannot_fail_a_test() {
        for source in [
            "#[test] fn t() { run(); }",
            "#[test] fn t() { println!(\"assert unwrap\"); }",
            "#[test] fn t() -> Result<(), E> { let _ = run(); Ok(()) }",
            "#[test] fn t() -> () { run() }",
            "#[test] fn t() { fn inner() { assert!(ok) } }",
            "fn helper() -> Result<(), E> { run() }",
            "fn nothing() {}",
        ] {
            assert!(!first_fails(source), "{source}");
        }
    }

    #[test]
    fn the_words_of_arguments_can_hold_an_assertion() {
        assert!(could_assert("x => { my_assert_eq(x) }"));
        assert!(could_assert("x . unwrap ()"));
        assert!(!could_assert("\"assert\" , reassert , unwrapped"));
    }

    #[test]
    fn a_type_has_a_base_name() {
        for (name, base) in [
            ("& mut doubles :: Fake < 'a >", "Fake"),
            ("dyn Port", "Port"),
            ("", ""),
            ("[u8 ; 4]", "4"),
        ] {
            assert_eq!(base_type(name), base, "{name}");
        }
    }

    #[test]
    fn a_method_knows_its_type_and_whether_a_trait_asks_for_it() {
        let workspace = krate(&[(
            "tests/a.rs",
            "impl Port for super::Fake<u8> { fn a() {} } impl Fake { fn b() {} } fn c() {}",
        )]);
        let found: Vec<(Option<String>, bool)> = test_functions(&workspace.modules)
            .iter()
            .map(|function| (function.implemented_type(), function.implements_trait()))
            .collect();
        let fake = || Some("Fake".to_string());
        assert_eq!(found, [(fake(), true), (fake(), false), (None, false)]);
    }
}
