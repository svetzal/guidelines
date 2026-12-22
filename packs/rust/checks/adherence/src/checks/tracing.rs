//! Are the diagnostic messages trace events with named fields?
//!
//! What a program prints for the person who runs it is not a diagnostic message. So in a
//! package that builds a program, and in the libraries of the workspace that it uses, a
//! print is a finding only when it is `dbg!` or is tagged like a log line. Any other
//! library does not own the output of the process it runs in, so there any print is a
//! finding, except the lines a build script sends to Cargo.

use std::collections::{BTreeMap, BTreeSet};

use serde_json::json;

use super::{macro_finding, places, shipped_macros, signals, Finding};
use crate::manifest::packages_of_programs;
use crate::prints::{
    has_named_fields, interpolates, is_diagnostic_print, speaks_to_cargo, PRINT_MACROS,
};
use crate::refusal::Refusal;
use crate::verdict::Verdict;
use crate::workspace::Workspace;

const LOG_MACROS: [&str; 5] = ["trace", "debug", "info", "warn", "error"];

const TRACING_MACROS: [&str; 12] = [
    "trace",
    "debug",
    "info",
    "warn",
    "error",
    "span",
    "trace_span",
    "debug_span",
    "info_span",
    "warn_span",
    "error_span",
    "event",
];

/// Judge the workspace.
pub fn check(workspace: &Workspace) -> Result<Verdict, Refusal> {
    let programs = programs(workspace)?;
    let tracing = packages_using("tracing", workspace)?;
    let logging = packages_using("log", workspace)?;

    let mut diagnostic = Vec::new();
    let mut in_libraries = Vec::new();
    for (module, print) in shipped_macros(workspace.production(), &PRINT_MACROS) {
        if programs.contains(&module.package) {
            if is_diagnostic_print(&print.name, &print.arguments) {
                diagnostic.push(macro_finding(module, print));
            }
        } else if !speaks_to_cargo(&print.arguments) {
            in_libraries.push(macro_finding(module, print));
        }
    }
    let logged: Vec<Finding> = shipped_macros(workspace.production(), &LOG_MACROS)
        .filter(|(module, _)| {
            logging.contains(module.package.as_str()) && !tracing.contains(module.package.as_str())
        })
        .map(|(module, found)| macro_finding(module, found))
        .collect();

    let mut emissions = Vec::new();
    let mut structured = Vec::new();
    let mut interpolated = Vec::new();
    let traced = shipped_macros(workspace.production(), &TRACING_MACROS)
        .filter(|(module, _)| tracing.contains(module.package.as_str()));
    for (module, event) in traced {
        emissions.push(macro_finding(module, event));
        if has_named_fields(&event.name, &event.arguments) {
            structured.push(macro_finding(module, event));
        }
        if interpolates(&event.arguments) {
            interpolated.push(macro_finding(module, event));
        }
    }
    let instrumented = instrumented_functions(workspace);
    // `#[instrument]` records the arguments of the function under their names.
    if !structured.is_empty() || !instrumented.is_empty() {
        interpolated.clear();
    }

    let shown = json!({
        "packages_of_programs": programs,
        "diagnostic_prints": signals(&diagnostic),
        "library_prints": signals(&in_libraries),
        "log_crate_messages": signals(&logged),
        "tracing_declared": !tracing.is_empty(),
        "tracing_emissions": signals(&emissions),
        "structured_emissions": signals(&structured),
        "instrumented_functions": instrumented,
    });
    let mut evidence = Vec::new();
    if !diagnostic.is_empty() {
        evidence.push(format!(
            "{} diagnostic message(s) are printed, not traced",
            diagnostic.len()
        ));
    }
    if !in_libraries.is_empty() {
        evidence.push(format!(
            "{} print macro(s) in a library that no program here uses, so its output belongs to \
             somebody else",
            in_libraries.len()
        ));
    }
    if !logged.is_empty() {
        evidence.push(format!(
            "{} diagnostic message(s) go through the log crate, not tracing",
            logged.len()
        ));
    }
    if !interpolated.is_empty() {
        let fault = "tracing emits interpolated strings rather than named fields";
        evidence.push(fault.to_string());
    }
    if !evidence.is_empty() {
        let faults = [&diagnostic, &in_libraries, &logged, &interpolated];
        let faults = places(faults.into_iter().flatten());
        return Ok(Verdict::refuted(shown, evidence, faults));
    }
    if emissions.is_empty() && instrumented.is_empty() {
        return Ok(Verdict::unproven(
            shown,
            vec![
                "no diagnostic messages were found, traced or printed".to_string(),
                "A check cannot tell whether the code has operations that are worth tracing."
                    .to_string(),
            ],
        ));
    }
    Ok(Verdict::unproven(
        shown,
        vec![
            format!(
                "{} of {} trace event(s) and span(s) carry named fields, {} function(s) are \
                 instrumented, and no diagnostic message is printed",
                structured.len(),
                emissions.len(),
                instrumented.len()
            ),
            "A check cannot tell whether every operation that needs a trace has one, or whether \
             its spans can be followed from one operation to the next."
                .to_string(),
        ],
    ))
}

/// The packages whose code runs as a program of this workspace. Cargo builds a program
/// from `src/main.rs`, from `src/bin/`, and from a `[[bin]]`.
fn programs(workspace: &Workspace) -> Result<BTreeSet<String>, Refusal> {
    let mut order = Vec::new();
    let mut builds = BTreeMap::new();
    for module in workspace.production() {
        let package = module.package.as_str();
        let is_root = module.path_in_package == "src/main.rs"
            || module.path_in_package.starts_with("src/bin/");
        let known = builds.entry(package).or_insert_with(|| {
            order.push(package);
            false
        });
        *known |= is_root;
    }
    let packages: Vec<(&str, bool)> = order
        .into_iter()
        .map(|package| (package, builds[package]))
        .collect();
    packages_of_programs(&workspace.manifests, &packages)
}

/// The packages that depend on this crate or name it in a `use`.
fn packages_using<'w>(name: &str, workspace: &'w Workspace) -> Result<BTreeSet<&'w str>, Refusal> {
    let mut found = BTreeSet::new();
    for module in workspace.production() {
        let package = module.package.as_str();
        if found.contains(package) {
            continue;
        }
        if workspace.manifests.of(package).names_dependency(name)?
            || module
                .uses()
                .any(|path| path.split("::").next() == Some(name))
        {
            found.insert(package);
        }
    }
    Ok(found)
}

fn instrumented_functions(workspace: &Workspace) -> Vec<String> {
    let mut found = Vec::new();
    for module in workspace.production() {
        for item in module.production_items() {
            if item.attrs.iter().any(|attr| attr.contains("instrument")) {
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
    use crate::testing::read;

    fn evidence(dependencies: &str, path: &str, source: &str) -> serde_json::Value {
        let manifest = format!("[package]\nname = \"x\"\n[dependencies]\n{dependencies}");
        let workspace = read(&[("Cargo.toml", &manifest), (path, source)]).unwrap();
        check(&workspace).unwrap().into_json()["evidence"][0].clone()
    }

    #[test]
    fn a_print_is_judged_by_who_reads_it() {
        let print = "fn f() { println!(\"3 rows\"); }";
        assert_eq!(
            evidence("", "src/main.rs", print),
            json!("no diagnostic messages were found, traced or printed")
        );
        assert_eq!(
            evidence("", "src/lib.rs", print),
            json!(
                "1 print macro(s) in a library that no program here uses, so its output belongs \
                 to somebody else"
            )
        );
        assert_eq!(
            evidence("", "src/bin/x.rs", "fn f() { dbg!(rows); }"),
            json!("1 diagnostic message(s) are printed, not traced")
        );
    }

    #[test]
    fn the_log_crate_and_text_with_data_in_it_are_faults() {
        let event = "fn f() { info!(\"read {n} rows\"); }";
        assert_eq!(
            evidence("log = \"1\"", "src/lib.rs", event),
            json!("1 diagnostic message(s) go through the log crate, not tracing")
        );
        assert_eq!(
            evidence("tracing = \"1\"", "src/lib.rs", event),
            json!("tracing emits interpolated strings rather than named fields")
        );
    }

    #[test]
    fn one_event_with_fields_shows_that_the_project_knows_how() {
        assert_eq!(
            evidence(
                "tracing = \"1\"",
                "src/lib.rs",
                "fn f() { info!(\"read {n} rows\"); info!(rows = n, \"read\"); }"
            ),
            json!(
                "1 of 2 trace event(s) and span(s) carry named fields, 0 function(s) are \
                 instrumented, and no diagnostic message is printed"
            )
        );
    }
}
