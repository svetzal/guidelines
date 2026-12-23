//! Are there tests in each layer, do those that run on every build stay inside their own
//! process, and does each public function of a library have a doctest?

use std::collections::{BTreeMap, BTreeSet, HashMap, HashSet};

use serde_json::{json, Value};

use super::paths;
use crate::build_suite::{is_harmless, BuildSuite, OutsideTest, Reached};
use crate::facts::Doctest;
use crate::folder;
use crate::functions::{test_functions, Function};
use crate::imports::Imports;
use crate::module::Module;
use crate::public_api::{public_functions, PublicFunction};
use crate::reach::{reached_by_path, Reach};
use crate::verdict::{Place, Verdict};
use crate::workspace::Workspace;

/// Is a public function of a library without a doctest a fault?
///
/// A release toggle. The intent asks for a doctest on each, and the projects that adopted
/// it before that have none yet. So a check says how many are without one, and that
/// refutes nothing. Turn this on when those projects pass, and then take the toggle out.
const MISSING_DOCTESTS_ARE_FAULTS: bool = false;

/// Is a test in `tests/` that reaches outside the process, and is not marked `#[ignore]`,
/// a fault?
///
/// A release toggle, for the same reason and with the same end. The projects that adopted
/// the intent have such tests, because it did not ask to mark them.
const OUTSIDE_TESTS_ARE_FAULTS: bool = false;

/// Which findings refute the intent. The others are only told.
#[derive(Clone, Copy)]
struct Faults {
    missing_doctests: bool,
    outside_tests: bool,
}

/// A call in test code under `src` that reaches outside the test process.
struct FastReach<'w> {
    place: Place,
    call: &'w str,
    reach: Reach,
    /// A gateway's own tests read differently from a rule's tests.
    implementation_does_too: bool,
}

/// The public functions of the libraries, by what their documentation shows.
#[derive(Default)]
struct Doctests<'w> {
    present: Vec<PublicFunction<'w>>,
    missing: Vec<PublicFunction<'w>>,
    /// The documentation is not written in place, so nothing here says what is in it.
    unreadable: Vec<PublicFunction<'w>>,
    /// Without one, in a library that may be there only for the program of its package.
    of_a_program: Vec<PublicFunction<'w>>,
    /// How many functions the libraries offer that are there for other code.
    offered: usize,
    /// How many functions there are in the other libraries.
    offered_to_a_program: usize,
}

/// Judge the workspace.
pub fn check(workspace: &Workspace) -> Verdict {
    let faults = Faults {
        missing_doctests: MISSING_DOCTESTS_ARE_FAULTS,
        outside_tests: OUTSIDE_TESTS_ARE_FAULTS,
    };
    judge(workspace, faults)
}

fn judge(workspace: &Workspace, refuting: Faults) -> Verdict {
    let inline = paths(
        workspace
            .production()
            .filter(|module| module.has_inline_test_module()),
    );
    let integration = paths(
        workspace
            .modules
            .iter()
            .filter(|module| module.is_integration_test()),
    );
    let reaches = fast_layer_reaches(&workspace.modules);
    let suite = BuildSuite::of(workspace);
    let doctests = Doctests::of(workspace);

    let shown = json!({
        "inline_unit_modules": inline,
        "integration_test_files": integration,
        "fast_layer_reaches": reaches.iter().map(FastReach::signal).collect::<Vec<_>>(),
        "build_suite_tests_that_reach_outside":
            suite.outside.iter().map(OutsideTest::signal).collect::<Vec<_>>(),
        "public_functions_with_a_doctest": listed(&doctests.present),
        "public_functions_without_a_doctest": listed(&doctests.missing),
        "public_functions_without_a_doctest_beside_a_program": listed(&doctests.of_a_program),
        "public_functions_with_documentation_from_elsewhere": listed(&doctests.unreadable),
    });
    let mut faults = Vec::new();
    if inline.is_empty() {
        faults.push("no inline #[cfg(test)] module for unit-level behaviour".to_string());
    }
    if integration.is_empty() {
        faults.push("no tests/*.rs for wiring and cross-module behaviour".to_string());
    }
    let mut counts: BTreeMap<&str, usize> = BTreeMap::new();
    for reach in &reaches {
        *counts.entry(reach.reach.label()).or_default() += 1;
    }
    for (label, count) in counts {
        faults.push(format!(
            "{count} call(s) in the tests under src reach {label}"
        ));
    }
    let mut places: Vec<Place> = reaches.into_iter().map(|reach| reach.place).collect();
    let mut notes = Vec::new();
    let mut tell = |found: String, refutes: bool, found_at: Vec<Place>| {
        if refutes {
            faults.push(found);
            places.extend(found_at);
        } else {
            notes.push(format!("{found}, which does not refute the intent yet"));
        }
    };
    if !suite.outside.is_empty() {
        let found = format!(
            "{} of {} test(s) in tests/ that run by default reach outside the process, \
             themselves or through their helpers",
            suite.outside.len(),
            suite.tests
        );
        let found_at = suite.outside.iter().map(OutsideTest::place).collect();
        tell(found, refuting.outside_tests, found_at);
    }
    if !doctests.missing.is_empty() {
        let found = format!(
            "{} of {} public function(s) that a library offers its callers have no doctest",
            doctests.missing.len(),
            doctests.offered
        );
        let found_at = doctests.missing.iter().map(PublicFunction::place).collect();
        tell(found, refuting.missing_doctests, found_at);
    }
    notes.extend(doctests.notes());

    let verdict = if faults.is_empty() {
        let found = "unit tests and integration tests are both present, and no test under src was \
                     found to call the file system, the network, another process, the clock, \
                     sleep or randomness itself";
        let limits = "A check cannot tell whether each behavior is tested in the layer that suits \
                      it, or whether the code that a test calls outside the test code reaches outside.";
        let evidence = [vec![found.to_string()], notes, vec![limits.to_string()]].concat();
        Verdict::unproven(shown, evidence)
    } else {
        let mut seen = HashSet::new();
        places.retain(|place| seen.insert(place.clone()));
        Verdict::refuted(shown, [faults, notes].concat(), places)
    };
    match doctests.question() {
        Some((text, places)) => verdict.with_question(text, places),
        None => verdict,
    }
}

impl<'w> Doctests<'w> {
    fn of(workspace: &'w Workspace) -> Self {
        let modules = &workspace.modules;
        let packages: BTreeSet<&str> = modules
            .iter()
            .map(|module| module.package.as_str())
            .collect();
        let mut found = Self::default();
        for package in &packages {
            let manifest = workspace.manifests.of(package);
            let root = folder::plain(manifest.library_path().unwrap_or("src/lib.rs"));
            let mut files = workspace
                .production()
                .filter(|module| module.package == *package);
            let Some(root) = files.clone().find(|module| module.path_in_package == root) else {
                continue;
            };
            let has_a_program =
                manifest.declares_a_program() || files.any(Module::is_part_of_a_program);
            let is_beside_a_program =
                has_a_program && !workspace.manifests.is_used_by_another(package, &packages);
            for function in public_functions(modules, root) {
                found.add(function, is_beside_a_program);
            }
        }
        found
    }

    fn add(&mut self, function: PublicFunction<'w>, is_beside_a_program: bool) {
        let doctest = function.item.doctest;
        if doctest != Doctest::Unreadable {
            if is_beside_a_program {
                self.offered_to_a_program += 1;
            } else {
                self.offered += 1;
            }
        }
        match doctest {
            Doctest::Present => &mut self.present,
            Doctest::Unreadable => &mut self.unreadable,
            Doctest::Absent if is_beside_a_program => &mut self.of_a_program,
            Doctest::Absent => &mut self.missing,
        }
        .push(function);
    }

    /// What there is to say about them that is no fault.
    fn notes(&self) -> Vec<String> {
        let mut notes = Vec::new();
        if self.missing.is_empty() && self.offered > 0 {
            notes.push(format!(
                "each of the {} public function(s) that a library offers its callers has a doctest",
                self.offered
            ));
        }
        if !self.unreadable.is_empty() {
            notes.push(format!(
                "the documentation of {} public function(s) is not written in place, so a check \
                 cannot tell whether they have a doctest",
                self.unreadable.len()
            ));
        }
        notes
    }

    /// What a person decides, with the places it is about.
    fn question(&self) -> Option<(String, Vec<Place>)> {
        let without = &self.of_a_program;
        (!without.is_empty()).then(|| {
            let text = format!(
                "{} of {} public function(s) have no doctest in a library beside a program, which \
                 no other package here depends on. A person decides whether that library is only \
                 for its program, and so needs none.",
                without.len(),
                self.offered_to_a_program
            );
            (text, without.iter().map(PublicFunction::place).collect())
        })
    }
}

impl PublicFunction<'_> {
    fn place(&self) -> Place {
        self.module.at(self.item.line)
    }
}

fn listed(functions: &[PublicFunction<'_>]) -> Vec<Value> {
    let signal = |function: &PublicFunction<'_>| {
        json!({
            "where": function.place().label(),
            "function": function.module.label_of(function.item),
        })
    };
    functions.iter().map(signal).collect()
}

impl OutsideTest<'_> {
    fn place(&self) -> Place {
        self.module.at(self.line)
    }

    fn signal(&self) -> Value {
        json!({
            "where": self.place().label(),
            "test": self.name,
            "reaches": self.reaches.iter().map(Reached::signal).collect::<Vec<_>>(),
        })
    }
}

impl Reached<'_> {
    fn signal(&self) -> Value {
        json!({
            "reaches": self.reach.label(),
            "call": self.call,
            "where": self.place.label(),
            "through": self.through,
        })
    }
}

impl FastReach<'_> {
    fn signal(&self) -> Value {
        json!({
            "where": self.place.label(),
            "call": self.call,
            "reaches": self.reach.label(),
            "implementation_does_too": self.implementation_does_too,
        })
    }
}

/// The calls in test code under `src` that reach outside the test process.
fn fast_layer_reaches(modules: &[Module]) -> Vec<FastReach<'_>> {
    let imports = Imports::of(modules);
    let functions = test_functions(modules);
    let functions: HashMap<(&str, &str), &Function<'_>> = functions
        .iter()
        .map(|function| ((&*function.module.path, &*function.item.path), function))
        .collect();
    let mut found = Vec::new();
    for module in modules.iter().filter(|module| module.is_under_src()) {
        let names = imports.names(module);
        let mut implementation = None;
        for call in module.facts.calls.iter().filter(|call| call.in_test_scope) {
            let Some(reach) = names.reached(call) else {
                continue;
            };
            let function = functions.get(&(&*module.path, &*call.in_item));
            if function.is_some_and(|function| is_harmless(reach, function, &function.calls)) {
                continue;
            }
            let implementation =
                implementation.get_or_insert_with(|| implementation_reaches(&imports, module));
            found.push(FastReach {
                place: module.at(call.line),
                call: &call.full,
                reach,
                implementation_does_too: implementation.contains(&reach),
            });
        }
    }
    found
}

/// What the production code that these tests sit beside reaches.
fn implementation_reaches<'w>(imports: &Imports<'w>, module: &'w Module) -> HashSet<Reach> {
    let Some(implementation) = imports.implementation_of(module) else {
        return HashSet::new();
    };
    let names = imports.names(implementation);
    let calls = implementation.facts.calls.iter();
    let called = calls
        .filter(|call| !call.in_test_scope)
        .filter_map(|call| names.reached(call));
    // A file that imports `std::process::Command` may only receive one and run it.
    implementation
        .uses()
        .filter_map(|path| reached_by_path(&format!("{path}::call")))
        .chain(called)
        .collect()
}

#[cfg(test)]
mod tests {
    use serde_json::json;

    use super::{check, judge, Faults};
    use crate::testing::{krate, read};
    use crate::workspace::Workspace;

    fn reaches(source: &str) -> Vec<(String, bool)> {
        let workspace = krate(&[("src/lib.rs", source)]);
        let verdict = check(&workspace).into_json();
        verdict["signals"]["fast_layer_reaches"]
            .as_array()
            .unwrap()
            .iter()
            .map(|reach| {
                (
                    reach["reaches"].as_str().unwrap().to_string(),
                    reach["implementation_does_too"] == json!(true),
                )
            })
            .collect()
    }

    #[test]
    fn a_unit_test_that_reaches_outside_is_found() {
        assert_eq!(
            reaches("#[cfg(test)] mod tests { #[test] fn t() { std::fs::read(a); } }"),
            [("the file system".to_string(), false)]
        );
        assert_eq!(
            reaches("use std::fs; #[test] fn t() { fs::read(a); }"),
            [("the file system".to_string(), true)]
        );
    }

    #[test]
    fn some_reaches_cost_a_normal_run_nothing() {
        for source in [
            "#[test] #[ignore = \"slow\"] fn t() { std::fs::read(a); }",
            "#[tokio::test(start_paused = true)] async fn t() { tokio::time::sleep(a).await; }",
            "#[test] fn t() { let c = std::process::Command::new(a); c.get_args(); }",
            "fn shipped() { std::fs::read(a); }",
        ] {
            assert_eq!(reaches(source), [], "{source}");
        }
        assert_eq!(
            reaches(
                "#[test] fn t() { let c = std::process::Command::new(a); c.get_args(); \
                 c.output(); }"
            )
            .len(),
            1
        );
    }

    #[test]
    fn a_missing_layer_refutes_the_intent() {
        let verdict = check(&krate(&[("src/lib.rs", "")])).into_json();
        assert_eq!(
            verdict["evidence"],
            json!([
                "no inline #[cfg(test)] module for unit-level behaviour",
                "no tests/*.rs for wiring and cross-module behaviour",
            ])
        );
    }

    const NEITHER: Faults = Faults {
        missing_doctests: false,
        outside_tests: false,
    };
    const DOCTESTS: Faults = Faults {
        missing_doctests: true,
        ..NEITHER
    };
    const OUTSIDE: Faults = Faults {
        outside_tests: true,
        ..NEITHER
    };

    /// Both layers of tests. Of the tests in `tests/`, one reaches outside through a
    /// helper, one is ignored and one stays inside.
    fn with_an_outside_test() -> Workspace {
        krate(&[
            ("src/lib.rs", TESTS),
            (
                "tests/a.rs",
                "fn made() { std::fs::read(a); }
                 #[test]
                 fn outside() { made(); }
                 #[test] #[ignore = \"integration: a file\"] fn marked() { made(); }
                 #[test] fn inside() {}",
            ),
        ])
    }

    #[test]
    fn while_its_toggle_is_off_a_test_that_reaches_outside_refutes_nothing() {
        let verdict = judge(&with_an_outside_test(), NEITHER).into_json();
        assert_eq!(verdict["followed"], json!(null));
        assert_eq!(verdict["locations"], json!([]));
        assert_eq!(
            verdict["evidence"][1],
            json!(
                "1 of 2 test(s) in tests/ that run by default reach outside the process, \
                 themselves or through their helpers, which does not refute the intent yet"
            )
        );
        assert_eq!(
            verdict["signals"]["build_suite_tests_that_reach_outside"],
            json!([{
                "where": "tests/a.rs:3",
                "test": "outside",
                "reaches": [{
                    "reaches": "the file system",
                    "call": "std::fs::read",
                    "where": "tests/a.rs:1",
                    "through": ["made"],
                }],
            }])
        );
        assert_eq!(verdict["signals"]["fast_layer_reaches"], json!([]));
    }

    #[test]
    fn once_its_toggle_is_on_a_test_that_reaches_outside_is_a_fault() {
        let verdict = judge(&with_an_outside_test(), OUTSIDE).into_json();
        assert_eq!(verdict["followed"], json!(false));
        assert_eq!(
            verdict["evidence"],
            json!([
                "1 of 2 test(s) in tests/ that run by default reach outside the process, \
                 themselves or through their helpers"
            ])
        );
        assert_eq!(
            verdict["locations"],
            json!([{"path": "tests/a.rs", "line": 3}])
        );
    }

    #[test]
    fn once_its_toggle_is_on_tests_that_stay_inside_have_no_fault() {
        let verdict = judge(&library(""), OUTSIDE).into_json();
        assert_eq!(verdict["followed"], json!(null));
        assert_eq!(verdict["evidence"].as_array().unwrap().len(), 2);
    }

    const WITH: &str = "/// ```\n/// f();\n/// ```\n";
    const TESTS: &str = "#[cfg(test)] mod tests {}\n";

    /// A crate with both layers of tests, and this in its library.
    fn library(source: &str) -> Workspace {
        krate(&[
            ("src/lib.rs", &format!("{TESTS}{source}")),
            ("tests/a.rs", ""),
        ])
    }

    /// The places in the lists of functions: without a doctest, the same beside a
    /// program, and with one.
    fn listed(workspace: &Workspace) -> [Vec<String>; 3] {
        let verdict = check(workspace).into_json();
        [
            "public_functions_without_a_doctest",
            "public_functions_without_a_doctest_beside_a_program",
            "public_functions_with_a_doctest",
        ]
        .map(|name| {
            let functions = verdict["signals"][name].as_array().unwrap().iter();
            functions
                .map(|function| function["where"].as_str().unwrap().to_string())
                .collect()
        })
    }

    #[test]
    fn a_public_function_is_listed_by_whether_it_has_a_doctest() {
        let workspace = library(&format!("pub fn a() {{}}\n{WITH}pub fn b() {{}}"));
        assert_eq!(
            listed(&workspace),
            [vec!["src/lib.rs:2"], vec![], vec!["src/lib.rs:6"]]
        );
        let verdict = check(&workspace).into_json();
        assert_eq!(
            verdict["signals"]["public_functions_without_a_doctest"],
            json!([{"where": "src/lib.rs:2", "function": "src/lib.rs::a"}])
        );
    }

    #[test]
    fn while_the_toggle_is_off_a_missing_doctest_refutes_nothing() {
        let workspace = library(&format!("pub fn a() {{}}\n{WITH}pub fn b() {{}}"));
        let verdict = judge(&workspace, NEITHER).into_json();
        assert_eq!(verdict["followed"], json!(null));
        assert_eq!(verdict["locations"], json!([]));
        assert_eq!(
            verdict["evidence"][1],
            json!(
                "1 of 2 public function(s) that a library offers its callers have no doctest, \
                 which does not refute the intent yet"
            )
        );
    }

    #[test]
    fn while_the_toggle_is_off_another_fault_has_no_place_of_a_function() {
        let workspace = krate(&[("src/lib.rs", "pub fn a() {}")]);
        let verdict = judge(&workspace, NEITHER).into_json();
        assert_eq!(verdict["followed"], json!(false));
        assert_eq!(verdict["locations"], json!([]));
        assert_eq!(verdict["evidence"].as_array().unwrap().len(), 3);
    }

    #[test]
    fn once_the_toggle_is_on_a_missing_doctest_is_a_fault() {
        let verdict = judge(&library("pub fn a() {}"), DOCTESTS).into_json();
        assert_eq!(verdict["followed"], json!(false));
        assert_eq!(
            verdict["evidence"],
            json!(["1 of 1 public function(s) that a library offers its callers have no doctest"])
        );
        assert_eq!(
            verdict["locations"],
            json!([{"path": "src/lib.rs", "line": 2}])
        );
    }

    #[test]
    fn once_the_toggle_is_on_a_library_with_every_doctest_has_no_fault() {
        let verdict = judge(&library(&format!("{WITH}pub fn a() {{}}")), DOCTESTS).into_json();
        assert_eq!(verdict["followed"], json!(null));
        assert_eq!(
            verdict["evidence"][1],
            json!(
                "each of the 1 public function(s) that a library offers its callers has a doctest"
            )
        );
    }

    #[test]
    fn documentation_from_elsewhere_is_no_fault() {
        let workspace = library("#[doc = include_str!(\"a.md\")] pub fn a() {}");
        let verdict = judge(&workspace, DOCTESTS).into_json();
        assert_eq!(verdict["followed"], json!(null));
        assert_eq!(
            verdict["signals"]["public_functions_with_documentation_from_elsewhere"],
            json!([{"where": "src/lib.rs:2", "function": "src/lib.rs::a"}])
        );
        assert_eq!(
            verdict["evidence"][1],
            json!(
                "the documentation of 1 public function(s) is not written in place, so a check \
                 cannot tell whether they have a doctest"
            )
        );
    }

    /// A package with a library and a program, and another package.
    fn with_a_program(other: &str) -> Workspace {
        read(&[
            ("a/Cargo.toml", "[package]\nname = \"a\""),
            ("a/src/lib.rs", &format!("{TESTS}pub fn f() {{}}")),
            ("a/src/main.rs", "pub fn g() {}"),
            ("a/tests/a.rs", ""),
            (
                "b/Cargo.toml",
                &format!("[package]\nname = \"b\"\n[dependencies]\n{other}"),
            ),
            ("b/src/main.rs", ""),
        ])
        .unwrap()
    }

    #[test]
    fn a_library_only_its_own_program_can_use_is_for_a_person_to_judge() {
        let workspace = with_a_program("");
        assert_eq!(listed(&workspace), [vec![], vec!["a/src/lib.rs:2"], vec![]]);
        let verdict = judge(&workspace, DOCTESTS).into_json();
        assert_eq!(verdict["followed"], json!(null));
        assert_eq!(
            verdict["to_judge"][0]["locations"],
            json!([{"path": "a/src/lib.rs", "line": 2}])
        );
        assert_eq!(verdict["evidence"][2], verdict["to_judge"][0]["text"]);
    }

    #[test]
    fn a_library_that_another_package_depends_on_offers_its_functions() {
        let workspace = with_a_program("a = { path = \"../a\" }");
        assert_eq!(listed(&workspace), [vec!["a/src/lib.rs:2"], vec![], vec![]]);
        assert_eq!(
            judge(&workspace, DOCTESTS).into_json()["followed"],
            json!(false)
        );
    }

    #[test]
    fn a_package_with_only_a_program_offers_nothing() {
        let workspace = krate(&[
            ("src/main.rs", "pub mod a; pub fn f() {}"),
            ("src/a.rs", "pub fn g() {}"),
        ]);
        assert_eq!(listed(&workspace), [vec![""; 0], vec![], vec![]]);
        let evidence = check(&workspace).into_json()["evidence"].to_string();
        assert!(!evidence.contains("doctest"), "{evidence}");
    }

    #[test]
    fn a_library_can_start_in_a_file_that_its_manifest_names() {
        let workspace = read(&[
            (
                "Cargo.toml",
                "[package]\nname = \"a\"\n[lib]\npath = \"./src/api.rs\"",
            ),
            ("src/api.rs", "pub mod inner;"),
            ("src/inner.rs", "pub fn f() {}"),
            ("src/lib.rs", "pub fn g() {}"),
        ])
        .unwrap();
        assert_eq!(listed(&workspace), [vec!["src/inner.rs:1"], vec![], vec![]]);
    }
}
