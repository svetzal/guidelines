//! The tests in `tests/` that `cargo test` runs by default, and which of them reach
//! outside the process.

use std::collections::{HashMap, HashSet, VecDeque};

use crate::facts::Call;
use crate::folder;
use crate::functions::{Function, test_functions};
use crate::helpers::Helpers;
use crate::imports::Imports;
use crate::module::Module;
use crate::reach::Reach;
use crate::verdict::Place;
use crate::workspace::Workspace;

/// Reading a command back, and starting it.
const COMMAND_READS: [&str; 4] = ["get_args", "get_current_dir", "get_envs", "get_program"];
const COMMAND_STARTS: [&str; 4] = ["exec", "output", "spawn", "status"];

/// The tests in `tests/` that no `#[ignore]` leaves out.
#[derive(Default)]
pub struct BuildSuite<'w> {
    /// How many there are.
    pub tests: usize,
    /// Those that reach outside the process.
    pub outside: Vec<OutsideTest<'w>>,
}

/// A test that reaches outside the process, itself or through its helpers.
pub struct OutsideTest<'w> {
    /// The file it is in.
    pub module: &'w Module,
    /// Its line.
    pub line: usize,
    /// Its name, after the names of the modules in the file that it is in.
    pub name: &'w str,
    /// The nearest call for each thing that it reaches.
    pub reaches: Vec<Reached<'w>>,
}

/// A call that reaches outside the process.
pub struct Reached<'w> {
    /// What it reaches.
    pub reach: Reach,
    /// The call.
    pub call: &'w str,
    /// Where the call is.
    pub place: Place,
    /// The helpers between the test and the call, with the one that the test calls first.
    pub through: Vec<String>,
}

impl<'w> BuildSuite<'w> {
    /// Find them.
    pub fn of(workspace: &'w Workspace) -> Self {
        let modules = &workspace.modules;
        let imports = Imports::of(modules);
        let functions = test_functions(modules);
        let mut suite = Self::default();
        // More than one target can load a file.
        let mut seen = HashSet::new();
        for root in modules
            .iter()
            .filter(|module| is_a_target(workspace, module))
        {
            let helpers = Helpers::of(modules, root, &functions);
            for (place, test) in helpers.functions.iter().enumerate() {
                let module = test.module;
                let is_in_the_suite = module.path_in_package.starts_with("tests/")
                    && test.is_test()
                    && !test.is_ignored();
                if !is_in_the_suite || !seen.insert((module.path.as_str(), test.item.line)) {
                    continue;
                }
                suite.tests += 1;
                let reaches = reaches(&imports, &helpers, place);
                if !reaches.is_empty() {
                    suite.outside.push(OutsideTest {
                        module,
                        line: test.item.line,
                        name: &test.item.path,
                        reaches,
                    });
                }
            }
        }
        suite
    }
}

fn is_a_target(workspace: &Workspace, module: &Module) -> bool {
    module.starts_a_test_target()
        || workspace
            .manifests
            .of(&module.package)
            .test_paths()
            .any(|path| folder::plain(path) == module.path_in_package)
}

/// What a test reaches. The helpers are followed level by level, so the first call that
/// reaches a thing is the nearest one.
fn reaches<'w>(imports: &Imports<'w>, helpers: &Helpers<'w, '_>, test: usize) -> Vec<Reached<'w>> {
    let mut caller_of: HashMap<usize, Option<usize>> = HashMap::from([(test, None)]);
    let mut waiting = VecDeque::from([test]);
    let mut calls: Vec<&Call> = Vec::new();
    let mut found: Vec<Reached<'w>> = Vec::new();
    while let Some(place) = waiting.pop_front() {
        let function = helpers.functions[place];
        let names = imports.names(function.module);
        for call in &function.calls {
            calls.push(call);
            let called = helpers.called(place, call);
            if called.is_empty() {
                if let Some(reach) = names.reached(call) {
                    if found.iter().all(|known| known.reach != reach) {
                        found.push(Reached {
                            reach,
                            call: &call.full,
                            place: function.module.at(call.line),
                            through: through(helpers, &caller_of, place),
                        });
                    }
                }
            }
            for helper in called {
                caller_of.entry(helper).or_insert_with(|| {
                    waiting.push_back(helper);
                    Some(place)
                });
            }
        }
    }
    found.retain(|found| !is_harmless(found.reach, helpers.functions[test], &calls));
    found
}

/// The names of the functions from the one that the test calls to this one.
fn through(
    helpers: &Helpers<'_, '_>,
    caller_of: &HashMap<usize, Option<usize>>,
    last: usize,
) -> Vec<String> {
    let caller = |place: &usize| caller_of.get(place).copied().flatten();
    let mut names: Vec<String> = std::iter::successors(Some(last), caller)
        .filter(|place| caller(place).is_some())
        .map(|place| helpers.functions[place].name())
        .collect();
    names.reverse();
    names
}

/// Does what a test reaches cost a normal run nothing? The calls are those of the test,
/// and of its helpers where they were followed. A test marked `#[ignore]` is not part of a
/// normal run.
pub fn is_harmless(reach: Reach, test: &Function<'_>, calls: &[&Call]) -> bool {
    match reach {
        _ if test.is_ignored() => true,
        Reach::Clock | Reach::Sleep => test.has_paused_clock(),
        Reach::Processes => only_builds_commands(calls),
        _ => false,
    }
}

/// Do they look at a `Command` that they made, and never start one?
fn only_builds_commands(calls: &[&Call]) -> bool {
    let calls_one_of =
        |names: [&str; 4]| calls.iter().any(|call| names.contains(&call.name.as_str()));
    calls_one_of(COMMAND_READS) && !calls_one_of(COMMAND_STARTS)
}

#[cfg(test)]
mod tests {
    use super::BuildSuite;
    use crate::testing::{krate, read};

    /// How many tests there are, and each one that reaches outside, with what it reaches
    /// and the way there.
    fn suite(files: &[(&str, &str)]) -> (usize, Vec<String>) {
        shown(&BuildSuite::of(&krate(files)))
    }

    fn shown(suite: &BuildSuite<'_>) -> (usize, Vec<String>) {
        let outside = suite.outside.iter().flat_map(|test| {
            test.reaches.iter().map(|found| {
                let way = [&[test.name.to_string()], &found.through[..]].concat();
                let (way, call) = (way.join(" > "), found.call);
                format!("{way} > {call} at {}", found.place.label())
            })
        });
        (suite.tests, outside.collect())
    }

    #[test]
    fn a_test_reaches_outside_itself_or_through_helpers() {
        let common = (
            "tests/common/mod.rs",
            "use std::fs;\npub fn copy() { make(); }\nfn make() { fs::create_dir(a); }",
        );
        let tests = "mod common; #[test] fn a() { std::fs::read(b); }
                     mod inner { use super::*; #[test] fn b() { common::copy(); } }
                     #[test] fn c() { assert_eq!(1, 1); }";
        assert_eq!(
            suite(&[("tests/a.rs", tests), common]),
            (
                3,
                vec![
                    "a > std::fs::read at tests/a.rs:1".to_string(),
                    "inner::b > copy > make > fs::create_dir at tests/common/mod.rs:3".to_string(),
                ]
            )
        );
    }

    #[test]
    fn a_test_is_there_once_with_the_nearest_call_for_each_thing() {
        let source = "fn far() { std::fs::read(a); std::thread::sleep(b); }
                      #[test] fn t() { far(); std::fs::write(a, b); std::fs::read(a); }";
        assert_eq!(
            suite(&[("tests/a.rs", source)]),
            (
                1,
                vec![
                    "t > std::fs::write at tests/a.rs:2".to_string(),
                    "t > far > std::thread::sleep at tests/a.rs:1".to_string(),
                ]
            )
        );
    }

    #[test]
    fn helpers_that_call_each_other_come_to_an_end() {
        let source = "fn a() { b(); } fn b() { a(); std::env::var(c); } #[test] fn t() { a(); }";
        assert_eq!(
            suite(&[("tests/a.rs", source)]).1,
            ["t > a > b > std::env::var at tests/a.rs:1"]
        );
    }

    #[test]
    fn an_ignored_test_is_not_in_the_suite() {
        let source = "#[test] #[ignore = \"integration: git\"] fn t() { std::fs::read(a); }";
        assert_eq!(suite(&[("tests/a.rs", source)]), (0, vec![]));
    }

    #[test]
    fn some_reaches_cost_a_normal_run_nothing() {
        for source in [
            "async fn wait() { tokio::time::sleep(a).await; }
             #[tokio::test(start_paused = true)] async fn t() { wait().await; }",
            "fn made() -> Command { std::process::Command::new(a) }
             #[test] fn t() { made().get_args(); }",
            "#[test] fn t() { std::env::temp_dir(); }",
        ] {
            assert_eq!(suite(&[("tests/a.rs", source)]), (1, vec![]), "{source}");
        }
        let started = "fn made() -> Command { std::process::Command::new(a) }
                       #[test] fn t() { made().get_args(); made().output(); }";
        assert_eq!(suite(&[("tests/a.rs", started)]).1.len(), 1);
    }

    #[test]
    fn code_outside_the_tests_is_not_followed() {
        let files = [
            ("src/lib.rs", "pub fn load() { std::fs::read(a); }"),
            ("tests/a.rs", "#[test] fn t() { subject::load(); }"),
            ("benches/b.rs", "#[test] fn t() { std::fs::read(a); }"),
        ];
        assert_eq!(suite(&files), (1, vec![]));
    }

    #[test]
    fn only_what_a_test_target_loads_is_read_and_each_file_once() {
        let both = (
            "tests/common/mod.rs",
            "#[test] fn t() { std::fs::read(a); }",
        );
        let files = [
            ("tests/a.rs", "mod common;"),
            (
                "tests/b/main.rs",
                "#[path = \"../common/mod.rs\"] mod common;",
            ),
            (
                "tests/data/unused.rs",
                "#[test] fn u() { std::fs::read(a); }",
            ),
            both,
        ];
        assert_eq!(
            suite(&files),
            (
                1,
                vec!["t > std::fs::read at tests/common/mod.rs:1".to_string()]
            )
        );
    }

    #[test]
    fn a_manifest_can_name_a_test_target() {
        let manifest =
            "[package]\nname = \"a\"\n[[test]]\nname = \"b\"\npath = \"./tests/b/all.rs\"";
        let test = "#[test] fn t() { std::fs::read(a); }";
        let workspace = read(&[("Cargo.toml", manifest), ("tests/b/all.rs", test)]).unwrap();
        assert_eq!(shown(&BuildSuite::of(&workspace)).0, 1);
    }
}
