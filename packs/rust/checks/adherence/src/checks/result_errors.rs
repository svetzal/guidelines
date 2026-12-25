//! Does each `expect` and `unreachable!` that ships say why it never stops the process?
//!
//! Both are allowed when the message states a reason. The check reads the form of the
//! message. It reports every reason it accepted, because only a reader can tell whether
//! a reason is true. `unwrap`, `panic!`, `todo!` and `unimplemented!` are for Clippy to
//! refuse: the record names the rules.

use serde_json::json;

use super::{Finding, macro_finding, places, shipped_macros, signals};
use crate::facts::{Call, Kind, Visibility};
use crate::module::Module;
use crate::reasons::states_a_reason;
use crate::verdict::Verdict;
use crate::workspace::Workspace;

/// Judge the workspace.
pub fn check(workspace: &Workspace) -> Verdict {
    let (mut stated, expects) = split(shipped_expects(workspace).map(|(module, call)| {
        let message = call.message.as_deref().unwrap_or_default();
        (states_a_reason(message), expect_finding(module, call))
    }));
    let (stated_macros, unreachables) = split(
        shipped_macros(workspace.production(), &["unreachable"]).map(|(module, found)| {
            (
                states_a_reason(&found.arguments),
                macro_finding(module, found),
            )
        }),
    );
    stated.extend(stated_macros);
    let fallible = public_fallible_functions(workspace);

    let shown = json!({
        "public_fallible_functions": fallible,
        "expects_without_a_reason": signals(&expects),
        "unreachables_without_a_reason": signals(&unreachables),
        "stated_invariants": signals(&stated),
    });
    let mut evidence = Vec::new();
    if fallible.is_empty() {
        evidence.push("no public function returns a Result".to_string());
    }
    if !expects.is_empty() {
        evidence.push(format!(
            "{} expect outside test code with no stated reason why it cannot fail",
            expects.len()
        ));
    }
    if !unreachables.is_empty() {
        evidence.push(format!(
            "{} unreachable outside test code with no stated reason why the code cannot get there",
            unreachables.len()
        ));
    }
    let relied_on = format!(
        "{} place(s) rest on a stated reason why the code cannot fail",
        stated.len()
    );
    if !evidence.is_empty() {
        if !stated.is_empty() {
            evidence.push(relied_on);
        }
        return Verdict::refuted(shown, evidence, places(expects.iter().chain(&unreachables)));
    }
    Verdict::unproven(
        shown,
        vec![
            format!(
                "{} public function(s) return a Result, and no expect or unreachable outside \
                 test code lacks a stated reason",
                fallible.len()
            ),
            relied_on,
            "A check cannot tell whether a stated reason is true, or whether a failure the \
             caller should hear about is dropped or replaced by a default."
                .to_string(),
        ],
    )
}

/// The findings with a reason, and those without one.
fn split(found: impl Iterator<Item = (bool, Finding)>) -> (Vec<Finding>, Vec<Finding>) {
    let (mut with, mut without) = (Vec::new(), Vec::new());
    for (has_reason, finding) in found {
        if has_reason {
            with.push(finding);
        } else {
            without.push(finding);
        }
    }
    (with, without)
}

/// `self.expect(..)` is left out: it is the type's own method, such as a parser's.
fn shipped_expects(workspace: &Workspace) -> impl Iterator<Item = (&Module, &Call)> {
    workspace.production().flat_map(|module| {
        let expects = module.facts.calls.iter().filter(|call| {
            !call.in_test_scope && call.name == "expect" && !call.full.starts_with("self.")
        });
        expects.map(move |call| (module, call))
    })
}

fn expect_finding(module: &Module, call: &Call) -> Finding {
    let place = module.at(call.line);
    let mut signal = json!({"where": place.label(), "call": call.full});
    if let Some(message) = &call.message {
        signal["message"] = json!(message);
    }
    Finding { place, signal }
}

fn public_fallible_functions(workspace: &Workspace) -> Vec<String> {
    let mut found = Vec::new();
    for module in workspace.production() {
        for item in module.production_items() {
            let Kind::Function { returns, .. } = &item.kind else {
                continue;
            };
            let is_fallible = returns
                .as_ref()
                .is_some_and(|returned| returned.contains("Result"));
            if is_fallible && item.visibility != Visibility::Inherited {
                found.push(module.label_of(item));
            }
        }
    }
    found
}

#[cfg(test)]
mod tests {
    use serde_json::json;

    use super::check;
    use crate::testing::krate;

    fn judged(source: &str) -> serde_json::Value {
        check(&krate(&[("src/lib.rs", source)])).into_json()
    }

    #[test]
    fn an_expect_without_a_reason_refutes_the_intent() {
        let verdict = judged(
            "pub fn run() -> Result<(), E> {
                 a.expect(\"failed to read\");
                 b.expect(\"non-empty, checked above\");
                 self.expect(token);
                 unreachable!()
             }
             #[cfg(test)] mod tests { fn t() { c.expect(\"failed\"); } }",
        );
        assert_eq!(verdict["followed"], json!(false));
        assert_eq!(
            verdict["locations"],
            json!([{"path": "src/lib.rs", "line": 2}, {"path": "src/lib.rs", "line": 5}])
        );
        assert_eq!(
            verdict["signals"]["stated_invariants"],
            json!([{
                "where": "src/lib.rs:3",
                "call": "b.expect",
                "message": "\"non-empty, checked above\"",
            }])
        );
    }

    #[test]
    fn reasons_alone_prove_nothing() {
        let verdict = judged("pub fn run() -> Result<(), E> { Ok(()) }");
        assert_eq!(verdict["applicable"], json!(true));
        assert_eq!(verdict["followed"], json!(null));
    }
}
