//! One run of a validator, as the README of `checks/` specifies it.

use std::ffi::OsString;
use std::path::{Path, PathBuf};

use crate::checks;
use crate::config::Config;
use crate::json;
use crate::refusal::Refusal;
use crate::tree::SourceTree;

/// What the program is asked.
#[derive(Debug, PartialEq, Eq)]
pub struct Request {
    /// The key of the intent.
    pub intent: String,
    /// The folder of the project.
    pub workspace: PathBuf,
    /// The file with the settings for the intent.
    pub config: Option<PathBuf>,
}

impl Request {
    /// Read the arguments: the intent, which the entry point gives, and the options of
    /// the protocol.
    pub fn parse(arguments: impl IntoIterator<Item = OsString>) -> Result<Self, Refusal> {
        let mut arguments = arguments.into_iter();
        let Some(intent) = arguments.next().and_then(|key| key.into_string().ok()) else {
            return Err(Refusal::Usage("This program needs an intent.".to_string()));
        };
        let (mut workspace, mut config) = (None, None);
        while let Some(argument) = arguments.next() {
            let word = argument.to_string_lossy().into_owned();
            let (name, value) = match word.split_once('=') {
                Some((name, value)) => (name, Some(OsString::from(value))),
                None => (word.as_str(), None),
            };
            let option = match name {
                "--workspace" => &mut workspace,
                "--config" => &mut config,
                _ => {
                    let fault = format!("This check does not know what {word} is.");
                    return Err(Refusal::Usage(fault));
                }
            };
            let Some(value) = value.or_else(|| arguments.next()) else {
                return Err(Refusal::Usage(format!(
                    "This check needs a path after {name}."
                )));
            };
            *option = Some(PathBuf::from(value));
        }
        let Some(workspace) = workspace else {
            let fault = "This check needs a --workspace.".to_string();
            return Err(Refusal::Usage(fault));
        };
        Ok(Self {
            intent,
            workspace,
            config,
        })
    }

    /// Run the check, and give the document to print.
    pub fn answer(&self, tree: &dyn SourceTree) -> Result<Vec<u8>, Refusal> {
        if !tree.is_folder(&self.workspace) {
            let path = self.workspace.display().to_string();
            return Err(Refusal::NoWorkspace(path));
        }
        let config = match &self.config {
            Some(path) => settings(tree, path)?,
            None => Config::default(),
        };
        let verdict = checks::judge(&self.intent, tree, &self.workspace, &config)?;
        json::document(&verdict.into_json()).map_err(|fault| Refusal::Unwritable(fault.to_string()))
    }
}

fn settings(tree: &dyn SourceTree, path: &Path) -> Result<Config, Refusal> {
    let refused = |fault: String| Refusal::Config(path.display().to_string(), fault);
    let text = tree
        .read(path)
        .map_err(|fault| refused(format!("cannot be read: {fault}")))?
        .ok_or_else(|| refused("cannot be read: there is no such file".to_string()))?;
    Config::parse(&text).map_err(refused)
}

#[cfg(test)]
mod tests {
    use std::ffi::OsString;
    use std::path::PathBuf;

    use super::Request;
    use crate::refusal::Refusal;
    use crate::testing::Written;

    const INTENT: &str = "craftsperson/test-observable-behavior";

    fn parse(arguments: &[&str]) -> Result<Request, Refusal> {
        let intent = [INTENT].iter();
        Request::parse(intent.chain(arguments).map(OsString::from))
    }

    #[test]
    fn options_are_read_in_both_forms() {
        let request = Request {
            intent: INTENT.to_string(),
            workspace: PathBuf::from("a b"),
            config: Some(PathBuf::from("c.json")),
        };
        assert_eq!(
            parse(&["--workspace", "a b", "--config", "c.json"]).as_ref(),
            Ok(&request)
        );
        assert_eq!(
            parse(&["--config=c.json", "--workspace=a b"]).as_ref(),
            Ok(&request)
        );
    }

    #[test]
    fn arguments_that_do_not_fit_the_protocol_are_named() {
        for (arguments, fault) in [
            (&[][..], "This check needs a --workspace."),
            (
                &["--workspace"],
                "This check needs a path after --workspace.",
            ),
            (&["--root", "a"], "This check does not know what --root is."),
        ] {
            let refusal = parse(arguments).unwrap_err();
            assert_eq!(refusal, Refusal::Usage(fault.to_string()));
        }
    }

    fn answer(arguments: &[&str]) -> Result<String, Refusal> {
        let tree = Written::new(&[
            ("project/Cargo.toml", "[package]\nname = \"p\""),
            ("list.json", "[]"),
            ("empty.json", "{}"),
        ]);
        let document = parse(arguments)?.answer(&tree)?;
        Ok(String::from_utf8(document).unwrap())
    }

    #[test]
    fn a_verdict_is_one_line_of_json() {
        let given = [
            "--workspace",
            "/work/project",
            "--config",
            "/work/empty.json",
        ];
        assert_eq!(
            answer(&given).as_deref(),
            Ok(
                "{\"applicable\": false, \"evidence\": [\"no tests, so there is nothing they \
                could assert\"], \"followed\": false, \"locations\": [], \"signals\": \
                {\"tests\": 0}}"
            )
        );
    }

    #[test]
    fn a_folder_or_a_config_that_cannot_be_used_is_refused() {
        assert_eq!(
            answer(&["--workspace", "/work/gone"]),
            Err(Refusal::NoWorkspace("/work/gone".to_string()))
        );
        for (file, fault) in [
            ("/work/gone.json", "cannot be read: there is no such file"),
            ("/work/list.json", "must hold a JSON object"),
        ] {
            assert_eq!(
                answer(&["--workspace", "/work/project", "--config", file]),
                Err(Refusal::Config(file.to_string(), fault.to_string()))
            );
        }
    }
}
