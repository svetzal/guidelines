//! Does a gate run Miri on unsafe code that it can run?

use serde_json::json;

use super::answer::Answer;
use super::low_level::{LowLevel, low_level, shown};
use super::prose::{Prose, look_or_read, reasons};
use crate::gates::{Gates, Run};
use crate::verdict::{Place, Verdict};
use crate::workspace::Workspace;

/// Judge the project.
pub fn check(workspace: &Workspace, gates: &Gates, prose: &[Prose]) -> Verdict {
    let found = low_level(workspace);
    let signals = json!({
        "gates": gates.signals(),
        "packages_with_unsafe_code": found.iter().map(|it| json!({
            "package": it.package,
            "places": it.places.len(),
            "is_at_a_border_with_native_code": it.is_at_a_border,
            "has_tests": it.has_tests,
        })).collect::<Vec<_>>(),
    });
    if found.is_empty() {
        let reason = "there is no unsafe code here that touches memory";
        return Verdict::not_applicable(signals, reason, Vec::new());
    }
    let mut answer = Answer::default();
    let search = gates.search(runs_miri).on_any_day();
    let able: Vec<Place> = found
        .iter()
        .filter(|it| it.has_tests)
        .flat_map(|it| it.for_miri.clone())
        .collect();
    if !able.is_empty() || !search.is_empty() {
        let what = if able.is_empty() {
            "cargo miri test".to_string()
        } else {
            format!("cargo miri test, for the unsafe code at {}", shown(&able))
        };
        let about = reasons(prose, &["miri"]);
        look_or_read(&mut answer, gates, &search, &what, about);
    } else {
        let is_native = |it: &&LowLevel<'_>| it.for_miri.is_empty();
        let (native, untested): (Vec<_>, Vec<_>) = found.iter().partition(is_native);
        let places = |found: Vec<&LowLevel<'_>>| -> Vec<Place> {
            found.iter().flat_map(|it| it.places.clone()).collect()
        };
        let (native, untested) = (places(native), places(untested));
        if !native.is_empty() {
            let text = format!(
                "no gate runs cargo miri test, and the unsafe code at {} is beside native code \
                 or for one processor, which Miri may not run: is there a part that it can?",
                shown(&native)
            );
            answer.question(text, native);
        }
        if !untested.is_empty() {
            let text = format!(
                "no test runs the unsafe code at {}, so there is nothing for Miri to run: does it \
                 need tests?",
                shown(&untested)
            );
            answer.question(text, untested);
        }
    }
    answer.into_verdict(
        signals,
        "A check cannot tell whether the tests reach the unsafe code, or whether Miri passes.",
    )
}

/// `cargo miri setup` runs nothing of the project.
fn runs_miri(run: &Run) -> bool {
    let Some(cargo) = run.cargo.as_ref().filter(|cargo| cargo.is("miri")) else {
        return false;
    };
    let mut words = cargo.arguments.iter().map(String::as_str);
    words.any(|word| matches!(word, "test" | "t" | "nextest" | "run" | "r"))
}

#[cfg(test)]
mod tests {
    use serde_json::json;

    use super::check;
    use crate::testing::{gated, gates, read, written_about};

    const TESTED: &str =
        "pub fn a(b: &[u8]) -> &str { unsafe { std::str::from_utf8_unchecked(b) } }
        #[cfg(test)] mod tests { #[test] fn a() { assert_eq!(super::a(b\"a\"), \"a\"); } }";

    fn answer(manifest: &str, source: &str, commands: &[&str], prose: &str) -> serde_json::Value {
        let manifest = format!("[package]\nname = \"a\"\n{manifest}");
        let files = [("Cargo.toml", manifest.as_str()), ("src/lib.rs", source)];
        let prose = written_about(prose);
        check(&read(&files).unwrap(), &gates(commands), &prose).into_json()
    }

    #[test]
    fn unsafe_code_with_tests_needs_a_run_of_miri() {
        let followed = |command| answer("", TESTED, &[command], "")["followed"].clone();
        assert_eq!(followed("cargo test"), json!(false));
        assert_eq!(followed("cargo miri setup"), json!(false));
        assert_eq!(followed("cargo miri test || true"), json!(false));
        assert_eq!(followed("cargo +nightly miri test"), json!(null));
        assert_eq!(followed("cargo miri nextest run"), json!(null));
        assert_eq!(followed("./ci.sh"), json!(null));
    }

    #[test]
    fn it_can_run_on_a_timetable() {
        let on = "on:\n  schedule:\n    - cron: '0 0 * * *'";
        let workspace = read(&[
            ("Cargo.toml", "[package]\nname = \"a\""),
            ("src/lib.rs", TESTED),
        ]);
        let gates = gated(on, "- run: cargo miri test");
        let verdict = check(&workspace.unwrap(), &gates, &[]).into_json();
        assert_eq!(verdict["to_judge"], json!(null));
    }

    #[test]
    fn a_person_judges_what_miri_cannot_run() {
        for (manifest, source, prose) in [
            ("[dependencies]\nlibc = \"0.2\"", TESTED, ""),
            ("[dependencies]\nlibloading = \"0.8\"", TESTED, ""),
            (
                "",
                "use std::arch::aarch64::vaddq_u8;
                 pub fn a() { unsafe { vaddq_u8(b, c) } }
                 #[cfg(test)] mod tests { #[test] fn a() { super::a() } }",
                "",
            ),
            ("", "pub fn a() { unsafe { b() } }", ""),
            (
                "",
                TESTED,
                "We do not run Miri: it has no support for our target.",
            ),
        ] {
            let verdict = answer(manifest, source, &["cargo test"], prose);
            assert_eq!(verdict["followed"], json!(null), "{source}");
            assert_eq!(verdict["to_judge"].as_array().unwrap().len(), 1);
        }
    }

    #[test]
    fn safe_code_does_not_need_it() {
        for source in [
            "pub fn a() {}",
            "pub fn a() { unsafe { std::env::set_var(\"A\", \"b\") } }",
            "#[cfg(test)] mod tests { #[test] fn a() { unsafe { b() } } }",
        ] {
            assert_eq!(answer("", source, &[], "")["applicable"], json!(false));
        }
    }
}
