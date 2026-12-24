//! Folders as text: `/`-separated from the workspace, and `.` for the workspace
//! itself.

/// The workspace itself.
pub const HERE: &str = ".";

/// The parts of a path, without the ones that lead nowhere. A `..` stays.
pub fn parts(path: &str) -> impl Iterator<Item = &str> {
    path.split('/')
        .filter(|part| !part.is_empty() && *part != ".")
}

/// The path in its plainest form: `a/b` for `./a//b/`.
pub fn plain(path: &str) -> String {
    let parts: Vec<&str> = parts(path).collect();
    if parts.is_empty() {
        HERE.to_string()
    } else {
        parts.join("/")
    }
}

/// `name` in this folder.
pub fn join(folder: &str, name: &str) -> String {
    if folder == HERE {
        name.to_string()
    } else {
        format!("{folder}/{name}")
    }
}

/// The path as seen from a folder that it is in, or `None` when it is not in it.
pub fn within<'p>(path: &'p str, folder: &str) -> Option<&'p str> {
    if folder == HERE {
        return Some(path);
    }
    path.strip_prefix(folder)?.strip_prefix('/')
}

/// The folder that a relative path leads to from another one. `None` when it leaves the
/// workspace.
pub fn resolve(from: &str, path: &str) -> Option<String> {
    if path.starts_with('/') {
        return None;
    }
    let mut found: Vec<&str> = parts(from).collect();
    for part in parts(path) {
        if part == ".." {
            found.pop()?;
        } else {
            found.push(part);
        }
    }
    Some(plain(&found.join("/")))
}

/// How many folders deep a folder is.
pub fn depth(folder: &str) -> usize {
    parts(folder).count()
}

/// The folder, and each one around it up to the workspace.
pub fn with_parents(folder: &str) -> impl Iterator<Item = &str> {
    let inner = folder
        .rmatch_indices('/')
        .map(|(end, _)| &folder[..end])
        .chain((folder != HERE).then_some(HERE));
    std::iter::once(folder).chain(inner)
}

#[cfg(test)]
mod tests {
    use super::{depth, plain, resolve, with_parents, within};

    #[test]
    fn a_path_has_one_plain_form() {
        for (path, form) in [("./a//b/", "a/b"), ("", "."), ("./", "."), ("../a", "../a")] {
            assert_eq!(plain(path), form, "{path}");
        }
    }

    #[test]
    fn a_path_is_within_a_whole_folder_name_only() {
        assert_eq!(within("a/b.rs", "."), Some("a/b.rs"));
        assert_eq!(within("a/b/c.rs", "a/b"), Some("c.rs"));
        assert_eq!(within("ab/c.rs", "a"), None);
        assert_eq!(within("a", "a"), None);
    }

    #[test]
    fn a_relative_path_is_followed_inside_the_workspace_only() {
        assert_eq!(resolve("a/b", "../c").as_deref(), Some("a/c"));
        assert_eq!(resolve("a", "..").as_deref(), Some("."));
        assert_eq!(resolve(".", "../c"), None);
        assert_eq!(resolve("a", "/c"), None);
    }

    #[test]
    fn parents_end_at_the_workspace() {
        assert_eq!(
            Vec::from_iter(with_parents("a/b/c")),
            ["a/b/c", "a/b", "a", "."]
        );
        assert_eq!(Vec::from_iter(with_parents(".")), ["."]);
        assert_eq!((depth("."), depth("a/b")), (0, 2));
    }
}
