//! Are there tests in each layer, and does the fast one stay inside its own process?

use std::collections::{BTreeMap, HashMap, HashSet};

use serde_json::{json, Value};

use super::paths;
use crate::facts::Call;
use crate::functions::{test_functions, Function};
use crate::imports::Imports;
use crate::module::Module;
use crate::reach::{reached_by_path, Reach};
use crate::verdict::{Place, Verdict};
use crate::workspace::Workspace;

/// Reading a command back, and starting it.
const COMMAND_READS: [&str; 4] = ["get_args", "get_current_dir", "get_envs", "get_program"];
const COMMAND_STARTS: [&str; 4] = ["exec", "output", "spawn", "status"];

/// A call in test code under `src` that reaches outside the test process.
struct FastReach<'w> {
    place: Place,
    call: &'w str,
    reach: Reach,
    /// A gateway's own tests read differently from a rule's tests.
    implementation_does_too: bool,
}

/// Judge the workspace.
pub fn check(workspace: &Workspace) -> Verdict {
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

    let shown = json!({
        "inline_unit_modules": inline,
        "integration_test_files": integration,
        "documented_examples": documented_examples(workspace),
        "fast_layer_reaches": reaches.iter().map(FastReach::signal).collect::<Vec<_>>(),
    });
    let mut evidence = Vec::new();
    if inline.is_empty() {
        evidence.push("no inline #[cfg(test)] module for unit-level behaviour".to_string());
    }
    if integration.is_empty() {
        evidence.push("no tests/*.rs for wiring and cross-module behaviour".to_string());
    }
    let mut counts: BTreeMap<&str, usize> = BTreeMap::new();
    for reach in &reaches {
        *counts.entry(reach.reach.label()).or_default() += 1;
    }
    for (label, count) in counts {
        evidence.push(format!(
            "{count} call(s) in the tests under src reach {label}"
        ));
    }
    if !evidence.is_empty() {
        let mut seen = HashSet::new();
        let places = reaches.into_iter().map(|reach| reach.place);
        let places = places.filter(|place| seen.insert(place.clone())).collect();
        return Verdict::refuted(shown, evidence, places);
    }
    Verdict::unproven(
        shown,
        vec![
            "unit tests and integration tests are both present, and no test under src was found \
             to call the file system, the network, another process, the clock, sleep or \
             randomness itself"
                .to_string(),
            "A check cannot tell whether each behavior is tested in the layer that suits it, \
             or whether the code a test runs reaches outside."
                .to_string(),
        ],
    )
}

fn documented_examples(workspace: &Workspace) -> Vec<String> {
    workspace
        .production()
        .flat_map(|module| {
            let items = module.facts.items.iter();
            items
                .filter(|item| item.doc.contains("```"))
                .map(|item| module.label_of(item))
        })
        .collect()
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
            if function.is_some_and(|function| is_harmless(reach, function)) {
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

/// Does what this function reaches cost a normal run nothing? A test marked
/// `#[ignore]` is not part of a normal run, so it is not in the fast layer.
fn is_harmless(reach: Reach, function: &Function<'_>) -> bool {
    match reach {
        _ if function.is_ignored() => true,
        Reach::Clock | Reach::Sleep => function.has_paused_clock(),
        Reach::Processes => only_builds_commands(&function.calls),
        _ => false,
    }
}

/// Does it look at a `Command` it made, and never start one?
fn only_builds_commands(calls: &[&Call]) -> bool {
    let calls_one_of =
        |names: [&str; 4]| calls.iter().any(|call| names.contains(&call.name.as_str()));
    calls_one_of(COMMAND_READS) && !calls_one_of(COMMAND_STARTS)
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

    use super::check;
    use crate::testing::krate;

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
}
