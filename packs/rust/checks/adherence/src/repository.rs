//! The repository around a project, because its gates are often above its folder.
//!
//! The paths here go from the folder of the repository.

use std::path::{Path, PathBuf};

use crate::crates::is_code_of_others;
use crate::folder::{self, HERE};
use crate::refusal::Refusal;
use crate::tree::SourceTree;
use crate::verdict::Place;

/// The repository that a project is in. Without one, the folder of the project is all
/// there is.
pub struct Repository<'t> {
    /// Reads its files.
    pub tree: &'t dyn SourceTree,
    /// Its folder.
    pub root: PathBuf,
    /// The folder of the project in it. `.` when that is the repository.
    pub project: String,
    /// Is it one, with a `.git`?
    pub is_git: bool,
}

impl<'t> Repository<'t> {
    /// Find the repository that a project is in: the nearest folder with `.git`.
    ///
    /// A project in a folder such as `fixtures` is no part of the code around it, so the
    /// gates of that code are not its own.
    pub fn around(tree: &'t dyn SourceTree, workspace: &Path) -> Self {
        for root in workspace.ancestors() {
            let git = root.join(".git");
            // In a worktree and in a submodule it is a file.
            if tree.is_folder(&git) || matches!(tree.read(&git), Ok(Some(_))) {
                let inner = workspace.strip_prefix(root).ok().and_then(Path::to_str);
                if let Some(project) = inner {
                    return Self {
                        tree,
                        root: root.to_path_buf(),
                        project: folder::plain(project),
                        is_git: true,
                    };
                }
            }
            let parent = root.parent().and_then(Path::file_name);
            let parent = parent.and_then(|name| name.to_str()).unwrap_or_default();
            if is_code_of_others(parent) {
                break;
            }
        }
        Self {
            tree,
            root: workspace.to_path_buf(),
            project: HERE.to_string(),
            is_git: false,
        }
    }

    /// The text of a file, or `None` when it is not there.
    pub fn text(&self, path: &str) -> Result<Option<String>, Refusal> {
        let place = self.root.join(path);
        let text = self
            .tree
            .read(&place)
            .map_err(|fault| Refusal::Unreadable(place.display().to_string(), fault.to_string()))?;
        Ok(text.map(|text| String::from_utf8_lossy(&text).into_owned()))
    }

    /// The folders from its own down to that of the project.
    pub fn folders_down(&self) -> Vec<&str> {
        let mut folders: Vec<&str> = folder::with_parents(&self.project).collect();
        folders.reverse();
        folders
    }

    /// The nearest of these files, from the folder of the project up, with its text.
    pub fn nearest(&self, names: &[&str]) -> Result<Option<(String, String)>, Refusal> {
        self.nearest_to(&self.project, names)
    }

    /// The same, from another folder up.
    pub fn nearest_to(
        &self,
        folder: &str,
        names: &[&str],
    ) -> Result<Option<(String, String)>, Refusal> {
        for folder in folder::with_parents(folder) {
            for name in names {
                let path = folder::join(folder, name);
                if let Some(text) = self.text(&path)? {
                    return Ok(Some((path, text)));
                }
            }
        }
        Ok(None)
    }

    /// A line of a file, zero when it is not known.
    pub fn place(&self, path: &str, line: usize) -> Place {
        Place::in_repository(path, &self.project, line)
    }
}

#[cfg(test)]
mod tests {
    use std::path::Path;

    use super::Repository;
    use crate::testing::{Written, ROOT};

    fn around(git: &str, workspace: &str) -> (String, String, bool) {
        let tree = Written::new(&[(git, ""), ("a/fixtures/b/Cargo.toml", "")]);
        let found = Repository::around(&tree, &Path::new(ROOT).join(workspace));
        let root = found.root.to_str().unwrap().to_string();
        (root, found.project, found.is_git)
    }

    #[test]
    fn a_repository_is_the_nearest_folder_with_git() {
        for (git, root) in [
            (".git/HEAD", "/work"),
            (".git", "/work"),
            ("a/.git/HEAD", "/work/a"),
        ] {
            let project = if root == ROOT {
                "a/apps/cli"
            } else {
                "apps/cli"
            };
            assert_eq!(
                around(git, "a/apps/cli"),
                (root.to_string(), project.to_string(), true),
                "{git}"
            );
        }
    }

    #[test]
    fn without_one_the_project_stands_by_itself() {
        let alone = |path: &str| (format!("{ROOT}/{path}"), ".".to_string(), false);
        assert_eq!(around("b/.git/HEAD", "a/apps"), alone("a/apps"));
        assert_eq!(around(".git/HEAD", "a/fixtures/b"), alone("a/fixtures/b"));
    }

    #[test]
    fn a_file_is_looked_for_from_the_project_up() {
        let tree = Written::new(&[(".git/HEAD", ""), ("x.toml", "far"), ("a/x.toml", "near")]);
        let nearest = |project: &str| {
            let found = Repository::around(&tree, &Path::new(ROOT).join(project));
            found.nearest(&["x.toml"]).unwrap()
        };
        let near = ("a/x.toml".to_string(), "near".to_string());
        assert_eq!(nearest("a/b"), Some(near));
        assert_eq!(
            nearest("c"),
            Some(("x.toml".to_string(), "far".to_string()))
        );
    }
}
