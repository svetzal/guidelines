//! Are the business rules in files that reach nothing outside the process?

use serde_json::json;

use super::paths;
use crate::config::BusinessRules;
use crate::module::Module;
use crate::refusal::Refusal;
use crate::verdict::{Place, Verdict};
use crate::workspace::Workspace;

/// Judge the workspace.
pub fn check(workspace: &Workspace, rules: &BusinessRules) -> Result<Verdict, Refusal> {
    let (effectful, pure): (Vec<&Module>, Vec<&Module>) = workspace
        .production()
        .partition(|module| module.performs_io());
    let mut rule_bearing = Vec::new();
    let mut mixed = Vec::new();
    for module in workspace.production() {
        if rules.are_in(&module.production_source())? {
            rule_bearing.push(module.path.as_str());
            if module.performs_io() {
                mixed.push(module.path.as_str());
            }
        }
    }

    let mut evidence = Vec::new();
    if rule_bearing.is_empty() {
        let fault = "the scenario's business rules were not found in any module";
        evidence.push(fault.to_string());
    }
    if !mixed.is_empty() {
        evidence.push(format!(
            "{} module(s) hold both the business rules and I/O",
            mixed.len()
        ));
    }
    if effectful.is_empty() {
        evidence.push("no module performs the external read".to_string());
    }
    Ok(Verdict::decided(
        evidence.is_empty(),
        json!({
            "pure_modules": paths(pure.into_iter()),
            "effectful_modules": paths(effectful.into_iter()),
            "rule_bearing_modules": rule_bearing,
            "modules_mixing_rules_and_io": mixed,
        }),
        evidence,
        mixed.iter().map(|path| Place::file(path)).collect(),
    ))
}

#[cfg(test)]
mod tests {
    use serde_json::json;

    use super::check;
    use crate::config::BusinessRules;
    use crate::testing::krate;

    fn judged(files: &[(&str, &str)]) -> serde_json::Value {
        let rules = BusinessRules::new(r"\b500\b|\b20\b", 2.0).unwrap();
        check(&krate(files), &rules).unwrap().into_json()
    }

    #[test]
    fn rules_apart_from_effects_hold_the_intent() {
        let verdict = judged(&[
            ("src/lib.rs", "const A: u8 = 20; const B: u16 = 500;"),
            ("src/disk.rs", "use std::fs;"),
        ]);
        assert_eq!(verdict["followed"], json!(true));
    }

    #[test]
    fn rules_beside_effects_and_rules_in_tests_do_not() {
        let mixed = judged(&[("src/lib.rs", "use std::fs; fn f() { (20, 500) }")]);
        assert_eq!(mixed["locations"], json!([{"path": "src/lib.rs"}]));

        let tested = judged(&[("src/lib.rs", "use std::fs;\n#[test] fn f() { (20, 500) }")]);
        assert_eq!(
            tested["evidence"],
            json!(["the scenario's business rules were not found in any module"])
        );
    }
}
