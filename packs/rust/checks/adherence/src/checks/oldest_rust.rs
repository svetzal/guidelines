//! Do the gates build and test on the oldest Rust that the packages declare?

use std::collections::BTreeMap;

use serde_json::json;

use super::answer::Answer;
use crate::gates::{Gates, Run};
use crate::verdict::{Place, Verdict};
use crate::workspace::Workspace;

/// A Rust release without its patch number.
#[derive(Clone, Copy, Debug, PartialEq, Eq, PartialOrd, Ord)]
struct Release(u32, u32);

impl Release {
    fn read(text: &str) -> Option<Self> {
        let mut parts = text.split(['.', '-']).map(str::parse);
        let major = parts.next()?.ok()?;
        Some(Self(major, parts.next()?.ok()?))
    }
}

/// The toolchain that a command is run with.
enum Toolchain {
    Release(Release),
    /// A channel such as `stable`, or whatever is on the machine.
    Other,
    /// The workflow works it out when it runs.
    Unknown(String),
}

/// Judge the project. `pinned` is the channel in its `rust-toolchain.toml`.
pub fn check(workspace: &Workspace, gates: &Gates, pinned: Option<&str>) -> Verdict {
    let manifests = &workspace.manifests;
    let mut declared: BTreeMap<&str, Vec<&str>> = BTreeMap::new();
    let mut silent = Vec::new();
    for package in workspace.packages() {
        match manifests
            .package_key(package, "rust-version")
            .and_then(|value| value.as_str())
        {
            Some(version) => declared.entry(version).or_default().push(package),
            None => silent.push(package),
        }
    }
    let signals = json!({
        "gates": gates.signals(),
        "rust_versions": declared,
        "packages_without_a_rust_version": silent,
        "pinned_toolchain": pinned,
    });
    let mut answer = Answer::default();
    if !silent.is_empty() {
        let places = silent
            .iter()
            .map(|package| Place::manifest_of(package))
            .collect();
        answer.question(
            format!(
                "{} package(s) declare no rust-version: do they promise one?",
                silent.len()
            ),
            places,
        );
    }
    for version in declared.keys() {
        match Release::read(version) {
            Some(release) => judge(&mut answer, gates, pinned, version, release),
            None => answer.question(
                format!("the rust-version {version} is not one that this check can read"),
                vec![Place::file("Cargo.toml")],
            ),
        }
    }
    answer.into_verdict(
        signals,
        "A check cannot tell whether the build passes, or whether the declared rust-version is \
         the current stable Rust or an older one that a library promises its users.",
    )
}

fn judge(
    answer: &mut Answer,
    gates: &Gates,
    pinned: Option<&str>,
    version: &str,
    release: Release,
) {
    let on_it = |run: &Run| {
        verifies(run)
            || matches!(toolchain(run, pinned), Toolchain::Release(found) if found == release)
    };
    let compiles = |run: &Run| run.cargo.as_ref().is_some_and(|cargo| cargo.compiles());
    let tests = |run: &Run| run.cargo.as_ref().is_some_and(|cargo| cargo.tests());

    let tested = gates.search(|run| tests(run) && on_it(run));
    let what = format!("the tests on Rust {version}, the declared rust-version");
    if !tested.sure.is_empty() || !tested.doubtful.is_empty() {
        answer.look(gates, &tested, &what);
        return;
    }
    let built = gates.search(|run| (compiles(run) || verifies(run)) && on_it(run));
    if let Some(run) = built.sure.first() {
        let place = run.at.place.clone();
        let text = format!(
            "{} builds with Rust {version}, and no gate is seen to run the tests with it",
            place.label()
        );
        answer.question(text, vec![place]);
        return;
    }
    let unknown = gates
        .search(|run| compiles(run) && matches!(toolchain(run, pinned), Toolchain::Unknown(_)));
    if let Some(run) = unknown
        .sure
        .first()
        .or(unknown.doubtful.first().map(|(run, _)| run))
    {
        let Toolchain::Unknown(name) = toolchain(run, pinned) else {
            return;
        };
        let place = run.at.place.clone();
        let text = format!(
            "{} runs `{}` with the toolchain {name}: is that Rust {version}?",
            place.label(),
            run.text()
        );
        answer.question(text, vec![place]);
        return;
    }
    // A job can install the right toolchain and still not use it.
    let hidden = gates.search(|run| {
        let installed = run.default_toolchain.as_deref().and_then(Release::read);
        compiles(run) && run.named_toolchain.is_none() && installed == Some(release)
    });
    if let (Some(run), Some(pinned)) = (hidden.sure.first(), pinned) {
        let place = run.at.place.clone();
        let text = format!(
            "{} runs in a job that installs Rust {version}, and rust-toolchain.toml makes it use \
             {pinned}",
            place.label()
        );
        answer.fault(text, vec![place]);
        return;
    }
    answer.look(
        gates,
        &built,
        &format!("a build with Rust {version}, the declared rust-version"),
    );
}

/// Commands that find the declared version by themselves.
fn verifies(run: &Run) -> bool {
    run.cargo.as_ref().is_some_and(|cargo| {
        cargo.has(&["--rust-version"])
            || (cargo.is("msrv") && cargo.arguments.iter().any(|word| word == "verify"))
    })
}

/// A `rust-toolchain.toml` goes over what a job installs, and not over what a command
/// names.
fn toolchain(run: &Run, pinned: Option<&str>) -> Toolchain {
    let name = run
        .named_toolchain
        .as_deref()
        .or(pinned)
        .or(run.default_toolchain.as_deref());
    match name {
        None => Toolchain::Other,
        Some(name) if name.contains(['$', '{']) => Toolchain::Unknown(name.to_string()),
        Some(name) => Release::read(name).map_or(Toolchain::Other, Toolchain::Release),
    }
}

/// The channel in a `rust-toolchain.toml`, or in a `rust-toolchain` in the old form.
pub fn channel(text: &str) -> Option<String> {
    match text.parse::<toml::Table>() {
        Ok(table) => Some(
            table
                .get("toolchain")?
                .get("channel")?
                .as_str()?
                .to_string(),
        ),
        Err(_) => text.split_whitespace().next().map(str::to_string),
    }
}

#[cfg(test)]
mod tests {
    use serde_json::json;

    use super::{channel, check};
    use crate::testing::{gated, gates, workspace_of};

    const OLD: &str = "[package]\nname = \"a\"\nrust-version = \"1.85\"";

    fn judged(steps: &str, pinned: Option<&str>) -> serde_json::Value {
        check(&workspace_of(OLD), &gated("on: push", steps), pinned).into_json()
    }

    #[test]
    fn a_job_on_the_oldest_rust_holds_the_promise() {
        for steps in [
            "- uses: dtolnay/rust-toolchain@1.85.0\n- run: cargo test",
            "- run: cargo +1.85 test",
            "- run: cargo hack test --rust-version",
        ] {
            let verdict = judged(steps, None);
            assert_eq!(verdict["followed"], json!(null), "{steps}");
            assert_eq!(verdict.get("to_judge"), None, "{steps}");
        }
        for steps in [
            "- uses: dtolnay/rust-toolchain@stable\n- run: cargo test",
            "- run: cargo +1.80 test",
            "- uses: dtolnay/rust-toolchain@1.85\n- run: cargo fmt --check",
        ] {
            assert_eq!(judged(steps, None)["followed"], json!(false), "{steps}");
        }
    }

    #[test]
    fn the_file_with_the_toolchain_goes_over_what_a_job_installs() {
        let installs = "- uses: dtolnay/rust-toolchain@1.85\n- run: cargo test";
        assert_eq!(judged(installs, Some("1.90"))["followed"], json!(false));
        assert_eq!(judged(installs, Some("1.85.1"))["followed"], json!(null));
        assert_eq!(
            judged("- run: cargo +1.85 test", Some("1.90"))["followed"],
            json!(null)
        );
    }

    #[test]
    fn a_build_without_tests_or_a_version_worked_out_later_is_for_a_person() {
        for steps in [
            "- run: cargo +1.85 check",
            "- run: cargo msrv verify",
            "- uses: dtolnay/rust-toolchain@master\n  with:\n    toolchain: ${{ steps.a.outputs.b }}\n\
             - run: cargo test",
        ] {
            let verdict = judged(steps, None);
            assert_eq!(verdict["followed"], json!(null), "{steps}");
            assert_eq!(
                verdict["to_judge"].as_array().map(Vec::len),
                Some(1),
                "{steps}"
            );
        }
    }

    #[test]
    fn a_package_that_promises_nothing_is_a_question() {
        let workspace = workspace_of("[package]\nname = \"a\"");
        let verdict = check(&workspace, &gates(&["cargo test"]), None).into_json();
        assert_eq!(verdict["followed"], json!(null));
        assert_eq!(
            verdict["to_judge"][0]["locations"],
            json!([{"path": "Cargo.toml"}])
        );
    }

    #[test]
    fn both_forms_of_the_toolchain_file_are_read() {
        let new = "[toolchain]\nchannel = \"1.90\"";
        assert_eq!(channel(new).as_deref(), Some("1.90"));
        assert_eq!(channel("1.90\n").as_deref(), Some("1.90"));
        assert_eq!(channel("[toolchain]\npath = \"x\""), None);
    }
}
