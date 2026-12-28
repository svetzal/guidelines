//! What a path or a call reaches outside the process.

use std::sync::LazyLock;

use regex::Regex;

use crate::words::fixed;

/// Something outside the process, or something that is not the same in each run.
#[derive(Clone, Copy, Debug, PartialEq, Eq, Hash)]
pub enum Reach {
    /// The file system.
    FileSystem,
    /// The network.
    Network,
    /// Other processes.
    Processes,
    /// The process environment.
    Environment,
    /// The clock.
    Clock,
    /// A sleep.
    Sleep,
    /// Randomness.
    Randomness,
}

impl Reach {
    /// How a verdict names it.
    pub fn label(self) -> &'static str {
        match self {
            Self::FileSystem => "the file system",
            Self::Network => "the network",
            Self::Processes => "other processes",
            Self::Environment => "the process environment",
            Self::Clock => "the clock",
            Self::Sleep => "sleep",
            Self::Randomness => "randomness",
        }
    }
}

/// The paths that reach outside the process, and what each one reaches.
const IO_PATHS: [(&str, Reach); 8] = [
    ("std::fs", Reach::FileSystem),
    ("std::net", Reach::Network),
    ("std::process", Reach::Processes),
    ("std::env", Reach::Environment),
    ("reqwest", Reach::Network),
    ("ureq", Reach::Network),
    ("tokio::fs", Reach::FileSystem),
    ("tokio::net", Reach::Network),
];

/// Reached by tests in ways production code seldom uses.
const TEST_TOOL_PATHS: [(&str, Reach); 6] = [
    ("tempfile", Reach::FileSystem),
    ("assert_fs", Reach::FileSystem),
    ("std::os::unix::fs", Reach::FileSystem),
    ("std::os::unix::net", Reach::Network),
    ("tokio::process", Reach::Processes),
    ("assert_cmd", Reach::Processes),
];

/// Under an I/O path, but plain data: naming an exit status reaches nothing.
const INERT_PATH: &str = "std::process::ExitCode";

const IO_CALLS: [&str; 8] = [
    "read_to_string",
    "write",
    "create",
    "open",
    "remove_file",
    "var",
    "var_os",
    "connect",
];

/// Under those paths, but plain values: an address, a status, a mode, a path name.
static PLAIN_VALUES: LazyLock<Regex> = LazyLock::new(|| {
    fixed(concat!(
        r"^(std::(os::unix::)?net::(Ip|Ipv4|Ipv6|Socket)\w*Addr\w*",
        r"|std::process::(ExitCode|ExitStatus|Stdio|id)",
        r"|std::(fs|os::unix::fs)::Permissions\w*",
        r"|std::env::(temp_dir|join_paths|split_paths)",
        r"|(reqwest|ureq)::(\w+::)*(Url|StatusCode|Method|Header\w*|Request::new))\b",
    ))
});

static CLOCK: LazyLock<Regex> = LazyLock::new(|| {
    fixed(concat!(
        r"^(std|tokio|chrono|time|jiff)::(\w+::)*",
        r"(Instant|SystemTime|Utc|Local|OffsetDateTime|Timestamp|Zoned)::now\w*$",
    ))
});

static SLEEP: LazyLock<Regex> =
    LazyLock::new(|| fixed(r"^(std::thread::sleep\w*|tokio::time::(sleep\w*|interval\w*))$"));

static RANDOMNESS: LazyLock<Regex> = LazyLock::new(|| {
    fixed(concat!(
        r"^(rand::(\w+::)*(random\w*|rng|thread_rng|from_entropy|from_os_rng)",
        r"|(fastrand|getrandom)::.*",
        r"|uuid::Uuid::(new_v4|now_v\d)",
        r"|ulid::Ulid::new)$",
    ))
});

/// Does importing this path let a file reach outside the process?
pub fn is_io_import(path: &str) -> bool {
    path != INERT_PATH && IO_PATHS.iter().any(|(io, _)| path.contains(io))
}

/// Is this the name of a function that reaches outside the process?
pub fn is_io_call(name: &str) -> bool {
    IO_CALLS.contains(&name)
}

/// What calling this full path reaches.
pub fn reached_by_path(path: &str) -> Option<Reach> {
    let name = path.rsplit("::").next().unwrap_or(path);
    // A value, or the constructor of one: `VarError::NotUnicode(..)`.
    if name.starts_with(char::is_uppercase) || PLAIN_VALUES.is_match(path) {
        return None;
    }
    [
        (&CLOCK, Reach::Clock),
        (&SLEEP, Reach::Sleep),
        (&RANDOMNESS, Reach::Randomness),
    ]
    .into_iter()
    .find_map(|(pattern, reach)| pattern.is_match(path).then_some(reach))
    .or_else(|| {
        IO_PATHS
            .iter()
            .chain(&TEST_TOOL_PATHS)
            .find_map(|(root, reach)| {
                path.strip_prefix(root)
                    .is_some_and(|rest| rest.starts_with("::"))
                    .then_some(*reach)
            })
    })
}

#[cfg(test)]
mod tests {
    use super::{Reach, is_io_import, reached_by_path};

    #[test]
    fn a_path_reaches_what_its_module_does() {
        for (path, reach) in [
            ("std::fs::read", Reach::FileSystem),
            ("std::fs::File::open", Reach::FileSystem),
            ("tempfile::tempdir", Reach::FileSystem),
            ("std::net::TcpStream::connect", Reach::Network),
            ("reqwest::get", Reach::Network),
            ("std::process::Command::new", Reach::Processes),
            ("std::env::var", Reach::Environment),
            ("std::time::Instant::now", Reach::Clock),
            ("chrono::Utc::now", Reach::Clock),
            ("std::thread::sleep", Reach::Sleep),
            ("tokio::time::sleep_until", Reach::Sleep),
            ("rand::rngs::random_range", Reach::Randomness),
            ("fastrand::u8", Reach::Randomness),
            ("uuid::Uuid::new_v4", Reach::Randomness),
        ] {
            assert_eq!(reached_by_path(path), Some(reach), "{path}");
        }
    }

    #[test]
    fn plain_values_and_other_paths_reach_nothing() {
        for path in [
            "std::net::SocketAddr::from",
            "std::net::Ipv4Addr::new",
            "std::process::ExitCode::from",
            "std::process::id",
            "std::fs::Permissions::from_mode",
            "std::env::temp_dir",
            "std::env::VarError::NotUnicode",
            "reqwest::header::HeaderMap::new",
            "reqwest::Request::new",
            "std::fs",
            "std::fsx::read",
            "my::Instant::now",
            "read",
            "",
        ] {
            assert_eq!(reached_by_path(path), None, "{path}");
        }
    }

    #[test]
    fn an_exit_code_is_not_an_import_that_reaches_outside() {
        assert!(is_io_import("std::process::Command"));
        assert!(is_io_import("std::fs::*"));
        assert!(!is_io_import("std::process::ExitCode"));
        assert!(!is_io_import("std::io::Read"));
    }
}
