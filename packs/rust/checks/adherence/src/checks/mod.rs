//! The checks, one module for each intent.
//!
//! That the thing a check looks for is absent is not a fault in itself. A check
//! answers that it is not applicable when nothing in the workspace raises its question,
//! and leaves it unproven when something does and no fault was found.

mod answer;
pub mod async_runtime;
pub mod async_std;
pub mod blocking_calls;
pub mod ci_cache;
mod deny_settings;
pub mod dependency_audit;
pub mod doctests;
pub mod edition_resolver;
pub mod failures_named;
pub mod features;
pub mod ffi_docs;
pub mod formatting;
pub mod functional_core;
pub mod fuzzing;
pub mod gateway_traits;
pub mod general_errors;
pub mod lint_policy;
pub mod lock_file;
mod low_level;
pub mod miri;
pub mod oldest_rust;
pub(crate) mod prose;
pub mod public_api_kept;
pub mod public_docs;
pub mod quality_gate;
pub mod result_errors;
pub mod safe_apis;
pub mod sanitizers;
pub mod shared_versions;
pub mod test_fakes;
pub mod test_layers;
pub mod tests_assert;
pub mod tracing;
pub mod zero_warnings;

use std::collections::BTreeSet;
use std::path::Path;

use serde_json::{json, Value};

use crate::config::Config;
use crate::facts::MacroCall;
use crate::folder;
use crate::gates::Gates;
use crate::module::Module;
use crate::refusal::Refusal;
use crate::repository::Repository;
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
    // These rest on manifests and gates, so a Rust file that does not parse takes nothing
    // from their answer.
    if let Some(verdict) = verdict_on_files(intent, &workspace, tree, root)? {
        return Ok(verdict);
    }
    let unread = workspace.unread()?;
    let verdict = verdict(intent, &workspace, tree, root, config)?;
    Ok(verdict.with_unread_files(&unread))
}

fn verdict_on_files(
    intent: &str,
    workspace: &Workspace,
    tree: &dyn SourceTree,
    root: &Path,
) -> Result<Option<Verdict>, Refusal> {
    let repository = Repository::around(tree, root);
    let gates = || Gates::read(&repository, workspace);
    let text = |name: &str| repository.text(&folder::join(&repository.project, name));
    Ok(Some(match intent {
        "craftsperson/rust/audit-dependencies-and-policy" => {
            dependency_audit::check(workspace, &gates()?, &repository)?
        }
        "craftsperson/rust/avoid-new-async-std-usage" => {
            let lock = match text("Cargo.lock")? {
                Some(lock) => Some(table("Cargo.lock", &lock)?),
                None => None,
            };
            async_std::check(workspace, lock.as_ref())
        }
        "craftsperson/rust/cache-rust-ci-artifacts" => ci_cache::check(workspace, &gates()?),
        "craftsperson/rust/centralize-curated-lint-policy" => lint_policy::check(workspace)?,
        "craftsperson/rust/centralize-workspace-dependencies" => shared_versions::check(workspace),
        "craftsperson/rust/detect-memory-and-race-faults-with-sanitizers" => {
            let gates = gates()?;
            sanitizers::check(workspace, &gates, &prose::prose(&repository, &gates)?)
        }
        "craftsperson/rust/detect-undefined-behavior-with-miri" => {
            let gates = gates()?;
            miri::check(workspace, &gates, &prose::prose(&repository, &gates)?)
        }
        "craftsperson/rust/enforce-zero-curated-warnings" => {
            zero_warnings::check(workspace, &gates()?)
        }
        "craftsperson/rust/fuzz-adversarial-input-surfaces" => {
            let gates = gates()?;
            fuzzing::check(workspace, &gates, &prose::prose(&repository, &gates)?)
        }
        "craftsperson/rust/preserve-async-runtime" => {
            let prose = prose::prose(&repository, &gates()?)?;
            async_runtime::check(workspace, &prose, |package| {
                let manifest = folder::join(package, "Cargo.toml");
                text(&manifest).ok().flatten()
            })
        }
        "craftsperson/rust/preserve-edition-and-resolver" => edition_resolver::check(workspace),
        "craftsperson/rust/preserve-feature-semantics" => features::check(workspace, &gates()?),
        "craftsperson/rust/preserve-msrv" => {
            let file = repository.nearest(&["rust-toolchain", "rust-toolchain.toml"])?;
            let pinned = file.and_then(|(_, text)| oldest_rust::channel(&text));
            oldest_rust::check(workspace, &gates()?, pinned.as_deref())
        }
        "craftsperson/rust/preserve-public-api-semantics" => {
            let gates = gates()?;
            public_api_kept::check(workspace, &gates, &prose::prose(&repository, &gates)?)
        }
        "craftsperson/rust/prevent-formatting-edition-churn" => {
            let settings = match repository.nearest(&[".rustfmt.toml", "rustfmt.toml"])? {
                Some((path, text)) => Some((repository.place(&path, 0), table(&path, &text)?)),
                None => None,
            };
            formatting::check(workspace, &gates()?, settings.as_ref())
        }
        "craftsperson/rust/run-complete-default-quality-gate" => {
            let gates = gates()?;
            quality_gate::check(workspace, &gates, &prose::prose(&repository, &gates)?)
        }
        "craftsperson/rust/run-doctests-alongside-nextest" => doctests::check(workspace, &gates()?),
        "craftsperson/rust/use-lockfiles-and-semver-ranges-by-artifact" => {
            let has_lock = text("Cargo.lock")?.is_some();
            lock_file::check(workspace, has_lock, text(".gitignore")?.as_deref())
        }
        _ => return Ok(None),
    }))
}

/// The content of a file that has to be TOML.
fn table(path: &str, text: &str) -> Result<toml::Table, Refusal> {
    text.parse().map_err(|fault: toml::de::Error| {
        Refusal::Unreadable(path.to_string(), fault.message().to_string())
    })
}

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
        "craftsperson/rust/aggregate-errors-only-at-boundaries" => {
            Ok(general_errors::check(workspace))
        }
        "craftsperson/rust/compile-public-documentation" => {
            let mut gates = public_docs::gate_files(tree, root)?;
            let followed = Gates::read(&Repository::around(tree, root), workspace)?;
            gates.extend(public_docs::gates_above(&followed));
            let inherited = match config.baseline_root()? {
                // A baseline that cannot be read takes nothing away.
                Some(root) => public_items(tree, &root).unwrap_or_default(),
                None => BTreeSet::new(),
            };
            Ok(public_docs::check(workspace, &gates, &inherited))
        }
        "craftsperson/rust/document-ffi-assumptions" => Ok(ffi_docs::check(workspace)),
        "craftsperson/rust/encapsulate-unsafe-behind-safe-apis" => Ok(safe_apis::check(workspace)),
        "craftsperson/rust/isolate-functional-core-from-effects" => {
            functional_core::check(workspace, &config.business_rules()?)
        }
        "craftsperson/rust/keep-blocking-work-out-of-async-tasks" => {
            Ok(blocking_calls::check(workspace))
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
