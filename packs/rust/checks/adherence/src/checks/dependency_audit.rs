//! Do the gates run the whole of `cargo deny check`, with settings that find every
//! unmaintained or unsound crate and give a reason for each advisory that they ignore?

use std::collections::BTreeSet;

use serde_json::{Value, json};

use super::answer::{Answer, places};
use super::deny_settings::{Advisories, NAMES};
use crate::folder::{self, HERE};
use crate::gates::{Gates, Run, Search, is_dynamic};
use crate::refusal::Refusal;
use crate::repository::Repository;
use crate::verdict::{Place, Verdict};
use crate::workspace::Workspace;

/// The parts of `cargo deny check`.
const PARTS: [&str; 4] = ["advisories", "bans", "licenses", "sources"];

/// The options of `cargo deny` and of its `check` that take the next word.
const WITH_VALUE: [&str; 22] = [
    "-L",
    "--log-level",
    "-f",
    "--format",
    "-c",
    "--color",
    "--manifest-path",
    "--metadata-path",
    "--config",
    "--exclude",
    "-t",
    "--target",
    "--features",
    "-g",
    "--graph",
    "-W",
    "--warn",
    "-A",
    "--allow",
    "-D",
    "--deny",
    "--feature-depth",
];

/// What has to be in settings that are not there yet, and why.
const ADVICE: &str = "write one, and add unmaintained = \"all\" and unsound = \"all\" under \
                      [advisories], because without them cargo deny says nothing of such a crate \
                      when another crate brings it in";

/// Judge the project.
pub fn check(
    workspace: &Workspace,
    gates: &Gates,
    repository: &Repository<'_>,
) -> Result<Verdict, Refusal> {
    let manifests = &workspace.manifests;
    let depends = workspace
        .packages()
        .any(|package| manifests.of(package).has_external_dependencies(manifests));
    if !depends {
        let reason = "no package here has a dependency on a package from elsewhere";
        let signals = json!({"gates": gates.signals()});
        return Ok(Verdict::not_applicable(signals, reason, Vec::new()));
    }
    let mut answer = Answer::default();
    // New advisories come out on days without a change, so a timetable is as good here.
    let runs = gates.search(|run| checked(run).is_some()).on_any_day();
    if answer.look(gates, &runs, "cargo deny check") {
        look_for_parts(&mut answer, gates, &runs);
    }

    let mut signals = Vec::new();
    let advisories = gates.search(|run| checks_part(run, "advisories"));
    let advisories = most_certain(&advisories.on_any_day());
    // When something out of sight can check the advisories, it can have other settings.
    let is_sure = !advisories.is_empty() || gates.unseen().is_none();
    let users = if advisories.is_empty() {
        most_certain(&runs)
    } else {
        advisories
    };
    let mut seen = BTreeSet::new();
    for settings in settings_of(&users, repository)? {
        if seen.insert(settings.label()) {
            signals.extend(settings.judge(&mut answer, repository, is_sure));
        }
    }
    Ok(answer.into_verdict(
        json!({"gates": gates.signals(), "settings": signals}),
        "A check cannot tell whether cargo deny passes, whether its policy is the right one, or \
         whether the reason for an ignored advisory still holds.",
    ))
}

/// Say which parts no gate checks. Several commands can have them together.
fn look_for_parts(answer: &mut Answer, gates: &Gates, runs: &Search<'_>) {
    let mut missing = Vec::new();
    for part in PARTS {
        let search = gates.search(|run| checks_part(run, part)).on_any_day();
        if search.sure.is_empty() {
            missing.push((part, search));
        }
    }
    let open = runs.sure.iter().copied();
    let open: Vec<&Run> = open
        .filter(|run| checked(run).is_some_and(|checked| checked.is_open))
        .collect();
    if let (Some(run), false) = (open.first(), missing.is_empty()) {
        let text = format!(
            "a check cannot tell which parts `{}` has: are they {}?",
            run.text(),
            PARTS.join(", ")
        );
        answer.question(text, places(open));
        return;
    }
    for (part, search) in missing {
        let what = format!("the part of cargo deny check on {part}");
        answer.look(gates, &search, &what);
    }
}

/// The commands that count the most: those that surely run, or else those that may.
fn most_certain<'g>(search: &Search<'g>) -> Vec<&'g Run> {
    let runs = |found: &[(&'g Run, &str)]| found.iter().map(|(run, _)| *run).collect();
    if !search.sure.is_empty() {
        search.sure.clone()
    } else if !search.doubtful.is_empty() {
        runs(&search.doubtful)
    } else {
        runs(&search.passes)
    }
}

/// What a run of `cargo deny check` checks.
struct Checked<'r> {
    parts: Vec<&'r str>,
    /// Can it have more, that are worked out when it runs?
    is_open: bool,
}

/// What a run checks. `None` when it is no `cargo deny check`.
fn checked(run: &Run) -> Option<Checked<'_>> {
    let cargo = run.cargo.as_ref().filter(|cargo| cargo.is("deny"))?;
    let mut words = Vec::new();
    let mut arguments = cargo.arguments.iter().map(String::as_str);
    while let Some(word) = arguments.next() {
        if WITH_VALUE.contains(&word) {
            arguments.next();
        } else if !word.starts_with('-') {
            words.push(word);
        }
    }
    let Some(at) = words.iter().position(|word| *word == "check") else {
        // `cargo deny $WHAT` can be it, and `cargo deny list` is not.
        let is_open = words.first().is_some_and(|word| is_dynamic(word));
        return is_open.then_some(Checked {
            parts: Vec::new(),
            is_open,
        });
    };
    let named: Vec<&str> = words.drain(at + 1..).map(long_form).collect();
    let parts = if named.is_empty() || named.contains(&"all") {
        PARTS.to_vec()
    } else {
        PARTS
            .into_iter()
            .filter(|part| named.contains(part))
            .collect()
    };
    Some(Checked {
        parts,
        is_open: named.iter().any(|word| is_dynamic(word)),
    })
}

/// The name of a part. Older versions of `cargo deny` have a second one for some.
fn long_form(part: &str) -> &str {
    match part {
        "ban" => "bans",
        "license" => "licenses",
        other => other,
    }
}

fn checks_part(run: &Run, part: &str) -> bool {
    checked(run).is_some_and(|checked| checked.parts.contains(&part))
}

/// Where a run of `cargo deny` gets its settings.
enum Settings {
    /// From this file.
    File { path: String, text: String },
    /// From nowhere, so it has the default ones. The gate is at this place.
    Default(Place),
    /// A check cannot tell, for this reason. The gate is at this place.
    Unknown(String, Place),
}

/// The settings that these runs use. Without a run they are those that one in the folder of
/// the project would use, when there are any.
fn settings_of(users: &[&Run], repository: &Repository<'_>) -> Result<Vec<Settings>, Refusal> {
    if users.is_empty() {
        let found = repository.nearest_to(&repository.project, &NAMES)?;
        let file = found.map(|(path, text)| Settings::File { path, text });
        return Ok(file.into_iter().collect());
    }
    users
        .iter()
        .map(|run| settings_of_run(run, repository))
        .collect()
}

fn settings_of_run(run: &Run, repository: &Repository<'_>) -> Result<Settings, Refusal> {
    let place = run.at.place.clone();
    let named = run.cargo.as_ref().and_then(|cargo| cargo.value("--config"));
    if let Some(named) = named {
        let from = run.started_in.as_deref();
        let path = from
            .filter(|_| !is_dynamic(named))
            .and_then(|from| folder::resolve(from, named));
        let Some(path) = path else {
            let why = format!("a check cannot tell which file {named} is");
            return Ok(Settings::Unknown(why, place));
        };
        return Ok(match repository.text(&path)? {
            Some(text) => Settings::File { path, text },
            None => {
                let why = format!(
                    "{path} is not here, and cargo deny has its default settings when no step \
                     makes that file"
                );
                Settings::Unknown(why, place)
            }
        });
    }
    let Some(folder) = &run.folder else {
        let why = "a check cannot tell in which folder it runs".to_string();
        return Ok(Settings::Unknown(why, place));
    };
    Ok(match repository.nearest_to(folder, &NAMES)? {
        Some((path, text)) => Settings::File { path, text },
        None => Settings::Default(place),
    })
}

impl Settings {
    /// What tells one from another.
    fn label(&self) -> String {
        match self {
            Self::File { path, .. } => path.clone(),
            Self::Default(_) => HERE.to_string(),
            Self::Unknown(why, _) => why.clone(),
        }
    }

    /// Say what is wrong with them, and give what was read for the signals. When it is not
    /// sure that a gate uses them, nothing is a fault.
    fn judge(
        self,
        answer: &mut Answer,
        repository: &Repository<'_>,
        is_sure: bool,
    ) -> Option<Value> {
        let mut say = |text: String, places: Vec<Place>| {
            if is_sure {
                answer.fault(text, places);
            } else {
                answer.question(format!("if a gate uses it: {text}"), places);
            }
        };
        let (path, text) = match self {
            Self::File { path, text } => (path, text),
            Self::Default(place) => {
                let text = format!("cargo deny finds no deny.toml: {ADVICE}");
                say(text, vec![place]);
                return None;
            }
            Self::Unknown(why, place) => {
                let text = format!(
                    "the settings of cargo deny are not seen: {why}. Do they have \
                     unmaintained = \"all\" and unsound = \"all\" under [advisories], and a \
                     reason for each entry of ignore?"
                );
                answer.question(text, vec![place]);
                return None;
            }
        };
        let advisories = match Advisories::read(&text) {
            Ok(advisories) => advisories,
            Err(fault) => {
                let text = format!("this check cannot read {path}: {fault}");
                answer.question(text, vec![repository.place(&path, 0)]);
                return None;
            }
        };
        for reach in &advisories.reaches {
            if reach.is_whole_graph() {
                continue;
            }
            let place = repository.place(&path, reach.line);
            let kind = reach.kind;
            let has = match &reach.value {
                Some(value) => format!("has {kind} = \"{value}\""),
                None => format!("does not set {kind}"),
            };
            let text = format!(
                "{} {has}: add {kind} = \"all\" under [advisories], because without it cargo deny \
                 says nothing of an {kind} crate that another crate brings in",
                place.label()
            );
            say(text, vec![place]);
        }
        for (name, line) in &advisories.without_a_reason {
            let place = repository.place(&path, *line);
            let text = format!(
                "{} ignores {name} without a reason: add reason = \"..\" to its table, or a \
                 comment beside it or on the line above",
                place.label()
            );
            say(text, vec![place]);
        }
        if advisories.look_at_the_whole_graph() && advisories.without_a_reason.is_empty() {
            answer.found(format!(
                "{path} has unmaintained = \"all\" and unsound = \"all\", and a reason for each \
                 entry of ignore"
            ));
        }
        let ignored = advisories.without_a_reason.iter();
        let [unmaintained, unsound] = &advisories.reaches;
        Some(json!({
            "file": path,
            "unmaintained": unmaintained.value,
            "unsound": unsound.value,
            "ignored_without_a_reason": ignored.map(|(name, _)| name).collect::<Vec<_>>(),
        }))
    }
}

#[cfg(test)]
mod tests {
    use std::path::Path;

    use serde_json::{Value, json};

    use crate::checks::judge;
    use crate::config::Config;
    use crate::testing::{ROOT, Written, workflow};

    const NEEDS: (&str, &str) = (
        "Cargo.toml",
        "[package]\nname = \"a\"\n[dependencies]\nserde = \"1\"",
    );
    const GIT: (&str, &str) = (".git/HEAD", "");
    const CI: &str = ".github/workflows/ci.yml";
    const GOOD: &str = "[advisories]\nunmaintained = \"all\"\nunsound = \"all\"";

    /// The verdict on a crate with dependencies and these files.
    fn judged(files: &[(&str, &str)]) -> Value {
        let tree = Written::new(&[&[NEEDS, GIT], files].concat());
        let intent = "craftsperson/rust/audit-dependencies-and-policy";
        let verdict = judge(intent, &tree, Path::new(ROOT), &Config::default());
        verdict.unwrap().into_json()
    }

    /// The verdict when these steps run for a change.
    fn gated(steps: &str, files: &[(&str, &str)]) -> Value {
        let ci = workflow("on: push", steps);
        judged(&[&[(CI, ci.as_str())], files].concat())
    }

    /// `followed`, with good settings.
    fn followed(steps: &str) -> Value {
        gated(steps, &[("deny.toml", GOOD)])["followed"].clone()
    }

    /// Nothing is wrong, and a person has something to look at.
    fn is_open(verdict: &Value) -> bool {
        verdict["followed"].is_null() && verdict["to_judge"].is_array()
    }

    #[test]
    fn a_gate_checks_all_four_parts() {
        for (steps, expected) in [
            ("- run: cargo deny check", json!(null)),
            ("- run: cargo deny check all", json!(null)),
            (
                "- run: cargo deny --all-features check -A duplicate",
                json!(null),
            ),
            (
                "- run: cargo deny check advisories bans\n- run: cargo deny check licenses sources",
                json!(null),
            ),
            (
                "- run: cargo deny check bans licenses sources",
                json!(false),
            ),
            (
                "- run: cargo deny check --allow duplicate advisories ban license sources",
                json!(null),
            ),
            ("- run: cargo deny check advisories", json!(false)),
            ("- run: cargo deny list", json!(false)),
            ("- run: cargo deny check || true", json!(false)),
            ("- run: echo cargo deny check", json!(false)),
        ] {
            assert_eq!(followed(steps), expected, "{steps}");
        }
    }

    #[test]
    fn cargo_audit_changes_nothing() {
        for action in ["- run: cargo audit", "- uses: rustsec/audit-check@v2"] {
            let deny = "- run: cargo deny check bans licenses sources";
            assert_eq!(followed(action), json!(false));
            assert_eq!(followed(&format!("{action}\n{deny}")), json!(false));
            let whole = format!("{action}\n- run: cargo deny check");
            assert_eq!(followed(&whole), json!(null));
        }
    }

    #[test]
    fn it_can_run_on_a_timetable_and_not_only_for_a_release() {
        let on = |on: &str| {
            let ci = workflow(on, "- run: cargo deny check");
            judged(&[(CI, &ci), ("deny.toml", GOOD)])
        };
        let timed = on("on:\n  schedule:\n    - cron: '0 0 * * *'");
        assert_eq!(timed["followed"], json!(null));
        assert!(!is_open(&timed));
        assert!(is_open(&on("on:\n  push:\n    tags: ['v*']")));
    }

    const RUN: &str = "- run: cargo deny check";

    #[test]
    fn the_settings_have_to_find_every_unmaintained_or_unsound_crate() {
        for (settings, kind, line) in [
            ("[advisories]\nunsound = \"all\"", "unmaintained", 1),
            (
                "[advisories]\nunsound = \"all\"\nunmaintained = \"workspace\"",
                "unmaintained",
                3,
            ),
            ("[advisories]\nunmaintained = \"all\"", "unsound", 1),
            (
                "[advisories]\nunmaintained = \"all\"\nunsound = \"workspace\"",
                "unsound",
                3,
            ),
        ] {
            let verdict = gated(RUN, &[("deny.toml", settings)]);
            assert_eq!(verdict["followed"], json!(false), "{settings}");
            let place = json!([{"path": "deny.toml", "line": line}]);
            assert_eq!(verdict["locations"], place, "{settings}");
            let text = verdict["evidence"][0].as_str().unwrap();
            let advice = format!("add {kind} = \"all\" under [advisories]");
            assert!(text.contains(&advice), "{text}");
        }
        // With neither setting there are two faults, and no line without `[advisories]`.
        let verdict = gated(RUN, &[("deny.toml", "")]);
        assert_eq!(verdict["followed"], json!(false));
        assert_eq!(verdict["locations"], json!([{"path": "deny.toml"}]));
        // Without a file, the gate is the only place to point at.
        let verdict = gated(RUN, &[]);
        assert_eq!(verdict["locations"], json!([{"path": CI, "line": 6}]));
    }

    #[test]
    fn every_fault_is_reported() {
        let settings = "[advisories]\nignore = [\n  \"R-1\", # why\n  \"R-2\",\n  \"R-3\",\n]";
        let steps = "- run: cargo deny check licenses sources";
        let verdict = gated(steps, &[("deny.toml", settings)]);
        let found: Vec<&str> = verdict["evidence"]
            .as_array()
            .unwrap()
            .iter()
            .map(|text| text.as_str().unwrap())
            .collect();
        for (text, part) in found.iter().zip([
            "check on advisories",
            "check on bans",
            "deny.toml:1 does not set unmaintained",
            "deny.toml:1 does not set unsound",
            "deny.toml:4 ignores R-2 without a reason",
            "deny.toml:5 ignores R-3 without a reason",
        ]) {
            assert!(text.contains(part), "{text}");
        }
        assert_eq!(found.len(), 6);
        assert_eq!(verdict["locations"].as_array().unwrap().len(), 4);
    }

    #[test]
    fn a_project_without_a_gate_hears_about_its_settings_too() {
        let verdict = gated("- run: cargo test", &[("deny.toml", "[bans]")]);
        assert_eq!(
            verdict["locations"],
            json!([{"path": CI}, {"path": "deny.toml"}])
        );
    }

    #[test]
    fn the_settings_are_those_that_the_command_finds() {
        let bad = "[bans]";
        let inner = ("b/Cargo.toml", "[package]\nname = \"b\"");
        let at = "--manifest-path b/Cargo.toml";
        for (steps, files) in [
            ("cargo deny check", &[(".deny.toml", GOOD)][..]),
            (
                "cargo deny check",
                &[(".cargo/deny.toml", GOOD), (".config/deny.toml", bad)],
            ),
            (
                "cargo deny check",
                &[("deny.toml", GOOD), (".cargo/deny.toml", bad)],
            ),
            (
                "cargo deny --config ci/deny.toml check",
                &[("ci/deny.toml", GOOD), ("deny.toml", bad)],
            ),
            (
                "cd b && cargo deny check",
                &[("b/deny.toml", GOOD), ("deny.toml", bad)],
            ),
            ("cd b && cargo deny check", &[("deny.toml", GOOD)]),
            (
                "cd b && cargo deny --config=../x.toml check",
                &[("x.toml", GOOD), ("b/deny.toml", bad)],
            ),
            (
                &format!("cargo deny {at} check"),
                &[("b/.config/deny.toml", GOOD), ("deny.toml", bad)],
            ),
            // The file is looked for from where the command runs, and not from the manifest.
            (
                &format!("cargo deny {at} --config x.toml check"),
                &[("x.toml", GOOD), ("b/x.toml", bad)],
            ),
        ] {
            let steps = format!("- run: {steps}");
            let verdict = gated(&steps, &[&[inner], files].concat());
            assert_eq!(verdict["followed"], json!(null), "{steps}: {verdict}");
            assert!(!is_open(&verdict), "{steps}: {verdict}");
        }
    }

    #[test]
    fn the_action_has_the_same_settings_as_the_command() {
        let action = |with: &str| format!("- uses: EmbarkStudios/cargo-deny-action@v2{with}");
        let files = [("b/deny.toml", GOOD), ("b/Cargo.toml", "[package]")];
        for (with, expected) in [
            ("", json!(false)),
            ("\n  with:\n    manifest-path: b/Cargo.toml", json!(null)),
            (
                "\n  with:\n    arguments: --all-features --config b/deny.toml",
                json!(null),
            ),
            (
                "\n  with:\n    arguments: --config b/deny.toml\n    command: check bans",
                json!(false),
            ),
            (
                "\n  with:\n    arguments: --config b/deny.toml\n    command-arguments: bans",
                json!(false),
            ),
        ] {
            let verdict = gated(&action(with), &files);
            assert_eq!(verdict["followed"], expected, "{with}: {verdict}");
        }
    }

    #[test]
    fn what_cannot_be_followed_is_no_fault() {
        let lacking = [("deny.toml", "[advisories]\nignore = [\"R-1\"]")];
        let elsewhere = "on: push\njobs:\n  a:\n    uses: some/where/.github/workflows/a.yml@v1";
        for verdict in [
            gated("- run: ./ci.sh", &lacking),
            judged(&[(CI, elsewhere), lacking[0]]),
            gated("- run: cargo deny --config $FILE check", &lacking),
            gated("- run: cargo deny --config made.toml check", &lacking),
            gated("- run: cd $APP && cargo deny check", &lacking),
            gated("- run: cargo deny check $PARTS", &[("deny.toml", GOOD)]),
            gated("- run: cargo deny $WHAT", &[("deny.toml", GOOD)]),
            gated(RUN, &[("deny.toml", "[advisories")]),
        ] {
            assert!(is_open(&verdict), "{verdict}");
        }
    }

    #[test]
    fn a_crate_without_dependencies_has_nothing_to_audit() {
        let verdict = judged(&[("Cargo.toml", "[package]\nname = \"a\"")]);
        assert_eq!(verdict["applicable"], json!(false));
    }
}
