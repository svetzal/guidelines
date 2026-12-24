//! Which functions of a library a caller outside the crate can reach.
//!
//! The public names are followed from the crate root down.

use std::collections::{BTreeMap, BTreeSet};

use crate::facts::{Home, Item, Kind, Visibility};
use crate::imports::without_generics;
use crate::module::Module;
use crate::scopes::{Reading, Scopes, Target};

/// A function or a method that a caller outside the crate can reach.
#[derive(Clone, Copy)]
pub struct PublicFunction<'w> {
    /// The file it is in.
    pub module: &'w Module,
    /// The function.
    pub item: &'w Item,
}

/// The public functions of the library that starts in the file `root`, in the order of
/// the files. What is marked `#[doc(hidden)]`, or is inside something that is, is not
/// among them.
pub fn public_functions<'w>(modules: &'w [Module], root: &'w Module) -> Vec<PublicFunction<'w>> {
    let library = Library {
        scopes: Scopes::declared_from(modules, root, Reading::Shipped),
    };
    let reached = library.reached();
    let mut found = library.free_functions(&reached);
    found.extend(library.methods(&reached));
    // A file that two declarations load is there twice.
    let found: BTreeMap<(&str, usize), PublicFunction<'w>> = found
        .into_iter()
        .map(|(file, item)| {
            let function = PublicFunction {
                module: file,
                item: &file.facts.items[item],
            };
            ((file.path.as_str(), item), function)
        })
        .collect();
    found.into_values().collect()
}

/// A module that a caller outside the crate can reach: a file, or an inline module in one.
#[derive(Clone, Copy)]
pub struct PublicModule<'w> {
    /// The file it is in.
    pub module: &'w Module,
    /// What its own items are directly inside of.
    pub home: Home,
}

/// The public modules of the library that starts in the file `root`, itself among them.
pub fn public_modules<'w>(modules: &'w [Module], root: &'w Module) -> Vec<PublicModule<'w>> {
    let library = Library {
        scopes: Scopes::declared_from(modules, root, Reading::Shipped),
    };
    let scopes = library.reached().into_iter().filter_map(|at| match at {
        Target::Scope(at) => Some(&library.scopes.all[at]),
        Target::Item { .. } => None,
    });
    scopes
        .map(|scope| PublicModule {
            module: scope.file,
            home: scope.home,
        })
        .collect()
}

/// The names of one library that ship.
struct Library<'w> {
    scopes: Scopes<'w>,
}

impl<'w> Library<'w> {
    /// The items that a public name leads to from the crate root.
    fn reached(&self) -> BTreeSet<Target> {
        let mut found = BTreeSet::new();
        let mut waiting = vec![Target::Scope(0)];
        while let Some(target) = waiting.pop() {
            if self.is_hidden(target) || !found.insert(target) {
                continue;
            }
            if let Target::Scope(at) = target {
                let names = self.scopes.all[at].names().into_iter();
                let bindings = names.flat_map(|name| self.scopes.look_up(at, name));
                waiting.extend(
                    bindings
                        .filter(|binding| binding.is_public)
                        .map(|binding| binding.target),
                );
            }
        }
        found
    }

    fn is_hidden(&self, target: Target) -> bool {
        match target {
            Target::Scope(at) => self.scopes.all[at].hidden,
            Target::Item { scope, item } => {
                let scope = &self.scopes.all[scope];
                scope.hidden || scope.file.facts.items[item].hidden
            }
        }
    }

    fn free_functions(&self, reached: &BTreeSet<Target>) -> Vec<(&'w Module, usize)> {
        reached
            .iter()
            .filter(|target| self.scopes.is_function(**target))
            .filter_map(|target| match target {
                Target::Item { scope, item } => Some((self.scopes.all[*scope].file, *item)),
                Target::Scope(_) => None,
            })
            .collect()
    }

    /// The public methods of the types among these. The `impl` can be in any module.
    fn methods(&self, reached: &BTreeSet<Target>) -> Vec<(&'w Module, usize)> {
        let mut found = Vec::new();
        for (at, scope) in self.scopes.all.iter().enumerate() {
            if scope.hidden {
                continue;
            }
            for (block, item) in scope
                .items(Reading::Shipped)
                .into_iter()
                .filter(|(_, item)| !item.hidden)
            {
                let Kind::Impl { of: None, target } = &item.kind else {
                    continue;
                };
                let path = without_generics(&target.replace(' ', ""));
                let mut types = self.scopes.find(at, &path).into_iter();
                if !types.any(|binding| reached.contains(&binding.target)) {
                    continue;
                }
                let methods = scope.file.facts.items.iter().enumerate();
                let methods = methods.filter(|(_, method)| {
                    method.home == Home::Item(block)
                        && matches!(method.kind, Kind::Function { .. })
                        && method.visibility == Visibility::Public
                        && !method.hidden
                        && !scope.file.has_in_tests(method)
                });
                found.extend(methods.map(|(place, _)| (scope.file, place)));
            }
        }
        found
    }
}

#[cfg(test)]
mod tests {
    use super::public_functions;
    use crate::testing::krate;

    fn found(files: &[(&str, &str)]) -> Vec<String> {
        let workspace = krate(files);
        let modules = &workspace.modules;
        let root = modules.iter().find(|module| module.path == "src/lib.rs");
        public_functions(modules, root.unwrap())
            .iter()
            .map(|function| function.item.path.clone())
            .collect()
    }

    fn in_root(source: &str) -> Vec<String> {
        found(&[("src/lib.rs", source)])
    }

    #[test]
    fn a_function_in_a_chain_of_public_modules_is_reached() {
        let files = [
            ("src/lib.rs", "pub fn a() {} pub mod outer;"),
            ("src/outer.rs", "pub mod inner { pub fn b() {} }"),
        ];
        assert_eq!(found(&files), ["a", "inner::b"]);
    }

    #[test]
    fn a_function_without_a_plain_pub_is_not_reached() {
        let source = "fn a() {} pub(crate) fn b() {} pub(super) fn c() {}";
        assert_eq!(in_root(source), [""; 0]);
    }

    #[test]
    fn a_private_module_that_nothing_exports_is_not_reached() {
        for source in [
            "mod inner { pub fn a() {} }",
            "pub(crate) mod inner { pub fn a() {} }",
            "mod outer { pub mod inner { pub fn a() {} } }",
            "mod inner { pub fn a() {} } use inner::a;",
            "mod inner { pub fn a() {} } pub(crate) use inner::*;",
        ] {
            assert_eq!(in_root(source), [""; 0], "{source}");
        }
    }

    #[test]
    fn every_form_of_export_reaches_a_function() {
        for export in [
            "pub use inner::a;",
            "pub use inner::a as b;",
            "pub use inner::*;",
            "pub use inner::{a, other};",
            "pub use self::inner::a;",
            "pub use crate::inner::{self as shown, a};",
            "pub mod shown { pub use super::inner::a; }",
            "pub mod shown { pub use crate::inner::*; }",
        ] {
            let source = format!("mod inner {{ pub fn a() {{}} }} {export}");
            assert_eq!(in_root(&source), ["inner::a"], "{export}");
        }
    }

    #[test]
    fn an_export_reaches_only_what_it_names() {
        let source = "mod inner { pub fn a() {} pub fn b() {} fn c() {} }";
        assert_eq!(
            in_root(&format!("{source} pub use inner::a;")),
            ["inner::a"]
        );
        assert_eq!(
            in_root(&format!("{source} pub use inner::*;")),
            ["inner::a", "inner::b"]
        );
    }

    #[test]
    fn an_exported_module_offers_what_is_in_it() {
        let source = "mod outer { pub mod inner { pub fn a() {} } } pub use outer::inner;";
        assert_eq!(in_root(source), ["outer::inner::a"]);
        let source = format!("{} as shown;", source.trim_end_matches(';'));
        assert_eq!(in_root(&source), ["outer::inner::a"]);
    }

    #[test]
    fn a_chain_of_exports_crosses_private_modules() {
        let files = [
            ("src/lib.rs", "mod one;\nmod two; pub use one::*;"),
            (
                "src/one.rs",
                "mod deep; pub use super::two::b; pub use deep::*;",
            ),
            ("src/one/deep.rs", "pub fn a() {}"),
            (
                "src/two.rs",
                "pub use three::c as b; mod three { pub fn c() {} }",
            ),
        ];
        assert_eq!(found(&files), ["a", "three::c"]);
        let through_a_private_name = [
            ("src/lib.rs", "mod one;\nmod two; pub use one::*;"),
            ("src/one.rs", "use super::two::b;"),
            ("src/two.rs", "pub fn b() {}"),
        ];
        assert_eq!(found(&through_a_private_name), [""; 0]);
    }

    #[test]
    fn exports_that_lead_to_each_other_come_to_an_end() {
        let source = "pub mod a { pub use super::b::*; pub fn f() {} }
                      pub mod b { pub use super::a::*; pub fn g() {} }";
        assert_eq!(in_root(source), ["a::f", "b::g"]);
    }

    #[test]
    fn a_name_of_the_module_itself_comes_before_one_from_a_glob() {
        let inner = "mod inner { pub fn a() {} } pub use inner::*;";
        assert_eq!(in_root(&format!("{inner} fn a() {{}}")), [""; 0]);
        assert_eq!(in_root(&format!("{inner} use other::a;")), [""; 0]);
        assert_eq!(in_root(&format!("{inner} struct a;")), ["inner::a"]);
    }

    #[test]
    fn a_path_into_another_crate_reaches_nothing_here() {
        let source = "mod log { pub fn a() {} } pub use ::log::a; pub use other::*;";
        assert_eq!(in_root(source), [""; 0]);
    }

    #[test]
    fn a_method_is_reached_where_its_type_is() {
        let files = [
            ("src/lib.rs", "mod card;\nmod rules; pub use card::Card;"),
            ("src/card.rs", "pub struct Card<T>(T); pub struct Kept;"),
            (
                "src/rules.rs",
                "use crate::card::Card as Face;
                 impl<T: Into<Vec<u8>>> Face<T> { pub fn a(&self) {} fn b(&self) {} }
                 impl super::card::Card<u8> { pub fn c() {} pub(crate) fn d() {} }
                 impl crate::card::Kept { pub fn e() {} }",
            ),
        ];
        assert_eq!(
            found(&files),
            ["impl Face < T >::a", "impl super :: card :: Card < u8 >::c"]
        );
    }

    #[test]
    fn the_functions_of_a_trait_are_not_counted() {
        let source = "pub trait Port { fn a() {} } pub enum E {} impl Port for E { fn a() {} }
                      impl E { pub fn b() {} }";
        assert_eq!(in_root(source), ["impl E::b"]);
    }

    #[test]
    fn what_is_hidden_is_left_out() {
        for source in [
            "#[doc(hidden)] pub fn a() {}",
            "#[doc(hidden)] pub mod inner { pub mod deep { pub fn a() {} } }",
            "pub mod inner { #![doc(hidden)] pub fn a() {} }",
            "#[doc(hidden)] mod inner { pub fn a() {} } pub use inner::a;",
            "mod inner { pub fn a() {} } #[doc(hidden)] pub use inner::a;",
            "#[doc(hidden)] pub struct S; impl S { pub fn a() {} }",
            "pub struct S; #[doc(hidden)] impl S { pub fn a() {} }",
            "pub struct S; impl S { #[doc(hidden)] pub fn a() {} }",
            "pub struct S; #[doc(hidden)] mod inner { impl super::S { pub fn a() {} } }",
        ] {
            assert_eq!(in_root(source), [""; 0], "{source}");
        }
        let files = [
            ("src/lib.rs", "pub mod inner;"),
            ("src/inner.rs", "#![doc(hidden)] pub fn a() {}"),
        ];
        assert_eq!(found(&files), [""; 0]);
    }

    #[test]
    fn test_code_is_left_out() {
        for source in [
            "#[cfg(test)] pub fn a() {}",
            "#[cfg(feature = \"test-support\")] pub mod inner { pub fn a() {} }",
            "mod inner { pub fn a() {} } #[cfg(test)] pub use inner::a;",
            "pub struct S; #[cfg(test)] impl S { pub fn a() {} }",
        ] {
            assert_eq!(in_root(source), [""; 0], "{source}");
        }
    }

    #[test]
    fn what_is_inside_a_block_of_code_is_left_out() {
        let source = "pub struct S;
                      fn f() { pub fn a() {} impl S { pub fn b() {} } }
                      const _: () = { pub fn c() {} };";
        assert_eq!(in_root(source), [""; 0]);
    }

    #[test]
    fn a_file_that_two_modules_load_counts_once() {
        let files = [
            (
                "src/lib.rs",
                "#[path = \"both.rs\"] pub mod a;\n#[path = \"both.rs\"] pub mod b;",
            ),
            ("src/both.rs", "pub fn f() {}"),
        ];
        assert_eq!(found(&files), ["f"]);
    }

    #[test]
    fn a_file_that_the_library_does_not_load_is_left_out() {
        let files = [
            ("src/lib.rs", ""),
            ("src/main.rs", "pub mod tool; pub fn a() {}"),
            ("src/tool.rs", "pub fn b() {}"),
        ];
        assert_eq!(found(&files), [""; 0]);
    }
}
