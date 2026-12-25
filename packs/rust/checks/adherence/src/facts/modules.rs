//! Which file each `mod name;` declaration loads, and which files are loaded
//! only for tests.
//!
//! The rules are the compiler's own (`rustc_expand::module`): a declaration
//! loads `name.rs` or `name/mod.rs` from the declaring file's module directory,
//! `#[path]` overrides that, and a surrounding `mod outer { ... }` adds a
//! directory.

use std::collections::{BTreeMap, BTreeSet};

use syn::ext::IdentExt;

use super::scope::is_test_gated;

/// Parsed files by `/`-separated path from the root.
pub type Files = BTreeMap<String, syn::File>;

/// What the module declarations say about the files.
#[derive(Default)]
pub struct Modules {
    /// The files that no production declaration reaches and a test one does.
    pub test_files: BTreeSet<String>,
    /// The file that the declaration at this file and line loads.
    pub loaded_by: BTreeMap<(String, usize), String>,
}

/// Where a file's `mod name;` declarations look, below the file's own directory.
/// `None` for a crate root, a `mod.rs`, and a file loaded through `#[path]`;
/// `Some("card")` for `card.rs`, whose modules live in `card/`.
type Below = Option<String>;

/// One `mod name;` and the file it loads.
struct Declaration {
    line: usize,
    file: String,
    below: Below,
    test_gated: bool,
}

/// Follow every declaration from the crate roots down.
///
/// A root is a file nothing declares. Roots under a crate's `tests/`, `benches/`
/// or `examples/` start in test scope and all others in production.
pub fn resolve(files: &Files, crate_directories: &BTreeSet<String>) -> Modules {
    let declared: BTreeSet<String> = files
        .iter()
        .flat_map(|(path, file)| {
            possible_belows(path)
                .into_iter()
                .flat_map(move |below| declarations(path, file, &below, files))
        })
        .map(|declaration| declaration.file)
        .collect();
    let (nested, roots): (Vec<&String>, Vec<&String>) =
        files.keys().partition(|path| declared.contains(*path));

    let mut walk = Walk {
        files,
        visited: BTreeSet::new(),
        loaded_by: BTreeMap::new(),
    };
    for root in roots {
        walk.start(root, crate_directories);
    }
    // Files that only declare each other, or that were mistaken for a module of
    // a file whose own place in the tree is unknown.
    for file in nested {
        if !walk.reached(file) {
            walk.start(file, crate_directories);
        }
    }
    walk.finish()
}

struct Walk<'a> {
    files: &'a Files,
    visited: BTreeSet<(String, Below, bool)>,
    loaded_by: BTreeMap<(String, usize), String>,
}

impl Walk<'_> {
    fn start(&mut self, root: &str, crate_directories: &BTreeSet<String>) {
        let in_test = is_outside_production(root, crate_directories);
        for below in possible_belows(root) {
            self.follow(root.to_string(), below, in_test);
        }
    }

    fn follow(&mut self, path: String, below: Below, in_test: bool) {
        let mut pending = vec![(path, below, in_test)];
        while let Some((path, below, in_test)) = pending.pop() {
            let file = &self.files[&path];
            let in_test = in_test || is_test_gated(&file.attrs);
            if !self.visited.insert((path.clone(), below.clone(), in_test)) {
                continue;
            }
            for declaration in declarations(&path, file, &below, self.files) {
                self.loaded_by
                    .entry((path.clone(), declaration.line))
                    .or_insert_with(|| declaration.file.clone());
                pending.push((
                    declaration.file,
                    declaration.below,
                    in_test || declaration.test_gated,
                ));
            }
        }
    }

    fn reached(&self, path: &str) -> bool {
        self.visited.iter().any(|(visited, _, _)| visited == path)
    }

    fn finish(self) -> Modules {
        let reached_in = |test: bool| -> BTreeSet<String> {
            self.visited
                .iter()
                .filter(|(_, _, in_test)| *in_test == test)
                .map(|(path, _, _)| path.clone())
                .collect()
        };
        Modules {
            test_files: &reached_in(true) - &reached_in(false),
            loaded_by: self.loaded_by,
        }
    }
}

/// Where a file that nothing declares may look for its modules. A crate root
/// looks beside itself, but a target with its own name (`src/bin/tool.rs`)
/// cannot be told from a module that a macro declares, so both are tried.
fn possible_belows(path: &str) -> Vec<Below> {
    let stem = path
        .rsplit('/')
        .next()
        .unwrap_or(path)
        .trim_end_matches(".rs");
    if matches!(stem, "lib" | "main" | "mod") {
        vec![None]
    } else {
        vec![None, Some(stem.to_string())]
    }
}

/// Is this path in a directory cargo builds only for tests, benchmarks or
/// examples?
fn is_outside_production(path: &str, crate_directories: &BTreeSet<String>) -> bool {
    let mut directory = parent(path);
    while !directory.is_empty() && !crate_directories.contains(directory) {
        directory = parent(directory);
    }
    let within = path[directory.len()..].trim_start_matches('/');
    ["tests/", "benches/", "examples/"]
        .iter()
        .any(|prefix| within.starts_with(prefix))
}

/// Every `mod name;` in one file that loads a known file.
fn declarations(path: &str, file: &syn::File, below: &Below, files: &Files) -> Vec<Declaration> {
    let mut found = Vec::new();
    let place = Place {
        directory: parent(path).to_string(),
        below: below.clone(),
        test_gated: false,
    };
    declarations_among(&file.items, &place, files, &mut found);
    found
}

/// The place a run of items sits in: the file itself or an inline module.
struct Place {
    directory: String,
    below: Below,
    test_gated: bool,
}

fn declarations_among(
    items: &[syn::Item],
    place: &Place,
    files: &Files,
    found: &mut Vec<Declaration>,
) {
    for item in items {
        let syn::Item::Mod(module) = item else {
            continue;
        };
        let name = module.ident.unraw().to_string();
        let explicit = path_attribute(&module.attrs).map(|path| join(&place.directory, &path));
        let module_directory = join(&place.directory, place.below.as_deref().unwrap_or(""));
        let test_gated = place.test_gated || is_test_gated(&module.attrs);

        if let Some((_, items)) = &module.content {
            let inner = Place {
                directory: explicit.unwrap_or_else(|| join(&module_directory, &name)),
                below: None,
                test_gated,
            };
            declarations_among(items, &inner, files, found);
            continue;
        }

        let candidates = match explicit {
            Some(file) => vec![(file, None)],
            None => vec![
                (
                    join(&module_directory, &format!("{name}.rs")),
                    Some(name.clone()),
                ),
                (join(&module_directory, &format!("{name}/mod.rs")), None),
            ],
        };
        if let Some((file, below)) = candidates
            .into_iter()
            .find(|(file, _)| files.contains_key(file))
        {
            found.push(Declaration {
                line: module.ident.span().start().line,
                file,
                below,
                test_gated,
            });
        }
    }
}

fn path_attribute(attrs: &[syn::Attribute]) -> Option<String> {
    attrs.iter().find_map(|attr| {
        let syn::Meta::NameValue(pair) = &attr.meta else {
            return None;
        };
        let syn::Expr::Lit(syn::ExprLit {
            lit: syn::Lit::Str(path),
            ..
        }) = &pair.value
        else {
            return None;
        };
        pair.path.is_ident("path").then(|| path.value())
    })
}

fn parent(path: &str) -> &str {
    path.rsplit_once('/').map_or("", |(directory, _)| directory)
}

/// `relative` seen from `directory`, with `.` and `..` worked out. A path that
/// climbs above the root keeps its `..` and so matches no known file.
fn join(directory: &str, relative: &str) -> String {
    let mut parts: Vec<&str> = Vec::new();
    for part in directory.split('/').chain(relative.split('/')) {
        match part {
            "" | "." => {}
            ".." if parts.last().is_some_and(|last| *last != "..") => {
                parts.pop();
            }
            part => parts.push(part),
        }
    }
    parts.join("/")
}

#[cfg(test)]
mod tests {
    use super::*;

    fn resolved(sources: &[(&str, &str)]) -> Modules {
        let files = sources
            .iter()
            .map(|(path, source)| ((*path).to_string(), syn::parse_file(source).unwrap()))
            .collect();
        let crates = ["", "member"].map(String::from).into_iter().collect();
        resolve(&files, &crates)
    }

    fn test_files(sources: &[(&str, &str)]) -> Vec<String> {
        resolved(sources).test_files.into_iter().collect()
    }

    #[test]
    fn a_test_module_in_its_own_file_is_test_scope_in_both_layouts() {
        assert_eq!(
            test_files(&[
                ("src/lib.rs", "mod card; mod zone;"),
                ("src/card.rs", "#[cfg(test)] mod tests;"),
                ("src/card/tests.rs", ""),
                ("src/zone/mod.rs", "#[cfg(test)] mod tests;"),
                ("src/zone/tests/mod.rs", ""),
            ]),
            ["src/card/tests.rs", "src/zone/tests/mod.rs"]
        );
    }

    #[test]
    fn test_scope_passes_to_everything_a_test_file_declares() {
        assert_eq!(
            test_files(&[
                ("src/lib.rs", "#[cfg(test)] mod support;"),
                ("src/support.rs", "mod fakes;"),
                ("src/support/fakes.rs", "mod clock;"),
                ("src/support/fakes/clock.rs", ""),
            ]),
            [
                "src/support.rs",
                "src/support/fakes.rs",
                "src/support/fakes/clock.rs"
            ]
        );
    }

    #[test]
    fn a_path_attribute_is_relative_to_the_declaring_file() {
        assert_eq!(
            test_files(&[
                ("src/lib.rs", "mod sync;"),
                (
                    "src/sync.rs",
                    "#[cfg(test)] #[path = \"sync/checks.rs\"] mod tests;"
                ),
                // Loaded through #[path], so its modules are beside it.
                ("src/sync/checks.rs", "mod builders;"),
                ("src/sync/builders.rs", ""),
            ]),
            ["src/sync/builders.rs", "src/sync/checks.rs"]
        );
    }

    #[test]
    fn inline_modules_add_a_directory() {
        assert_eq!(
            test_files(&[
                ("src/lib.rs", "mod outer;"),
                (
                    "src/outer.rs",
                    "#[cfg(test)] mod checks { mod deep; #[path = \"near.rs\"] mod other; }
                     #[cfg(test)] #[path = \"elsewhere\"] mod moved { mod far; }"
                ),
                ("src/outer/checks/deep.rs", ""),
                ("src/outer/checks/near.rs", ""),
                ("src/elsewhere/far.rs", ""),
            ]),
            [
                "src/elsewhere/far.rs",
                "src/outer/checks/deep.rs",
                "src/outer/checks/near.rs"
            ]
        );
    }

    #[test]
    fn a_file_also_reached_from_production_is_production() {
        // Through #[path] the same `mod inner;` loads the file beside it.
        assert_eq!(
            test_files(&[
                (
                    "src/lib.rs",
                    "mod shared; #[cfg(test)] #[path = \"shared.rs\"] mod again;"
                ),
                ("src/shared.rs", "mod inner;"),
                ("src/shared/inner.rs", ""),
                ("src/inner.rs", ""),
            ]),
            ["src/inner.rs"]
        );
    }

    #[test]
    fn a_module_compiled_outside_tests_is_production() {
        assert!(
            test_files(&[
                ("src/lib.rs", "#[cfg(not(test))] mod real;"),
                ("src/real.rs", ""),
            ])
            .is_empty()
        );
    }

    #[test]
    fn an_inner_attribute_puts_a_file_and_its_modules_in_test_scope() {
        assert_eq!(
            test_files(&[
                ("src/lib.rs", "mod helpers;"),
                ("src/helpers.rs", "#![cfg(test)] mod inner;"),
                ("src/helpers/inner.rs", ""),
            ]),
            ["src/helpers.rs", "src/helpers/inner.rs"]
        );
    }

    #[test]
    fn test_bench_and_example_targets_lend_their_scope_to_what_they_declare() {
        assert_eq!(
            test_files(&[
                ("member/src/lib.rs", ""),
                ("member/src/tests/mod.rs", ""),
                ("member/src/stand_in.rs", ""),
                (
                    "member/tests/wiring.rs",
                    "mod common; #[path = \"../src/stand_in.rs\"] mod stand_in;"
                ),
                ("member/tests/common/mod.rs", ""),
                ("member/benches/speed.rs", ""),
                ("member/examples/tour.rs", ""),
            ]),
            [
                "member/benches/speed.rs",
                "member/examples/tour.rs",
                "member/src/stand_in.rs",
                "member/tests/common/mod.rs",
                "member/tests/wiring.rs"
            ]
        );
    }

    #[test]
    fn a_file_nothing_declares_still_resolves_its_own_modules() {
        assert_eq!(
            test_files(&[
                ("src/lib.rs", "platform_modules! { unix }"),
                ("src/unix.rs", "#[cfg(test)] mod tests;"),
                ("src/unix/tests.rs", ""),
                ("src/bin/tool.rs", "#[cfg(test)] mod tool_tests;"),
                ("src/bin/tool_tests.rs", ""),
            ]),
            ["src/bin/tool_tests.rs", "src/unix/tests.rs"]
        );
    }

    #[test]
    fn declarations_name_the_file_they_load() {
        let modules = resolved(&[
            ("src/lib.rs", "\npub mod scan;\npub mod r#match;\nmod gone;"),
            ("src/scan/mod.rs", ""),
            ("src/match.rs", ""),
        ]);
        let loaded: Vec<(usize, &str)> = modules
            .loaded_by
            .iter()
            .map(|((_, line), file)| (*line, file.as_str()))
            .collect();
        assert_eq!(loaded, [(2, "src/scan/mod.rs"), (3, "src/match.rs")]);
    }

    #[test]
    fn files_that_load_each_other_do_not_loop() {
        assert!(
            test_files(&[
                ("src/a.rs", "#[path = \"b.rs\"] mod b;"),
                ("src/b.rs", "#[path = \"a.rs\"] mod a;"),
            ])
            .is_empty()
        );
    }
}
