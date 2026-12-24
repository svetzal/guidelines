//! Does async code wait in a way that holds up the thread it runs on?

use serde_json::json;

use super::answer::Answer;
use super::low_level::shown;
use crate::facts::Call;
use crate::imports::{full_path, without_generics};
use crate::libraries::libraries;
use crate::module::Module;
use crate::verdict::{Place, Verdict};
use crate::workspace::Workspace;

/// Calls that wait for a clock, a disk, a network or another task. A look at a folder or at
/// the size of a file is too short to count.
const BLOCKING: [&str; 13] = [
    "futures::executor::block_on",
    "std::fs::copy",
    "std::fs::read",
    "std::fs::read_to_string",
    "std::fs::remove_dir_all",
    "std::fs::write",
    "std::net::TcpStream::connect",
    "std::net::TcpStream::connect_timeout",
    "std::thread::park",
    "std::thread::sleep",
    "ureq::delete",
    "ureq::get",
    "ureq::post",
];

/// Packages for a server or a window, which has many tasks at a time.
const SERVERS: [&str; 10] = [
    "actix-web",
    "axum",
    "hyper",
    "poem",
    "rocket",
    "salvo",
    "tauri",
    "tonic",
    "tower",
    "warp",
];

/// Functions and macros that start one task beside another.
const STARTS: [&str; 12] = [
    "JoinSet::new",
    "FuturesUnordered::new",
    "spawn",
    "spawn_local",
    "join",
    "join_all",
    "join3",
    "try_join",
    "try_join_all",
    "select",
    "select_all",
    "select_biased",
];

/// Judge the project.
pub fn check(workspace: &Workspace) -> Verdict {
    let shipped = || workspace.production();
    let calls = || {
        shipped().flat_map(|module| {
            let calls = module.facts.calls.iter().filter(|call| !call.in_test_scope);
            calls.map(move |call| (module, call))
        })
    };
    let is_async = calls().any(|(_, call)| call.in_async)
        || shipped().any(|module| module.source.contains("async fn "));
    let found: Vec<(&Module, &Call, String)> = calls()
        .filter(|(_, call)| call.in_async)
        .filter_map(|(module, call)| Some((module, call, blocking(module, call)?)))
        .collect();
    let tasks = has_many_tasks(workspace);
    let signals = json!({
        "has_many_tasks": tasks,
        "blocking_calls_in_async_code": found.iter().map(|(module, call, what)| json!({
            "where": module.at(call.line).label(),
            "call": what,
            "in": call.in_item,
        })).collect::<Vec<_>>(),
    });
    if !is_async {
        let reason = "no file here has async code";
        return Verdict::not_applicable(signals, reason, Vec::new());
    }
    let mut answer = Answer::default();
    // What `main` waits for before it starts anything holds nothing up. In a command that a
    // person runs, a file is most often read before there is a second task.
    let (sure, open): (Vec<_>, Vec<_>) = found.iter().partition(|(module, call, what)| {
        let is_a_file = what.starts_with("std::fs::");
        tasks && call.in_item != "main" && (!is_a_file || serves(workspace, &module.package))
    });
    let places = |found: &[&(&Module, &Call, String)]| -> Vec<Place> {
        found
            .iter()
            .map(|(module, call, _)| module.at(call.line))
            .collect()
    };
    let names = |found: &[&(&Module, &Call, String)]| {
        let mut names: Vec<&str> = found.iter().map(|(_, _, what)| what.as_str()).collect();
        names.sort_unstable();
        names.dedup();
        names.join(", ")
    };
    if !sure.is_empty() {
        let places = places(&sure);
        let text = format!(
            "async code calls {}, which holds up the thread that its tasks share: {}",
            names(&sure),
            shown(&places)
        );
        answer.fault(text, places);
    }
    if !open.is_empty() {
        let places = places(&open);
        let text = format!(
            "async code calls {}, in a program that may have no other task at that time: does anything else wait for that thread? ({})",
            names(&open),
            shown(&places)
        );
        answer.question(text, places);
    }
    if found.is_empty() {
        answer.found("no async function here is seen to make a blocking call by itself");
    }
    answer.into_verdict(
        signals,
        "A check sees only a call that the async code makes by itself, outside macros. It cannot \
         tell whether a function it calls blocks, or computes for a long time.",
    )
}

/// The full name of a call that blocks.
fn blocking(module: &Module, call: &Call) -> Option<String> {
    if call.is_method {
        // `Command::new("git").arg("status").output()`
        let start = call.full.split('(').next()?;
        let is_command = full_path(module, start)? == "std::process::Command::new";
        let waits = matches!(call.name.as_str(), "output" | "status");
        return (is_command && waits).then(|| format!("std::process::Command::{}", call.name));
    }
    let path = full_path(module, &without_generics(&call.full))?;
    let blocks = BLOCKING.contains(&path.as_str()) || path.starts_with("reqwest::blocking::");
    blocks.then_some(path)
}

/// Is it for many tasks at a time: a server, a window, or a library, whose caller decides?
fn serves(workspace: &Workspace, package: &str) -> bool {
    let mut needed = workspace.manifests.packages_needed_by(package);
    let libraries = libraries(workspace);
    let mut alone = libraries.iter().filter(|it| !it.is_beside_a_program);
    needed.any(|name| SERVERS.contains(&name)) || alone.any(|it| it.package == package)
}

/// Can more than one task be there at a time?
fn has_many_tasks(workspace: &Workspace) -> bool {
    let starts = |module: &Module| {
        let mut calls = module.facts.calls.iter().filter(|call| !call.in_test_scope);
        let mut macros = module.facts.macros.iter().filter(|it| !it.in_test_scope);
        let is_start = |path: &str| {
            let ends = |name: &str| {
                let rest = path.strip_suffix(name);
                rest.is_some_and(|rest| rest.is_empty() || rest.ends_with("::"))
            };
            !path.contains("thread::") && STARTS.iter().any(|name| ends(name))
        };
        calls.any(|call| !call.is_method && is_start(&without_generics(&call.full)))
            || macros.any(|it| is_start(it.name.as_str()))
    };
    let mut packages = workspace.packages();
    packages.any(|package| serves(workspace, package)) || workspace.production().any(starts)
}

#[cfg(test)]
mod tests {
    use serde_json::json;

    use super::check;
    use crate::testing::{krate, read};

    fn library(source: &str) -> serde_json::Value {
        check(&krate(&[("src/lib.rs", source)])).into_json()
    }

    #[test]
    fn async_code_does_not_block() {
        for source in [
            "async fn a() { std::thread::sleep(b); }",
            "use std::{fs, thread}; async fn a() { fs::read_to_string(b)?; }",
            "use std::fs::write; fn a() { c(async move { write(b, c) }) }",
            "use std::process::Command; async fn a() { Command::new(\"b\").arg(c).output() }",
            "async fn a() { reqwest::blocking::get(b) }",
        ] {
            assert_eq!(library(source)["followed"], json!(false), "{source}");
        }
        for source in [
            "async fn a() { tokio::time::sleep(b).await }",
            "use tokio::fs; async fn a() { fs::read(b).await }",
            "async fn a() { tokio::task::spawn_blocking(move || std::fs::read(b)).await }",
            "use tokio::process::Command; async fn a() { Command::new(\"b\").output().await }",
            "async fn a() { fn c() { std::thread::sleep(b) } }",
            "async fn a() { std::fs::metadata(b) }",
            "async fn a() {} #[cfg(test)] mod t { async fn b() { std::thread::sleep(c) } }",
            "use std::fs; async fn a() { use tokio::fs; fs::read(b).await }",
        ] {
            assert_eq!(library(source)["followed"], json!(null), "{source}");
            assert_eq!(library(source)["to_judge"], json!(null), "{source}");
        }
    }

    #[test]
    fn a_program_with_one_task_holds_up_nobody() {
        let of = |source: &str| check(&krate(&[("src/main.rs", source)])).into_json();
        let load = "async fn a() { std::thread::sleep(b); }";
        let one = of(load);
        assert_eq!(one["followed"], json!(null));
        assert_eq!(one["to_judge"].as_array().unwrap().len(), 1);
        for start in [
            "tokio::spawn(a())",
            "tokio::select! { _ = a() => {} }",
            "tokio::join!(a(), b())",
        ] {
            let source = format!("{load} async fn main() {{ {start}; }}");
            assert_eq!(of(&source)["followed"], json!(false), "{start}");
        }
        let threads = format!("{load} fn main() {{ std::thread::spawn(b); }}");
        assert_eq!(of(&threads)["followed"], json!(null));
        for early in [
            "async fn main() { std::thread::sleep(b); tokio::spawn(a()); }",
            "async fn c() { std::fs::read(b); } async fn main() { c().await; tokio::spawn(a()); }",
        ] {
            assert_eq!(of(early)["followed"], json!(null), "{early}");
        }
    }

    #[test]
    fn a_server_reads_no_file_in_a_task() {
        let manifest = "[package]\nname = \"a\"\n[dependencies]\naxum = \"0.8\"";
        let source = "async fn a() { std::fs::read(b); }";
        let files = [("Cargo.toml", manifest), ("src/main.rs", source)];
        let verdict = check(&read(&files).unwrap()).into_json();
        assert_eq!(verdict["followed"], json!(false));
    }

    #[test]
    fn code_without_tasks_can_wait() {
        let verdict = library("fn a() { std::thread::sleep(b); }");
        assert_eq!(verdict["applicable"], json!(false));
    }
}
