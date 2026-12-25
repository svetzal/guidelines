//! Does a gate run the tests of native code under a sanitizer?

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
            "builds_native_code": it.builds_native_code,
        })).collect::<Vec<_>>(),
    });
    if found.is_empty() {
        let reason = "there is no unsafe code here that touches memory";
        return Verdict::not_applicable(signals, reason, Vec::new());
    }
    let mut answer = Answer::default();
    let everywhere = sanitizes(&format!("{:?}", gates.cargo_config));
    let search = gates
        .search(|run| {
            let builds = run.cargo.as_ref().is_some_and(|cargo| cargo.compiles());
            // Without another choice, cargo fuzz switches on the address sanitizer.
            let fuzzes = run.is("fuzz") && run.words.iter().any(|word| word == "run");
            fuzzes || run.words.iter().any(|word| word.ends_with("valgrind")) || {
                builds && (everywhere || is_sanitized(run))
            }
        })
        .on_any_day();
    let places = |fits: &dyn Fn(&&LowLevel<'_>) -> bool| -> Vec<Place> {
        let found = found.iter().filter(|it| fits(it));
        found.flat_map(|it| it.places.clone()).collect()
    };
    let native = places(&|it| it.is_at_a_border && it.builds_native_code && it.has_tests);
    if !native.is_empty() || !search.is_empty() {
        let what = if native.is_empty() {
            "the tests with a sanitizer".to_string()
        } else {
            format!(
                "the tests with a sanitizer, though native code is built for {}",
                shown(&native)
            )
        };
        let words = ["sanitizer", "asan", "valgrind"];
        look_or_read(&mut answer, gates, &search, &what, reasons(prose, &words));
    } else {
        let places = places(&|_| true);
        let text = format!(
            "no gate runs the tests with a sanitizer: is there a risk of a memory fault or a race \
             at {} that Miri does not cover?",
            shown(&places)
        );
        answer.question(text, places);
    }
    answer.into_verdict(
        signals,
        "A check cannot tell whether it is the right sanitizer, or whether the tests pass with it.",
    )
}

fn is_sanitized(run: &Run) -> bool {
    run.env.values().any(|value| sanitizes(value)) || sanitizes(&run.text())
}

/// `-Zsanitizer=address`, which can have a space after the `Z`.
fn sanitizes(text: &str) -> bool {
    text.contains("sanitizer=")
}

#[cfg(test)]
mod tests {
    use serde_json::json;

    use super::check;
    use crate::testing::{gates, read, written_about};

    const NATIVE: &str = "extern \"C\" { fn b(); }
        pub fn a() { unsafe { b() } }
        #[cfg(test)] mod tests { #[test] fn a() { super::a(); assert!(true); } }";
    const BUILDS: &str = "[build-dependencies]\ncc = \"1\"";

    fn answer(manifest: &str, source: &str, command: &str, prose: &str) -> serde_json::Value {
        let manifest = format!("[package]\nname = \"a\"\n{manifest}");
        let files = [("Cargo.toml", manifest.as_str()), ("src/lib.rs", source)];
        let prose = written_about(prose);
        check(&read(&files).unwrap(), &gates(&[command]), &prose).into_json()
    }

    #[test]
    fn native_code_that_is_built_here_needs_a_sanitizer() {
        let followed = |command| answer(BUILDS, NATIVE, command, "")["followed"].clone();
        assert_eq!(followed("cargo test"), json!(false));
        assert_eq!(
            followed("RUSTFLAGS=-Zsanitizer=address cargo +nightly test"),
            json!(null)
        );
        assert_eq!(
            followed("RUSTFLAGS='-Z sanitizer=thread' cargo +nightly test"),
            json!(null)
        );
        assert_eq!(followed("cargo fuzz run all"), json!(null));
        assert_eq!(followed("cargo fuzz build"), json!(false));
        assert_eq!(followed("cargo valgrind test"), json!(null));
        assert_eq!(
            followed("RUSTFLAGS=-Zsanitizer=address cargo test || true"),
            json!(false)
        );
    }

    #[test]
    fn a_person_judges_other_unsafe_code() {
        for (manifest, prose) in [
            ("", ""),
            (BUILDS, "AddressSanitizer does not know our board."),
        ] {
            let verdict = answer(manifest, NATIVE, "cargo test", prose);
            assert_eq!(verdict["followed"], json!(null));
            assert_eq!(verdict["to_judge"].as_array().unwrap().len(), 1);
        }
    }

    #[test]
    fn safe_code_does_not_need_it() {
        let verdict = answer(BUILDS, "pub fn a() {}", "cargo test", "");
        assert_eq!(verdict["applicable"], json!(false));
    }
}
