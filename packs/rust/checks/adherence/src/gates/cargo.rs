//! What a command that runs Cargo asks of it.

/// Options in front of a subcommand that take the next word.
const WITH_VALUE: [&str; 5] = ["--color", "--config", "-Z", "-C", "--manifest-path"];

/// Subcommands that do what their name says, and start no command of the project.
const KNOWN: [&str; 45] = [
    "about",
    "add",
    "audit",
    "auditable",
    "bench",
    "binstall",
    "build",
    "check",
    "clean",
    "clippy",
    "cyclonedx",
    "deny",
    "dist",
    "doc",
    "expand",
    "fetch",
    "fix",
    "fmt",
    "fuzz",
    "generate-lockfile",
    "geiger",
    "install",
    "license",
    "llvm-cov",
    "locate-project",
    "login",
    "machete",
    "metadata",
    "miri",
    "mutants",
    "ndk",
    "nextest",
    "outdated",
    "owner",
    "package",
    "pkgid",
    "public-api",
    "publish",
    "semver-checks",
    "tarpaulin",
    "test",
    "tree",
    "udeps",
    "update",
    "vet",
];

/// Subcommands that can run another one, given after them.
const RUNS_ANOTHER: [&str; 2] = ["hack", "minimal-versions"];

/// One command of Cargo.
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct Cargo {
    /// The toolchain after a `+`.
    pub toolchain: Option<String>,
    /// The subcommand, in its long form. For `cargo hack test` it is `test`.
    pub subcommand: String,
    /// The arguments up to a `--`. For `cargo hack` its own options are among them.
    pub arguments: Vec<String>,
    /// The options in front of the subcommand.
    pub in_front: Vec<String>,
    /// The arguments after the `--`.
    pub rest: Vec<String>,
}

impl Cargo {
    /// Read the words of a command, when its program is Cargo.
    pub fn read(words: &[String]) -> Option<Self> {
        let (program, words) = words.split_first()?;
        let name = program.rsplit('/').next()?;
        if let Some(plugin) = name.strip_prefix("cargo-") {
            // `cargo-audit audit` is the program behind `cargo audit`.
            let words = match words.first() {
                Some(first) if first == plugin => &words[1..],
                _ => words,
            };
            return Some(Self::of(None, &[], plugin, words));
        }
        if name != "cargo" {
            return None;
        }
        let toolchain = words.first().and_then(|word| word.strip_prefix('+'));
        let mut at = usize::from(toolchain.is_some());
        while let Some(option) = words.get(at).filter(|word| word.starts_with('-')) {
            at += 1 + usize::from(WITH_VALUE.contains(&option.as_str()));
        }
        let subcommand = words.get(at).map_or("", String::as_str);
        let rest = words.get(at + 1..).unwrap_or_default();
        let in_front = words.get(usize::from(toolchain.is_some())..at);
        Some(Self::of(
            toolchain,
            in_front.unwrap_or_default(),
            subcommand,
            rest,
        ))
    }

    fn of(
        toolchain: Option<&str>,
        in_front: &[String],
        subcommand: &str,
        words: &[String],
    ) -> Self {
        let end = words.iter().position(|word| word == "--");
        let (arguments, rest) = match end {
            Some(end) => (&words[..end], &words[end + 1..]),
            None => (words, &[][..]),
        };
        let mut arguments = arguments.to_vec();
        let mut subcommand = long_form(subcommand);
        if RUNS_ANOTHER.contains(&subcommand) {
            let inner = arguments
                .iter()
                .position(|word| KNOWN.contains(&long_form(word)) || word == "run");
            if let Some(inner) = inner {
                let word = arguments.remove(inner);
                return Self {
                    toolchain: toolchain.map(str::to_string),
                    subcommand: long_form(&word).to_string(),
                    arguments,
                    in_front: in_front.to_vec(),
                    rest: rest.to_vec(),
                };
            }
            subcommand = "hack";
        }
        Self {
            toolchain: toolchain.map(str::to_string),
            subcommand: subcommand.to_string(),
            arguments,
            in_front: in_front.to_vec(),
            rest: rest.to_vec(),
        }
    }

    /// Is it this subcommand?
    pub fn is(&self, subcommand: &str) -> bool {
        self.subcommand == subcommand
    }

    /// Does it have one of these options, alone or as `--name=value`?
    pub fn has(&self, options: &[&str]) -> bool {
        self.arguments.iter().any(|word| {
            let name = word.split_once('=').map_or(word.as_str(), |(name, _)| name);
            options.contains(&name)
        })
    }

    /// The value of an option.
    pub fn value(&self, option: &str) -> Option<&str> {
        let mut words = self.arguments.iter();
        while let Some(word) = words.next() {
            if word == option {
                return words.next().map(String::as_str);
            }
            if let Some(value) = word.strip_prefix(option).and_then(|v| v.strip_prefix('=')) {
                return Some(value);
            }
        }
        None
    }

    /// The folder that it is told to work in, or that has the `Cargo.toml` or the
    /// `Cargo.lock` it is given.
    pub fn folder(&self) -> Option<&str> {
        let front = |option: &str| {
            let at = self.in_front.iter().position(|word| word == option)?;
            self.in_front.get(at + 1).map(String::as_str)
        };
        let of_file = |path| match str::rsplit_once(path, '/') {
            Some((folder, _)) => folder,
            None => crate::folder::HERE,
        };
        let file = self
            .value("--manifest-path")
            .or_else(|| front("--manifest-path"));
        let lock = || {
            let lock = self.value("--file").or_else(|| self.value("-f"));
            lock.filter(|_| self.is("audit"))
        };
        file.or_else(lock).map(of_file).or_else(|| front("-C"))
    }

    /// Does this module know what the subcommand does? It does not know one that the
    /// project or a plugin can define to start anything, such as `xtask` or `make`.
    pub fn is_known(&self) -> bool {
        KNOWN.contains(&self.subcommand.as_str())
            || matches!(
                self.subcommand.as_str(),
                "" | "hack"
                    | "msrv"
                    | "help"
                    | "init"
                    | "new"
                    | "remove"
                    | "search"
                    | "version"
                    | "vendor"
                    | "yank"
                    | "sort"
                    | "spellcheck"
                    | "deb"
                    | "zigbuild"
                    | "bloat"
                    | "cache"
                    | "sweep"
                    | "release"
                    | "about-features"
                    | "rustc"
                    | "rustdoc"
            )
    }

    /// Does it compile the code of the project?
    pub fn compiles(&self) -> bool {
        self.tests()
            || matches!(
                self.subcommand.as_str(),
                "build" | "check" | "clippy" | "doc" | "bench" | "run" | "rustc" | "miri"
            )
    }

    /// Does it run the tests?
    pub fn tests(&self) -> bool {
        let runs = match self.subcommand.as_str() {
            "test" | "tarpaulin" => true,
            "nextest" => self.arguments.first().is_some_and(|word| word == "run"),
            "llvm-cov" => !matches!(
                self.arguments.first().map(String::as_str),
                Some("report" | "clean" | "show-env" | "run")
            ),
            _ => false,
        };
        runs && !self.has(&["--no-run"])
    }
}

fn long_form(subcommand: &str) -> &str {
    match subcommand {
        "b" => "build",
        "c" => "check",
        "d" => "doc",
        "r" => "run",
        "t" => "test",
        other => other,
    }
}

#[cfg(test)]
mod tests {
    use super::Cargo;

    fn read(command: &str) -> Option<Cargo> {
        let words: Vec<String> = command.split(' ').map(str::to_string).collect();
        Cargo::read(&words)
    }

    #[test]
    fn the_subcommand_comes_after_a_toolchain_and_options() {
        let cargo = read("cargo +1.85 --color always --locked t --all -- --nocapture").unwrap();
        assert_eq!(cargo.toolchain.as_deref(), Some("1.85"));
        assert_eq!(cargo.subcommand, "test");
        assert_eq!(cargo.arguments, ["--all"]);
        assert_eq!(cargo.rest, ["--nocapture"]);
        assert_eq!(read("mycargo test"), None);
    }

    #[test]
    fn a_plugin_can_be_run_by_its_own_name() {
        assert_eq!(
            read("cargo-audit audit --deny warnings"),
            read("cargo audit --deny warnings")
        );
        assert!(read("/home/me/.cargo/bin/cargo fmt").unwrap().is("fmt"));
    }

    #[test]
    fn cargo_hack_runs_another_subcommand() {
        let cargo = read("cargo hack --each-feature clippy --all-targets -- -D warnings").unwrap();
        assert!(cargo.is("clippy") && cargo.has(&["--each-feature"]));
        assert_eq!(cargo.rest, ["-D", "warnings"]);
    }

    #[test]
    fn an_option_has_its_value_after_it_or_after_an_equals_sign() {
        for command in ["cargo clippy --features a,b", "cargo clippy --features=a,b"] {
            assert_eq!(read(command).unwrap().value("--features"), Some("a,b"));
        }
        assert_eq!(read("cargo clippy").unwrap().value("--features"), None);
    }

    #[test]
    fn building_the_tests_is_not_running_them() {
        for (command, runs) in [
            ("cargo test", true),
            ("cargo test --no-run", false),
            ("cargo nextest run", true),
            ("cargo nextest list", false),
            ("cargo llvm-cov --workspace", true),
            ("cargo llvm-cov report", false),
            ("cargo build", false),
        ] {
            assert_eq!(read(command).unwrap().tests(), runs, "{command}");
        }
    }

    #[test]
    fn a_command_can_be_about_another_folder() {
        for (command, folder) in [
            (
                "cargo test --manifest-path apps/a/Cargo.toml",
                Some("apps/a"),
            ),
            ("cargo deny --manifest-path=Cargo.toml check", Some(".")),
            ("cargo -C apps/a test", Some("apps/a")),
            ("cargo audit --file apps/a/Cargo.lock", Some("apps/a")),
            ("cargo test", None),
        ] {
            assert_eq!(read(command).unwrap().folder(), folder, "{command}");
        }
    }
}
