//! Finds the gates of a project, and follows what they start.

use std::collections::{BTreeMap, BTreeSet};
use std::path::Path;
use std::sync::LazyLock;

use regex::Regex;
use toml::Table;

use super::shell::{commands, Force, Shell};
use super::tasks::Tasks;
use super::workflow::{combinations, env, fill, force, when, Names};
use super::yaml::{self, Node};
use super::{Action, Cargo, Gates, Job, Run, Setting, When};
use crate::crates::own_files;
use crate::folder::HERE;
use crate::refusal::Refusal;
use crate::tree::SourceTree;
use crate::verdict::Place;
use crate::words::fixed;
use crate::workspace::Workspace;

const WORKFLOWS: &str = ".github/workflows";
const GATE_LIST: &str = ".hone-gates.json";

/// Where other systems keep what they run.
const ELSEWHERE: [&str; 14] = [
    ".gitlab-ci.yml",
    ".circleci/config.yml",
    ".travis.yml",
    ".cirrus.yml",
    ".woodpecker.yml",
    ".drone.yml",
    ".buildkite/pipeline.yml",
    ".builds",
    "azure-pipelines.yml",
    "bitbucket-pipelines.yml",
    "Jenkinsfile",
    "appveyor.yml",
    ".forgejo/workflows",
    ".gitea/workflows",
];

/// Programs that run what a file of the project says, or another command.
const STARTERS: [&str; 42] = [
    "act",
    "bazel",
    "bazelisk",
    "buck2",
    "devbox",
    "devenv",
    "direnv",
    "docker",
    "docker-compose",
    "earthly",
    "eval",
    "gradle",
    "hone",
    "invoke",
    "lefthook",
    "mage",
    "meson",
    "mise",
    "moon",
    "mvn",
    "ninja",
    "nix",
    "nix-build",
    "nix-shell",
    "nox",
    "nu",
    "parallel",
    "pixi",
    "podman",
    "poetry",
    "pre-commit",
    "prek",
    "pwsh",
    "rake",
    "scons",
    "task",
    "tox",
    "turbo",
    "uv",
    "uvx",
    "watchexec",
    "xargs",
];

/// Programs that only name the words that follow them.
const MENTIONS: [&str; 16] = [
    "echo", "printf", "which", "type", "hash", "grep", "rg", "git", "gh", "brew", "test", "[",
    "[[", "cat", "sed", "awk",
];

/// Programs that run a file in their own language.
const INTERPRETERS: [&str; 9] = [
    "bash", "sh", "zsh", "dash", "python", "python3", "node", "ruby", "perl",
];

/// Programs that run the scripts of a `package.json`.
const SCRIPT_RUNNERS: [&str; 7] = ["bun", "bunx", "deno", "npm", "npx", "pnpm", "yarn"];

/// How deep one command is followed into others.
const DEPTH: usize = 8;

static STARTED: LazyLock<Regex> =
    LazyLock::new(|| fixed(r#"\bCommand::new\(\s*(?:"([^"]*)"\s*\))?"#));

impl Gates {
    /// Read the gates of the project in this folder.
    pub fn read(
        tree: &dyn SourceTree,
        root: &Path,
        workspace: &Workspace,
    ) -> Result<Self, Refusal> {
        let mut reader = Reader {
            tree,
            root,
            workspace,
            gates: Self::default(),
            aliases: BTreeMap::new(),
            workflows: BTreeMap::new(),
        };
        reader.read()?;
        Ok(reader.gates)
    }
}

/// The text of a file of the project, or `None` when it is not there.
pub fn text_of(tree: &dyn SourceTree, root: &Path, path: &str) -> Result<Option<String>, Refusal> {
    let place = root.join(path);
    let text = tree
        .read(&place)
        .map_err(|fault| Refusal::Unreadable(place.display().to_string(), fault.to_string()))?;
    Ok(text.map(|text| String::from_utf8_lossy(&text).into_owned()))
}

struct Reader<'r> {
    tree: &'r dyn SourceTree,
    root: &'r Path,
    workspace: &'r Workspace,
    gates: Gates,
    aliases: BTreeMap<String, Vec<String>>,
    workflows: BTreeMap<String, Node>,
}

/// What holds for every command of a script.
#[derive(Clone)]
struct Around {
    at: Setting,
    env: Names,
    named_toolchain: Option<String>,
    default_toolchain: Option<String>,
    depth: usize,
}

impl Around {
    fn with_force(&self, force: Force) -> Self {
        let mut around = self.clone();
        around.at.force = around.at.force.max(force);
        around.depth += 1;
        around
    }
}

impl Reader<'_> {
    fn read(&mut self) -> Result<(), Refusal> {
        for path in [".cargo/config.toml", ".cargo/config"] {
            if let Some(text) = text_of(self.tree, self.root, path)? {
                self.gates.cargo_config = text.parse().unwrap_or_default();
                break;
            }
        }
        self.aliases = aliases(&self.gates.cargo_config);
        for path in ELSEWHERE {
            let place = self.root.join(path);
            let is_there = self.tree.is_folder(&place) || self.text(path)?.is_some();
            if is_there {
                self.gates.elsewhere.push(path.to_string());
            }
        }
        self.read_workflows()?;
        if let Some(text) = self.text(GATE_LIST)? {
            self.gates.files.push(GATE_LIST.to_string());
            self.gate_list(&text)?;
        }
        Ok(())
    }

    fn text(&self, path: &str) -> Result<Option<String>, Refusal> {
        text_of(self.tree, self.root, path)
    }

    fn close(&mut self, at: &Setting, what: String) {
        // What cannot stop a change is no gate, whatever it runs.
        if !matches!(at.force, Force::Passes(_)) {
            let entry = (at.clone(), what);
            if !self.gates.closed.contains(&entry) {
                self.gates.closed.push(entry);
            }
        }
    }

    fn job(&mut self, place: Place, name: &str, runs_on: Option<String>) -> usize {
        self.gates.jobs.push(Job {
            place,
            name: name.to_string(),
            runs_on,
        });
        self.gates.jobs.len() - 1
    }

    fn gate_list(&mut self, text: &str) -> Result<(), Refusal> {
        let refused = |fault: &str| Refusal::Unreadable(GATE_LIST.to_string(), fault.to_string());
        let list: serde_json::Value =
            serde_json::from_str(text).map_err(|fault| refused(&fault.to_string()))?;
        let gates = list["gates"]
            .as_array()
            .ok_or_else(|| refused("it has no list of gates"))?;
        let lines: Vec<usize> = text
            .lines()
            .enumerate()
            .filter(|(_, line)| {
                line.trim_start_matches([' ', '\t', '{'])
                    .starts_with("\"command\"")
            })
            .map(|(index, _)| index + 1)
            .collect();
        for (index, gate) in gates.iter().enumerate() {
            let Some(command) = gate["command"].as_str() else {
                continue;
            };
            let line = match lines.get(index) {
                Some(line) if lines.len() == gates.len() => *line,
                _ => 0,
            };
            let place = Place::new(GATE_LIST, line);
            let job = self.job(
                place.clone(),
                gate["name"].as_str().unwrap_or_default(),
                None,
            );
            let force = if gate["required"] == serde_json::Value::Bool(false) {
                Force::Passes("the list says that it is not required")
            } else {
                Force::Stops
            };
            let around = Around {
                at: Setting {
                    place,
                    when: When::Change,
                    force,
                    job,
                },
                env: Names::new(),
                named_toolchain: None,
                default_toolchain: None,
                depth: 0,
            };
            self.script(command, None, STARTED_BY_SH, &around)?;
        }
        Ok(())
    }

    fn read_workflows(&mut self) -> Result<(), Refusal> {
        let mut names: Vec<String> = self
            .tree
            .entries(&self.root.join(WORKFLOWS))
            .into_iter()
            .map(|entry| entry.name)
            .filter(|name| name.ends_with(".yml") || name.ends_with(".yaml"))
            .collect();
        names.sort();
        for name in names {
            let path = format!("{WORKFLOWS}/{name}");
            let Some(text) = self.text(&path)? else {
                continue;
            };
            self.gates.files.push(path.clone());
            match yaml::parse(&text) {
                Some(node) => {
                    self.workflows.insert(path, node);
                }
                None if text.trim().is_empty() => {}
                None => {
                    let job = self.job(Place::file(&path), &path, None);
                    let at = Setting {
                        place: Place::file(&path),
                        when: When::Change,
                        force: Force::Stops,
                        job,
                    };
                    self.close(
                        &at,
                        format!("{path}, which uses YAML that it does not know"),
                    );
                }
            }
        }
        for (path, workflow) in self.workflows.clone() {
            if let Some(when) = when(&workflow) {
                self.workflow(&path, &workflow, when, Force::Stops, 0)?;
            }
        }
        Ok(())
    }

    fn workflow(
        &mut self,
        path: &str,
        workflow: &Node,
        when: When,
        outer: Force,
        depth: usize,
    ) -> Result<(), Refusal> {
        let jobs = workflow.get("jobs").map(Node::entries).unwrap_or_default();
        for (name, job) in jobs {
            let runs_on = job.get("runs-on").map(|node| match node.text() {
                Some(text) => text.to_string(),
                None => format!("{:?}", node.value),
            });
            let line = job.line.saturating_sub(1).max(1);
            let index = self.job(Place::new(path, line), name, runs_on);
            for names in combinations(job) {
                let Some(own) = force(job, &names) else {
                    continue;
                };
                let at = Setting {
                    place: Place::new(path, line),
                    when,
                    force: outer.max(own),
                    job: index,
                };
                if let Some(called) = job.get("uses") {
                    let target = called.text().unwrap_or_default();
                    let local = target.strip_prefix("./").unwrap_or_default();
                    match self.workflows.get(local).cloned() {
                        Some(inner) if depth < DEPTH => {
                            self.workflow(local, &inner, when, at.force, depth + 1)?;
                        }
                        _ => {
                            let mut at = at;
                            at.place = Place::new(path, called.line);
                            self.close(&at, format!("the workflow {target}"));
                        }
                    }
                    continue;
                }
                self.steps(path, workflow, job, names, at)?;
            }
        }
        Ok(())
    }

    fn steps(
        &mut self,
        path: &str,
        workflow: &Node,
        job: &Node,
        mut names: Names,
        at: Setting,
    ) -> Result<(), Refusal> {
        let mut variables = env(workflow, &names);
        variables.extend(env(job, &names));
        for (name, value) in &variables {
            names.insert(format!("env.{name}"), value.clone());
        }
        let mut around = Around {
            at,
            named_toolchain: None,
            default_toolchain: None,
            env: variables,
            depth: 0,
        };
        let default_shell = [job, workflow]
            .into_iter()
            .find_map(|node| node.get("defaults")?.get("run")?.get("shell")?.text());
        for step in job.get("steps").map(Node::items).unwrap_or_default() {
            let Some(own) = force(step, &names) else {
                continue;
            };
            let mut here = around.with_force(own);
            here.depth = 0;
            here.env.extend(env(step, &names));
            if let Some(uses) = step.get("uses") {
                here.at.place = Place::new(path, uses.line);
                let with = step.get("with").map(Node::entries).unwrap_or_default();
                let with = with
                    .iter()
                    .filter_map(|(key, value)| Some((key.clone(), fill(value.text()?, &names))))
                    .collect();
                self.action(uses.text().unwrap_or_default(), with, &here, &mut around)?;
            }
            if let Some(run) = step.get("run") {
                here.at.place = Place::new(path, run.line);
                let shell = step.get("shell").and_then(Node::text).or(default_shell);
                let shell = match shell {
                    None => STEP,
                    Some("sh") => STEP,
                    Some("bash") => Shell {
                        stops: true,
                        pipefail: true,
                    },
                    Some(own) if own.starts_with("bash ") || own.starts_with("sh ") => Shell {
                        stops: own.contains('e'),
                        pipefail: own.contains("pipefail"),
                    },
                    Some(other) => {
                        self.close(&here.at, format!("a step in the shell {other}"));
                        continue;
                    }
                };
                let script = fill(run.text().unwrap_or_default(), &names);
                self.script(&script, Some(run.line), shell, &here)?;
                if let Some(toolchain) = chosen_toolchain(&script, "default") {
                    around.default_toolchain = Some(toolchain);
                }
                if let Some(toolchain) = chosen_toolchain(&script, "override") {
                    around.named_toolchain = Some(toolchain);
                }
            }
        }
        Ok(())
    }

    /// Commands that an action stands for are added as those commands.
    fn action(
        &mut self,
        uses: &str,
        with: Names,
        here: &Around,
        around: &mut Around,
    ) -> Result<(), Refusal> {
        let (name, version) = uses.split_once('@').unwrap_or((uses, ""));
        let name = name
            .trim_start_matches("https://github.com/")
            .to_lowercase();
        if name.starts_with("./") {
            self.close(&here.at, format!("the action {uses}"));
            return Ok(());
        }
        let input = |key: &str| with.get(key).map_or("", String::as_str).trim().to_string();
        let toolchain = || Some(input("toolchain")).filter(|toolchain| !toolchain.is_empty());
        let mut command = None;
        match name.as_str() {
            "dtolnay/rust-toolchain" => {
                let from_version = Some(version)
                    .filter(|version| !matches!(*version, "master" | "v1"))
                    .map(str::to_string);
                around.default_toolchain = toolchain().or(from_version);
            }
            "actions-rs/toolchain" if input("override") != "true" => {
                around.default_toolchain = toolchain();
            }
            // The others are taken to go over a `rust-toolchain.toml`, as some of them do.
            other if installs_rust(other) => {
                let keys = ["toolchain", "channel", "rust-version", "version"];
                let mut given = keys.into_iter().map(input);
                if let Some(toolchain) = given.find(|toolchain| !toolchain.is_empty()) {
                    around.named_toolchain = Some(toolchain);
                }
            }
            "embarkstudios/cargo-deny-action" => {
                let what = Some(input("command")).filter(|word| !word.is_empty());
                command = Some(format!(
                    "cargo deny {} {}",
                    what.unwrap_or_else(|| "check".to_string()),
                    input("command-arguments")
                ));
            }
            "rustsec/audit-check" | "actions-rs/audit-check" | "actions-rust-lang/audit" => {
                command = Some("cargo audit".to_string());
            }
            "actions-rs/clippy-check" | "actions-rs-plus/clippy-check" => {
                command = Some(format!("cargo clippy {}", input("args")));
            }
            "actions-rust-lang/rustfmt" => command = Some("cargo fmt --all --check".to_string()),
            "actions-rs/tarpaulin" => {
                command = Some(format!("cargo tarpaulin {}", input("args")));
            }
            other if other.ends_with("/cargo") || other.ends_with("/cargo-action") => {
                command = Some(format!("cargo {} {}", input("command"), input("args")));
            }
            other if may_run_checks(other) => {
                self.close(&here.at, format!("the action {uses}"));
            }
            _ => {}
        }
        if let Some(command) = command {
            self.script(&command, None, STEP, here)?;
        }
        let action = Action {
            name,
            with,
            at: here.at.clone(),
        };
        if !self.gates.actions.contains(&action) {
            self.gates.actions.push(action);
        }
        Ok(())
    }

    /// Follow a script. Its first line is `start` of the file, when that is known.
    fn script(
        &mut self,
        script: &str,
        start: Option<usize>,
        shell: Shell,
        around: &Around,
    ) -> Result<(), Refusal> {
        if around.depth > DEPTH {
            self.close(&around.at, "commands that start each other".to_string());
            return Ok(());
        }
        for command in commands(script, shell) {
            let mut here = around.with_force(command.force);
            if let Some(start) = start {
                here.at.place = here.at.place.on_line(start + command.line - 1);
            }
            here.env.extend(command.env);
            self.command(command.words, here)?;
        }
        Ok(())
    }

    fn command(&mut self, words: Vec<String>, mut around: Around) -> Result<(), Refusal> {
        let words = unwrapped(words, &mut around);
        let Some((program, arguments)) = words.split_first() else {
            return Ok(());
        };
        if let Some(cargo) = Cargo::read(&words) {
            return self.cargo(cargo, words, around);
        }
        let name = program.rsplit('/').next().unwrap_or(program);
        let what = || format!("`{}`", shortened(&words.join(" ")));
        let first = arguments.iter().find(|word| !word.starts_with('-'));
        let has = |option: &str| arguments.iter().any(|word| word == option);
        let is_closed = match name {
            _ if is_dynamic(program) => true,
            "bash" | "sh" | "zsh" | "dash" if arguments.iter().any(|word| is_script(word)) => {
                let script = arguments.iter().skip_while(|word| !is_script(word)).nth(1);
                let script = script.cloned().unwrap_or_default();
                let shell = Shell {
                    stops: arguments[0].contains('e'),
                    pipefail: has("pipefail"),
                };
                return self.script(&script, None, shell, &around);
            }
            _ if INTERPRETERS.contains(&name) => {
                // Code that is written in place, or comes through a pipe, is no file.
                let in_place = ["-c", "-m", "-e", "-p", "-", "--eval", "--print"];
                first.is_some() && !in_place.iter().any(|option| has(option))
            }
            // The settings that rustup writes.
            "source" | "." => !first.is_some_and(|file| file.ends_with(".cargo/env")),
            "make" | "gmake" => return self.task(arguments, &around, &what(), true),
            "just" => return self.task(arguments, &around, &what(), false),
            _ if SCRIPT_RUNNERS.contains(&name) => {
                let installs = ["install", "i", "ci", "add"];
                let is_install = first.is_some_and(|word| installs.contains(&word.as_str()));
                !is_install && self.scripts_can_run_cargo()?
            }
            "docker" | "podman" => first.is_some_and(|word| {
                matches!(&**word, "build" | "buildx" | "compose" | "run" | "exec")
            }),
            "mise" => !first.is_some_and(|word| matches!(&**word, "install" | "trust")),
            _ if STARTERS.contains(&name) => true,
            _ if program.contains('/') => is_file_of_project(program),
            _ if MENTIONS.contains(&name) => false,
            // A program that is given Cargo can run it.
            _ => arguments.iter().any(|word| {
                Cargo::read(std::slice::from_ref(word)).is_some() || word.starts_with("cargo ")
            }),
        };
        if is_closed {
            self.close(&around.at, what());
        } else {
            self.add(words, None, around);
        }
        Ok(())
    }

    fn add(&mut self, words: Vec<String>, cargo: Option<Cargo>, around: Around) {
        let toolchain = cargo.as_ref().and_then(|cargo| cargo.toolchain.clone());
        let from_env = around.env.get("RUSTUP_TOOLCHAIN").cloned();
        let run = Run {
            words,
            cargo,
            env: around.env,
            named_toolchain: toolchain.or(from_env).or(around.named_toolchain),
            default_toolchain: around.default_toolchain,
            at: around.at,
        };
        if !self.gates.runs.contains(&run) {
            self.gates.runs.push(run);
        }
    }

    fn cargo(&mut self, cargo: Cargo, words: Vec<String>, around: Around) -> Result<(), Refusal> {
        if let Some(meant) = self.aliases.get(&cargo.subcommand) {
            let mut meant = [&["cargo".to_string()], &meant[..], &cargo.arguments[..]].concat();
            if !cargo.rest.is_empty() {
                meant.push("--".to_string());
                meant.extend(cargo.rest);
            }
            if around.depth > DEPTH {
                self.close(&around.at, "commands that start each other".to_string());
                return Ok(());
            }
            return self.command(meant, around.with_force(Force::Stops));
        }
        let is_closed = if cargo.is("run") {
            self.program_can_run_cargo(&cargo)?
        } else {
            !cargo.is_known() || is_dynamic(&cargo.subcommand)
        };
        if is_closed {
            let what = format!("`{}`", shortened(&words.join(" ")));
            self.close(&around.at, what);
        }
        self.add(words, Some(cargo), around);
        Ok(())
    }

    /// A program of the project can start any command, unless its source shows each
    /// program that it starts, and none of those starts others.
    fn program_can_run_cargo(&self, cargo: &Cargo) -> Result<bool, Refusal> {
        let manifests = &self.workspace.manifests;
        let mut folders = BTreeMap::new();
        for module in &self.workspace.modules {
            if let Some(name) = manifests.of(&module.package).package_name()? {
                folders.insert(name, module.package.as_str());
            }
        }
        let named = cargo.value("-p").or_else(|| cargo.value("--package"));
        let start = match named {
            Some(name) => folders.get(name).copied(),
            None => manifests.of(HERE).has_package().then_some(HERE),
        };
        let Some(start) = start else { return Ok(true) };
        let mut waiting = vec![start];
        let mut seen = BTreeSet::new();
        while let Some(folder) = waiting.pop() {
            if !seen.insert(folder) {
                continue;
            }
            for module in self.workspace.production().filter(|m| m.package == folder) {
                let starts_others = STARTED.captures_iter(&module.source).any(|found| {
                    found.get(1).is_none_or(|program| {
                        let name = program.as_str().rsplit('/').next().unwrap_or_default();
                        Cargo::read(&[name.to_string()]).is_some()
                            || matches!(name, "make" | "just")
                            || is_file_of_project(program.as_str())
                            || [&INTERPRETERS[..], &SCRIPT_RUNNERS, &STARTERS]
                                .iter()
                                .any(|names| names.contains(&name))
                    })
                });
                if starts_others {
                    return Ok(true);
                }
            }
            for name in manifests.packages_needed_by(folder) {
                waiting.extend(folders.get(name).copied());
            }
        }
        Ok(false)
    }

    /// Does a script of a `package.json` here run Cargo, or something that can?
    fn scripts_can_run_cargo(&self) -> Result<bool, Refusal> {
        let starts = |script: &str| {
            commands(script, STEP).iter().any(|command| {
                let program = command.words.first().map_or("", String::as_str);
                let name = program.rsplit('/').next().unwrap_or_default();
                command.words.iter().any(|word| word.contains("cargo"))
                    || is_dynamic(program)
                    || matches!(name, "make" | "just" | "bash" | "sh")
                    || STARTERS.contains(&name)
                    || is_file_of_project(program)
            })
        };
        for path in own_files(self.tree, self.root, |name| name == "package.json") {
            let text = self.text(&path)?.unwrap_or_default();
            let Ok(package) = serde_json::from_str::<serde_json::Value>(&text) else {
                return Ok(true);
            };
            let scripts = package["scripts"].as_object();
            let mut scripts = scripts.into_iter().flat_map(|scripts| scripts.values());
            if scripts.any(|script| script.as_str().is_some_and(starts)) {
                return Ok(true);
            }
        }
        Ok(false)
    }

    /// Follow a recipe, when the file with it is plain.
    fn task(
        &mut self,
        arguments: &[String],
        around: &Around,
        what: &str,
        of_make: bool,
    ) -> Result<(), Refusal> {
        let files: &[&str] = if of_make {
            &["GNUmakefile", "makefile", "Makefile"]
        } else {
            &["justfile", "Justfile", ".justfile"]
        };
        let is_plain = |word: &String| {
            !is_dynamic(word)
                && (!word.starts_with('-') || word.starts_with("-j") || word == "-s")
                && !word.contains('=')
        };
        let mut read = None;
        for path in files {
            if let Some(text) = self.text(path)? {
                let tasks = if of_make {
                    Tasks::of_makefile(&text)
                } else {
                    Tasks::of_justfile(&text)
                };
                read = tasks.map(|tasks| ((*path).to_string(), tasks));
                break;
            }
        }
        let names: Vec<String> = arguments
            .iter()
            .filter(|word| !word.starts_with('-'))
            .cloned()
            .collect();
        let found = read
            .filter(|_| arguments.iter().all(is_plain))
            .and_then(|(path, tasks)| {
                let names = if names.is_empty() {
                    vec![tasks.first.clone()?]
                } else {
                    names
                };
                let order = in_order(&tasks, &names)?;
                Some((path, tasks, order))
            });
        let Some((path, tasks, order)) = found.filter(|_| around.depth <= DEPTH) else {
            self.close(&around.at, what.to_string());
            return Ok(());
        };
        let lines = order
            .iter()
            .filter_map(|name| tasks.get(name))
            .flat_map(|t| &t.lines);
        for (line, command) in lines {
            let text = command.trim_start_matches(['@', '-', '+', ' ']);
            let marks = &command[..command.len() - text.len()];
            let force = if marks.contains('-') {
                Force::Passes("a - in front of it lets a failure through")
            } else {
                Force::Stops
            };
            let mut here = around.with_force(force);
            here.at.place = Place::new(&path, *line);
            self.script(text, None, STARTED_BY_SH, &here)?;
        }
        Ok(())
    }
}

/// What `sh -c` does with a line of a list, a `Makefile` or a `justfile`.
const STARTED_BY_SH: Shell = Shell {
    stops: false,
    pipefail: false,
};

/// What a step of a workflow gets when it names no shell.
const STEP: Shell = Shell {
    stops: true,
    pipefail: false,
};

/// The tasks with everything they need, each before what needs it. `None` when one of
/// them is not in the file.
fn in_order(tasks: &Tasks, names: &[String]) -> Option<Vec<String>> {
    fn add(
        tasks: &Tasks,
        name: &str,
        order: &mut Vec<String>,
        open: &mut Vec<String>,
    ) -> Option<()> {
        if order.iter().chain(open.iter()).any(|known| known == name) {
            return Some(());
        }
        let task = tasks.get(name)?;
        open.push(name.to_string());
        for need in &task.needs {
            add(tasks, need, order, open)?;
        }
        order.push(name.to_string());
        Some(())
    }
    let mut order = Vec::new();
    for name in names {
        add(tasks, name, &mut order, &mut Vec::new())?;
    }
    Some(order)
}

/// The command without programs that only start another one.
fn unwrapped(mut words: Vec<String>, around: &mut Around) -> Vec<String> {
    loop {
        let name = words.first().map_or("", String::as_str);
        let options = |words: &[String]| {
            words[1..]
                .iter()
                .take_while(|word| word.starts_with('-'))
                .count()
        };
        let taken = match name.rsplit('/').next().unwrap_or(name) {
            "time" | "command" | "exec" | "nohup" | "sudo" | "nice" | "env" => 1 + options(&words),
            "timeout" => 2 + options(&words),
            "rustup" if words.get(1).is_some_and(|word| word == "run") => {
                let from = 2 + words[2..].iter().take_while(|w| w.starts_with('-')).count();
                around.named_toolchain = words.get(from).cloned();
                from + 1
            }
            _ if name.contains('=') && !name.contains(['/', '$', '{']) => {
                if let Some((name, value)) = name.split_once('=') {
                    around.env.insert(name.to_string(), value.to_string());
                }
                1
            }
            _ => return words,
        };
        words.drain(..taken.min(words.len()));
    }
}

/// The toolchain that a script makes the one to use, by `rustup default` or
/// `rustup override set`.
fn chosen_toolchain(script: &str, how: &str) -> Option<String> {
    commands(script, STEP).iter().rev().find_map(|command| {
        let words: Vec<&str> = command.words.iter().map(String::as_str).collect();
        match words[..] {
            ["rustup", "default", toolchain, ..] if how == "default" => Some(toolchain.to_string()),
            ["rustup", "override", "set", toolchain, ..] if how == "override" => {
                Some(toolchain.to_string())
            }
            _ => None,
        }
    })
}

/// Does an action with this name install a toolchain that it is given?
fn installs_rust(name: &str) -> bool {
    ["toolchain", "setup-rust", "install-rust"]
        .iter()
        .any(|word| name.contains(word))
}

/// Can an action with this name run a check of Rust code? The ones that only install a
/// tool or keep a cache cannot.
fn may_run_checks(name: &str) -> bool {
    let (_, action) = name.split_once('/').unwrap_or(("", name));
    let checks = [
        "audit",
        "deny",
        "clippy",
        "rustfmt",
        "tarpaulin",
        "llvm-cov",
        "nextest",
        "msrv",
        "cargo",
        "rust-check",
        "rust-ci",
        "rust-build",
    ];
    let helps = [
        "install",
        "setup",
        "cache",
        "binstall",
        "toolchain",
        "semver",
    ];
    checks.iter().any(|word| action.contains(word))
        && !helps.iter().any(|word| action.contains(word))
}

/// Is a part of it worked out when it runs?
fn is_dynamic(word: &str) -> bool {
    word.contains(['$', '`']) || word.contains("{{")
}

/// `-c`, alone or with other letters as in `-ec`.
fn is_script(option: &str) -> bool {
    option.starts_with('-') && !option.starts_with("--") && option.ends_with('c')
}

/// Is this path a file that the project wrote? A program that Cargo built is not.
fn is_file_of_project(program: &str) -> bool {
    program.contains('/')
        && !program.starts_with('/')
        && !program.starts_with('~')
        && !program.contains("target/")
}

fn shortened(text: &str) -> String {
    let line = text.lines().next().unwrap_or_default();
    match line.char_indices().nth(80) {
        Some((end, _)) => format!("{}..", &line[..end]),
        None => line.to_string(),
    }
}

fn aliases(config: &Table) -> BTreeMap<String, Vec<String>> {
    let Some(table) = config.get("alias").and_then(toml::Value::as_table) else {
        return BTreeMap::new();
    };
    let words = |value: &toml::Value| match value {
        toml::Value::String(text) => Some(text.split_whitespace().map(str::to_string).collect()),
        toml::Value::Array(words) => words
            .iter()
            .map(|word| word.as_str().map(str::to_string))
            .collect(),
        _ => None,
    };
    table
        .iter()
        .filter_map(|(name, value)| Some((name.clone(), words(value)?)))
        .collect()
}

#[cfg(test)]
mod tests {
    use std::path::Path;

    use crate::gates::{Gates, Run};
    use crate::testing::{Written, ROOT};
    use crate::workspace::Workspace;

    const PACKAGE: (&str, &str) = ("Cargo.toml", "[package]\nname = \"subject\"");

    fn read(files: &[(&str, &str)]) -> Gates {
        let tree = Written::new(&[&[PACKAGE], files].concat());
        let workspace = Workspace::read(&tree, Path::new(ROOT)).unwrap();
        Gates::read(&tree, Path::new(ROOT), &workspace).unwrap()
    }

    /// A workflow for every push, with these lines as the steps of its one job.
    fn steps(steps: &str) -> String {
        let steps: Vec<String> = steps.lines().map(|line| format!("      {line}")).collect();
        let steps = steps.join("\n");
        format!("on: push\njobs:\n  test:\n    runs-on: ubuntu-latest\n    steps:\n{steps}\n")
    }

    fn list(command: &str) -> String {
        let command = serde_json::Value::String(command.to_string());
        format!("{{\"gates\": [\n{{\"command\": {command}}}\n]}}")
    }

    fn labels<'r>(runs: impl IntoIterator<Item = &'r Run>) -> Vec<String> {
        runs.into_iter()
            .map(|run| format!("{} {}", run.at.place.label(), run.text()))
            .collect()
    }

    fn sure(gates: &Gates) -> Vec<String> {
        labels(gates.search(|run| run.cargo.is_some()).sure)
    }

    const CI: &str = ".github/workflows/ci.yml";

    #[test]
    fn commands_come_from_workflows_and_the_gate_list() {
        let workflow = steps("- run: |\n    cd x\n    cargo test\n- run: cargo doc");
        let gates = read(&[
            (CI, &workflow),
            (".hone-gates.json", &list("cargo deny check")),
        ]);
        assert_eq!(
            sure(&gates),
            [
                format!("{CI}:8 cargo test"),
                format!("{CI}:9 cargo doc"),
                ".hone-gates.json:2 cargo deny check".to_string()
            ]
        );
        assert_eq!(gates.unseen(), None);
    }

    #[test]
    fn what_never_runs_or_is_only_said_is_no_command() {
        let workflow = steps(
            "# - run: cargo audit\n- run: echo \"cargo audit\"\n- run: cargo audit\n  if: false\n\
             - name: cargo audit\n  run: 'true' # cargo audit",
        );
        let by_hand = steps("- run: cargo audit").replace("on: push", "on: workflow_dispatch");
        let gates = read(&[(CI, &workflow), (".github/workflows/hand.yml", &by_hand)]);
        assert!(gates.runs.iter().all(|run| run.cargo.is_none()));
        assert_eq!(gates.unseen(), None);
    }

    #[test]
    fn a_failure_that_stops_nothing_is_told_apart() {
        let workflow = steps(
            "- run: cargo audit || true\n- run: cargo audit\n  continue-on-error: true\n\
             - run: cargo audit\n  if: github.actor == 'x'",
        );
        let gates = read(&[(CI, &workflow)]);
        let search = gates.search(|run| run.is("audit"));
        assert_eq!(
            (
                search.sure.len(),
                search.doubtful.len(),
                search.passes.len()
            ),
            (0, 1, 2)
        );
    }

    #[test]
    fn a_matrix_fills_in_a_command() {
        let workflow = "on: push\njobs:\n  a:\n    strategy:\n      matrix:\n        what: [bans, licenses]\n    \
                        steps:\n      - run: cargo deny check ${{ matrix.what }}\n";
        let gates = read(&[(CI, workflow)]);
        assert_eq!(
            sure(&gates),
            [
                format!("{CI}:8 cargo deny check bans"),
                format!("{CI}:8 cargo deny check licenses")
            ]
        );
    }

    #[test]
    fn a_called_workflow_runs_as_its_caller_does() {
        let called = steps("- run: cargo test").replace("on: push", "on: workflow_call");
        let caller = "on: push\njobs:\n  all:\n    uses: ./.github/workflows/called.yml\n";
        let path = ".github/workflows/called.yml";
        assert!(read(&[(path, &called)]).runs.is_empty());
        let gates = read(&[(path, &called), (CI, caller)]);
        assert_eq!(sure(&gates), [format!("{path}:6 cargo test")]);
        assert_eq!(gates.unseen(), None);
        let far = caller.replace(
            "./.github/workflows/called.yml",
            "a/b/.github/workflows/c.yml@v1",
        );
        assert!(read(&[(CI, &far)]).unseen().is_some());
    }

    #[test]
    fn recipes_and_aliases_are_followed() {
        let files = [
            (
                "Makefile",
                "ci: lint\n\tcargo test\nlint:\n\t-cargo fmt --check\n\tcargo lint\n",
            ),
            (
                ".cargo/config.toml",
                "[alias]\nlint = \"clippy --all-targets\"\n",
            ),
            (".hone-gates.json", &list("make ci")),
        ];
        assert_eq!(
            sure(&read(&files)),
            [
                "Makefile:5 cargo clippy --all-targets",
                "Makefile:2 cargo test"
            ]
        );
    }

    #[test]
    fn what_cannot_be_followed_is_named() {
        for command in [
            "./scripts/ci.sh",
            "bash scripts/ci.sh",
            "make ci",
            "just",
            "cargo xtask ci",
            "cargo make ci",
            "$RUNNER test",
            "nix develop -c cargo test",
            "xvfb-run cargo test",
            "docker run image cargo test",
            "python3 ci.py",
        ] {
            let gates = read(&[(".hone-gates.json", &list(command))]);
            assert!(gates.unseen().is_some(), "{command}");
        }
        for command in [
            "bash -c 'cargo test'",
            "timeout 60 cargo test",
            "RUST_BACKTRACE=1 cargo test",
            "sudo apt-get install -y x && cargo test",
            "bun run lint && cargo test",
            "./target/release/subject --version && cargo test",
            "brew install cargo-deny && cargo test",
            "node -p \"require('./package.json').version\" && cargo test",
            ". \"$HOME/.cargo/env\" && cargo test",
        ] {
            let gates = read(&[(".hone-gates.json", &list(command))]);
            assert_eq!(gates.unseen(), None, "{command}");
            assert_eq!(sure(&gates).len(), 1, "{command}");
        }
    }

    #[test]
    fn a_program_of_the_project_is_followed_as_far_as_what_it_starts() {
        let gate = list("cargo run -p subject -- check");
        let unseen = |source: &str| {
            let files = [("src/main.rs", source), (".hone-gates.json", &*gate)];
            read(&files).unseen().is_some()
        };
        assert!(!unseen("fn main() {}"));
        assert!(!unseen("fn main() { Command::new(\"git\").status(); }"));
        assert!(unseen("fn main() { Command::new(\"cargo\").status(); }"));
        assert!(unseen("fn main() { Command::new(tool).status(); }"));
    }

    #[test]
    fn a_script_of_a_package_can_run_cargo() {
        let unseen = |script: &str| {
            let package = format!("{{\"scripts\": {{\"lint\": \"{script}\"}}}}");
            let gate = list("bun run lint");
            read(&[("web/package.json", &package), (".hone-gates.json", &gate)])
                .unseen()
                .is_some()
        };
        assert!(!unseen("biome check"));
        assert!(unseen("cargo clippy"));
        assert!(unseen("./lint.sh"));
    }

    #[test]
    fn a_project_without_gates_says_so() {
        assert!(read(&[]).unseen().is_some());
        let gates = read(&[(CI, &steps("- run: cargo test")), (".gitlab-ci.yml", "")]);
        let (why, places) = gates.unseen().unwrap();
        assert!(why.starts_with(".gitlab-ci.yml can run more"), "{why}");
        assert_eq!(places.len(), 1);
    }

    #[test]
    fn each_command_has_the_toolchain_of_its_job() {
        let workflow = steps(
            "- uses: dtolnay/rust-toolchain@1.85\n- run: cargo test\n- run: cargo +nightly fmt\n\
             - run: rustup run beta cargo check\n- run: rustup override set 1.80\n- run: cargo doc",
        );
        let gates = read(&[(CI, &workflow)]);
        let found: Vec<(&str, Option<&str>, Option<&str>)> = gates
            .runs
            .iter()
            .filter_map(|run| {
                let cargo = run.cargo.as_ref()?;
                Some((
                    &*cargo.subcommand,
                    run.named_toolchain.as_deref(),
                    run.default_toolchain.as_deref(),
                ))
            })
            .collect();
        assert_eq!(
            found,
            [
                ("test", None, Some("1.85")),
                ("fmt", Some("nightly"), Some("1.85")),
                ("check", Some("beta"), Some("1.85")),
                ("doc", Some("1.80"), Some("1.85")),
            ]
        );
    }

    #[test]
    fn an_action_that_checks_stands_for_its_command() {
        let workflow = steps(
            "- uses: EmbarkStudios/cargo-deny-action@v2\n  with:\n    command: check bans\n\
             - uses: rustsec/audit-check@v2\n- uses: taiki-e/install-action@cargo-deny",
        );
        let gates = read(&[(CI, &workflow)]);
        assert_eq!(
            sure(&gates),
            [
                format!("{CI}:6 cargo deny check bans"),
                format!("{CI}:9 cargo audit")
            ]
        );
        assert_eq!(gates.unseen(), None);
        let other = read(&[(CI, &steps("- uses: someone/clippy-action@v1"))]);
        assert!(other.unseen().is_some());
    }

    #[test]
    fn an_action_can_run_cargo_or_install_rust_under_another_name() {
        let workflow = steps(
            "- uses: hecrj/setup-rust-action@v2\n  with:\n    rust-version: 1.85\n\
             - uses: actions-rs/cargo@v1\n  with:\n    command: fmt\n    args: -- --check\n\
             - uses: actions-rs/clippy-check@v1\n  with:\n    args: --all-features",
        );
        let gates = read(&[(CI, &workflow)]);
        let found: Vec<_> = gates
            .runs
            .iter()
            .filter_map(|run| {
                let subcommand = run.cargo.as_ref()?.subcommand.as_str();
                Some((subcommand, run.named_toolchain.as_deref()))
            })
            .collect();
        assert_eq!(found, [("fmt", Some("1.85")), ("clippy", Some("1.85"))]);
        assert_eq!(gates.unseen(), None);
    }

    #[test]
    fn an_action_can_be_named_by_its_address() {
        let workflow =
            steps("- uses: https://github.com/dtolnay/rust-toolchain@1.85\n- run: cargo test");
        let gates = read(&[(CI, &workflow)]);
        assert_eq!(gates.runs[0].default_toolchain.as_deref(), Some("1.85"));
        assert_eq!(gates.unseen(), None);
    }
}
