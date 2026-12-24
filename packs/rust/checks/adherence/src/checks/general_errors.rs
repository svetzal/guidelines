//! Does a library give its callers an error of one general type?

use std::sync::LazyLock;

use regex::Regex;
use serde_json::json;

use super::answer::Answer;
use super::low_level::shown;
use crate::facts::{Item, Kind};
use crate::imports::full_path;
use crate::libraries::libraries;
use crate::module::Module;
use crate::public_api::public_functions;
use crate::verdict::{Place, Verdict};
use crate::words::fixed;
use crate::workspace::Workspace;

/// Packages with a type that holds any error.
const PACKAGES: [&str; 5] = ["anyhow", "color-eyre", "eyre", "simple-eyre", "stable-eyre"];

static PATH: LazyLock<Regex> = LazyLock::new(|| fixed(r"(?:::)?\b[A-Za-z_]\w*(?:::[A-Za-z_]\w*)*"));
static ANY_ERROR: LazyLock<Regex> =
    LazyLock::new(|| fixed(r"\bBox\s*<\s*dyn\s+(?:(?:::)?\s*\w+\s*::\s*)*Error\b"));

/// Judge the project.
pub fn check(workspace: &Workspace) -> Verdict {
    let mut general: Vec<Place> = Vec::new();
    let mut to_ask: Vec<Place> = Vec::new();
    let mut offered = 0;
    for library in libraries(workspace) {
        for function in public_functions(&workspace.modules, library.root) {
            offered += 1;
            let Some(returns) = returned(function.item) else {
                continue;
            };
            let place = function.module.at(function.item.line);
            // What a program starts, and what it does until it stops.
            let is_start = matches!(function.item.name.as_str(), "main" | "run" | "serve");
            if names_general_error(function.module, returns) {
                if library.is_beside_a_program || is_start {
                    to_ask.push(place);
                } else {
                    general.push(place);
                }
            } else if ANY_ERROR.is_match(returns) {
                to_ask.push(place);
            }
        }
    }
    let users: Vec<&str> = workspace
        .packages()
        .filter(|package| {
            let mut needed = workspace.manifests.of(package).every_dependency();
            needed.any(|(table, alias, detail)| {
                let name = workspace.manifests.dependency_name(package, alias, detail);
                table != "dev-dependencies" && PACKAGES.contains(&name)
            })
        })
        .collect();
    let labels = |places: &[Place]| places.iter().map(Place::label).collect::<Vec<_>>();
    let signals = json!({
        "packages_with_a_general_error": users,
        "public_functions_of_libraries": offered,
        "public_functions_with_a_general_error": labels(&general),
        "public_functions_to_ask_about": labels(&to_ask),
    });
    if users.is_empty() && general.is_empty() && to_ask.is_empty() {
        let reason = "nothing here turns its errors into one general type";
        return Verdict::not_applicable(signals, reason, Vec::new());
    }
    let mut answer = Answer::default();
    if !general.is_empty() {
        let text = format!(
            "{} public function(s) of a library return an error that holds anything, so a caller \
             cannot tell one failure from another: {}",
            general.len(),
            shown(&general)
        );
        answer.fault(text, general);
    }
    if !to_ask.is_empty() {
        let text = format!(
            "{} public function(s) give an error of a general type, in a library beside a \
             program, where a program starts, or as a Box<dyn Error>: is that the edge of the \
             application? ({})",
            to_ask.len(),
            shown(&to_ask)
        );
        answer.question(text, to_ask);
    }
    answer.into_verdict(
        signals,
        "A check cannot tell whether the layers inside a program keep the cause of a failure, or \
         whether each error has its source.",
    )
}

fn returned(item: &Item) -> Option<&str> {
    match &item.kind {
        Kind::Function { returns, .. } => returns.as_deref(),
        _ => None,
    }
}

/// `anyhow::Result<T>` and `Result<T, eyre::Report>`, and not `anyhow::Result<T, Missing>`.
fn names_general_error(module: &Module, returns: &str) -> bool {
    let returns = returns.replace(" ::", "::").replace(":: ", "::");
    PATH.find_iter(&returns).any(|found| {
        let Some(path) = full_path(module, found.as_str()) else {
            return false;
        };
        let mut segments = path.split("::");
        let package = segments.next().unwrap_or_default();
        let is_general = PACKAGES
            .iter()
            .any(|name| name.replace('-', "_") == package);
        match segments.last() {
            Some("Error" | "Report") => is_general,
            Some("Result") => is_general && !has_two_arguments(&returns[found.end()..]),
            _ => false,
        }
    })
}

/// Do the arguments that this text starts with have a comma of their own?
fn has_two_arguments(text: &str) -> bool {
    let mut depth = 0;
    let mut before = ' ';
    for letter in text.trim_start().chars() {
        match letter {
            '<' | '(' | '[' => depth += 1,
            // The one in `->` closes nothing.
            '>' if before == '-' => {}
            '>' | ')' | ']' => depth -= 1,
            ',' if depth == 1 => return true,
            _ => {}
        }
        if depth <= 0 {
            return false;
        }
        before = letter;
    }
    false
}

#[cfg(test)]
mod tests {
    use serde_json::json;

    use super::check;
    use crate::testing::read;

    fn answer(manifest: &str, source: &str) -> serde_json::Value {
        let manifest = format!("[package]\nname = \"a\"\n{manifest}");
        let files = [("Cargo.toml", manifest.as_str()), ("src/lib.rs", source)];
        check(&read(&files).unwrap()).into_json()
    }

    const ANYHOW: &str = "[dependencies]\nanyhow = \"1\"";

    #[test]
    fn a_library_names_its_failures() {
        let followed = |source| answer(ANYHOW, source)["followed"].clone();
        for source in [
            "pub fn a() -> anyhow::Result<()> { b() }",
            "use anyhow::Result; pub fn a() -> Result<Vec<u8>> { b() }",
            "use anyhow::Result as Any; pub fn a() -> Any<(u8, u8)> { b() }",
            "use anyhow::Error; pub fn a() -> Result<(), Error> { b() }",
            "pub struct A; impl A { pub fn a() -> ::anyhow::Result<()> { b() } }",
            "pub fn a() -> Option<eyre::Report> { b() }",
        ] {
            assert_eq!(followed(source), json!(false), "{source}");
        }
        for source in [
            "fn a() -> anyhow::Result<()> { b() }",
            "mod c { pub fn a() -> anyhow::Result<()> { b() } }",
            "pub struct Error; pub fn a() -> Result<(), Error> { b() }",
            "use anyhow::Result; pub fn a() -> Result<Vec<u8>, Missing> { b() }",
            "use anyhow::{Context, Result}; pub fn a() -> u8 { b() }",
            "use std::io::Result;
             mod c { use anyhow::Result; }
             pub fn a() -> Result<()> { b() }",
        ] {
            assert_eq!(followed(source), json!(null), "{source}");
        }
    }

    #[test]
    fn a_person_judges_where_the_application_ends() {
        let program = format!("[[bin]]\nname = \"b\"\n{ANYHOW}");
        for (manifest, source) in [
            (program.as_str(), "pub fn a() -> anyhow::Result<()> { b() }"),
            (ANYHOW, "pub fn run() -> anyhow::Result<()> { b() }"),
            (
                "",
                "pub fn a() -> Result<(), Box<dyn std::error::Error + Send>> { b() }",
            ),
        ] {
            let verdict = answer(manifest, source);
            assert_eq!(verdict["followed"], json!(null));
            assert_eq!(verdict["to_judge"].as_array().unwrap().len(), 1);
        }
    }

    #[test]
    fn without_a_general_error_nothing_is_lost() {
        let source = "pub fn a() -> Result<(), Missing> { b() }";
        assert_eq!(answer("", source)["applicable"], json!(false));
    }
}
