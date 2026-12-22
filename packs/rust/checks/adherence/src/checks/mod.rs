//! The checks, one module for each intent.
//!
//! That the thing a check looks for is absent is not a fault in itself. A check
//! answers that it is not applicable when nothing in the workspace raises its question,
//! and leaves it unproven when something does and no fault was found.

pub mod failures_named;
pub mod functional_core;
pub mod gateway_traits;
pub mod lint_policy;
pub mod public_docs;
pub mod result_errors;
pub mod test_fakes;
pub mod test_layers;
pub mod tests_assert;
pub mod tracing;

use std::collections::BTreeSet;
use std::path::Path;

use serde_json::{json, Value};

use crate::config::Config;
use crate::facts::MacroCall;
use crate::module::Module;
use crate::refusal::Refusal;
use crate::tree::SourceTree;
use crate::verdict::{Place, Verdict};
use crate::workspace::{public_items, Workspace};

/// Judge the project in a folder on one intent.
pub fn judge(
    intent: &str,
    tree: &dyn SourceTree,
    root: &Path,
    config: &Config,
) -> Result<Verdict, Refusal> {
    let workspace = Workspace::read(tree, root)?;
    if intent == LINT_POLICY {
        // It reads no Rust, so a file that does not parse takes nothing from its answer.
        return lint_policy::check(&workspace);
    }
    let unread = workspace.unread()?;
    let verdict = verdict(intent, &workspace, tree, root, config)?;
    Ok(verdict.with_unread_files(&unread))
}

const LINT_POLICY: &str = "craftsperson/rust/centralize-curated-lint-policy";

fn verdict(
    intent: &str,
    workspace: &Workspace,
    tree: &dyn SourceTree,
    root: &Path,
    config: &Config,
) -> Result<Verdict, Refusal> {
    match intent {
        "craftsperson/cover-edge-cases-and-failure-paths" => Ok(failures_named::check(workspace)),
        "craftsperson/test-observable-behavior" => Ok(tests_assert::check(workspace)),
        "craftsperson/rust/compile-public-documentation" => {
            let gates = public_docs::gate_files(tree, root)?;
            let inherited = match config.baseline_root()? {
                // A baseline that cannot be read takes nothing away.
                Some(root) => public_items(tree, &root).unwrap_or_default(),
                None => BTreeSet::new(),
            };
            Ok(public_docs::check(workspace, &gates, &inherited))
        }
        "craftsperson/rust/isolate-functional-core-from-effects" => {
            functional_core::check(workspace, &config.business_rules()?)
        }
        "craftsperson/rust/prefer-fakes-at-boundaries" => Ok(test_fakes::check(workspace)),
        "craftsperson/rust/put-gateways-at-effect-boundaries" => {
            Ok(gateway_traits::check(workspace))
        }
        "craftsperson/rust/use-purpose-specific-test-layers" => Ok(test_layers::check(workspace)),
        "craftsperson/rust/use-results-for-recoverable-library-errors" => {
            Ok(result_errors::check(workspace))
        }
        "craftsperson/rust/use-structured-tracing" => tracing::check(workspace),
        _ => Err(Refusal::UnknownIntent(intent.to_string())),
    }
}

/// Something found at a place, as the signals show it.
struct Finding {
    place: Place,
    signal: Value,
}

fn signals(findings: &[Finding]) -> Vec<&Value> {
    findings.iter().map(|finding| &finding.signal).collect()
}

fn places<'f>(findings: impl IntoIterator<Item = &'f Finding>) -> Vec<Place> {
    findings
        .into_iter()
        .map(|finding| finding.place.clone())
        .collect()
}

/// The invocations of these macros outside test code, each with its file.
fn shipped_macros<'w>(
    modules: impl Iterator<Item = &'w Module>,
    names: &'w [&'w str],
) -> impl Iterator<Item = (&'w Module, &'w MacroCall)> {
    modules.flat_map(move |module| {
        module
            .facts
            .macros
            .iter()
            .filter(|found| !found.in_test_scope && names.contains(&found.name.as_str()))
            .map(move |found| (module, found))
    })
}

fn macro_finding(module: &Module, found: &MacroCall) -> Finding {
    let place = module.at(found.line);
    Finding {
        signal: json!({
            "where": place.label(),
            "macro": found.name,
            "arguments": found.arguments,
        }),
        place,
    }
}

/// The names of the files.
fn paths<'w>(modules: impl Iterator<Item = &'w Module>) -> Vec<&'w str> {
    modules.map(|module| module.path.as_str()).collect()
}
