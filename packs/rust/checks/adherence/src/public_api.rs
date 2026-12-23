//! Which functions of a library a caller outside the crate can reach.
//!
//! The names of every module are worked out first, with what each `use` brings in. Then
//! the public names are followed from the crate root down. A name that the source does
//! not settle, such as one that a macro makes, leads nowhere.

use std::collections::{BTreeMap, BTreeSet};

use crate::facts::{Home, Item, Kind, Use, Visibility};
use crate::imports::without_generics;
use crate::module::Module;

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
    let mut library = Library::declared_from(modules, root);
    library.import();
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

/// Every module of one library. The crate root is the first.
struct Library<'w> {
    scopes: Vec<Scope<'w>>,
}

/// One module: a whole file, or an inline module in one.
struct Scope<'w> {
    file: &'w Module,
    home: Home,
    parent: Option<usize>,
    /// Is it, or a module around it, marked `#[doc(hidden)]`?
    hidden: bool,
    /// What it defines, and what it imports by name.
    named: Bindings<'w>,
    /// What its glob imports bring in.
    globbed: Bindings<'w>,
    /// The names of imports that lead to nothing here, as those from another crate do.
    /// Such a name still comes before the same one from a glob.
    unknown: BTreeSet<&'w str>,
}

type Bindings<'w> = BTreeMap<&'w str, BTreeSet<Binding>>;

/// What a name stands for in one module.
#[derive(Clone, Copy, PartialEq, Eq, PartialOrd, Ord)]
struct Binding {
    target: Target,
    is_public: bool,
}

#[derive(Clone, Copy, PartialEq, Eq, PartialOrd, Ord)]
enum Target {
    /// A module, by its place in [`Library::scopes`].
    Scope(usize),
    /// An item of a module, by the places of both.
    Item { scope: usize, item: usize },
}

impl<'w> Library<'w> {
    /// Follow the module declarations from the crate root, and name what each module
    /// defines.
    fn declared_from(modules: &'w [Module], root: &'w Module) -> Self {
        let files: BTreeMap<&str, &Module> = modules
            .iter()
            .map(|module| (module.path.as_str(), module))
            .collect();
        let mut library = Self {
            scopes: vec![Scope::new(root, Home::File, None, root.facts.hidden)],
        };
        let mut next = 0;
        while next < library.scopes.len() {
            library.define(next, &files);
            next += 1;
        }
        library
    }

    fn define(&mut self, at: usize, files: &BTreeMap<&str, &'w Module>) {
        let (file, hidden) = (self.scopes[at].file, self.scopes[at].hidden);
        for (place, item) in self.scopes[at].items() {
            let target = match &item.kind {
                Kind::Module { file: loaded } => {
                    let inner = match loaded {
                        None => {
                            Scope::new(file, Home::Item(place), Some(at), hidden || item.hidden)
                        }
                        Some(path) => {
                            let Some(loaded) = files.get(path.as_str()) else {
                                continue;
                            };
                            if self.is_inside(at, loaded) {
                                continue;
                            }
                            let hidden = hidden || item.hidden || loaded.facts.hidden;
                            Scope::new(loaded, Home::File, Some(at), hidden)
                        }
                    };
                    self.scopes.push(inner);
                    Target::Scope(self.scopes.len() - 1)
                }
                Kind::Function { .. } | Kind::Struct | Kind::Enum | Kind::Trait => Target::Item {
                    scope: at,
                    item: place,
                },
                Kind::TraitFunction { .. } | Kind::Impl { .. } => continue,
            };
            let is_public = item.visibility == Visibility::Public;
            let binding = Binding { target, is_public };
            let named = &mut self.scopes[at].named;
            named.entry(&item.name).or_default().insert(binding);
        }
    }

    /// Is this module in that file, or declared from it? Files can declare each other.
    fn is_inside(&self, at: usize, file: &Module) -> bool {
        std::iter::successors(Some(at), |at| self.scopes[*at].parent)
            .any(|at| self.scopes[at].file.path == file.path)
    }

    /// Bring in what each `use` names, until nothing new comes in. One `use` can lead to
    /// what another brings in.
    fn import(&mut self) {
        for scope in &mut self.scopes {
            let named = scope.imports().filter(|import| import.name != "*");
            scope.unknown = named.map(|import| import.name.as_str()).collect();
        }
        let mut is_new = true;
        while is_new {
            is_new = false;
            for at in 0..self.scopes.len() {
                let imports: Vec<&Use> = self.scopes[at].imports().collect();
                for import in imports {
                    is_new |= self.bring_in(at, import);
                }
            }
        }
    }

    fn bring_in(&mut self, at: usize, import: &'w Use) -> bool {
        if import.from_outside {
            return false;
        }
        let offers = import.visibility == Visibility::Public && !import.hidden;
        let brought = |found: Binding| Binding {
            is_public: found.is_public && offers,
            ..found
        };
        let mut is_new = false;
        if import.name == "*" {
            let Some(path) = import.path.strip_suffix("::*") else {
                return false;
            };
            for inner in self.find(at, path).into_iter().filter_map(Binding::scope) {
                for name in self.scopes[inner].names() {
                    for found in self.look_up(inner, name) {
                        let known = self.scopes[at].globbed.entry(name).or_default();
                        is_new |= known.insert(brought(found));
                    }
                }
            }
        } else {
            for found in self.find(at, &import.path) {
                let scope = &mut self.scopes[at];
                scope.unknown.remove(import.name.as_str());
                let known = scope.named.entry(&import.name).or_default();
                is_new |= known.insert(brought(found));
            }
        }
        is_new
    }

    /// What a path stands for in a module.
    fn find(&self, at: usize, path: &str) -> Vec<Binding> {
        let mut here = Some(at);
        let mut segments = path.split("::").peekable();
        while let Some(word) = segments.next_if(|word| matches!(*word, "crate" | "self" | "super"))
        {
            here = match word {
                "crate" => Some(0),
                "super" => here.and_then(|at| self.scopes[at].parent),
                _ => here,
            };
        }
        // Who can use a path from here is for the compiler to say.
        let start = here.map(|at| Binding {
            target: Target::Scope(at),
            is_public: true,
        });
        segments.fold(Vec::from_iter(start), |found, name| {
            let scopes = found.into_iter().filter_map(Binding::scope);
            scopes.flat_map(|at| self.look_up(at, name)).collect()
        })
    }

    /// What a name stands for in a module. A name that the module defines or imports by
    /// name comes before the same one from a glob.
    fn look_up(&self, at: usize, name: &str) -> Vec<Binding> {
        let scope = &self.scopes[at];
        let named = scope.named.get(name).into_iter().flatten().copied();
        let named: Vec<Binding> = named.collect();
        if scope.unknown.contains(name) {
            return named;
        }
        let is_function = |binding: &Binding| self.is_function(binding.target);
        let globbed = scope.globbed.get(name).into_iter().flatten().copied();
        // A function and a type can have the same name.
        let globbed = globbed.filter(|found| {
            !named
                .iter()
                .any(|known| is_function(known) == is_function(found))
        });
        let globbed: Vec<Binding> = globbed.collect();
        [named, globbed].concat()
    }

    fn is_function(&self, target: Target) -> bool {
        match target {
            Target::Scope(_) => false,
            Target::Item { scope, item } => matches!(
                self.scopes[scope].file.facts.items[item].kind,
                Kind::Function { .. }
            ),
        }
    }

    /// The items that a public name leads to from the crate root.
    fn reached(&self) -> BTreeSet<Target> {
        let mut found = BTreeSet::new();
        let mut waiting = vec![Target::Scope(0)];
        while let Some(target) = waiting.pop() {
            if self.is_hidden(target) || !found.insert(target) {
                continue;
            }
            if let Target::Scope(at) = target {
                let names = self.scopes[at].names().into_iter();
                let bindings = names.flat_map(|name| self.look_up(at, name));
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
            Target::Scope(at) => self.scopes[at].hidden,
            Target::Item { scope, item } => {
                let scope = &self.scopes[scope];
                scope.hidden || scope.file.facts.items[item].hidden
            }
        }
    }

    fn free_functions(&self, reached: &BTreeSet<Target>) -> Vec<(&'w Module, usize)> {
        reached
            .iter()
            .filter(|target| self.is_function(**target))
            .filter_map(|target| match target {
                Target::Item { scope, item } => Some((self.scopes[*scope].file, *item)),
                Target::Scope(_) => None,
            })
            .collect()
    }

    /// The public methods of the types among these. The `impl` can be in any module.
    fn methods(&self, reached: &BTreeSet<Target>) -> Vec<(&'w Module, usize)> {
        let mut found = Vec::new();
        for (at, scope) in self.scopes.iter().enumerate() {
            if scope.hidden {
                continue;
            }
            for (block, item) in scope.items().into_iter().filter(|(_, item)| !item.hidden) {
                let Kind::Impl { of: None, target } = &item.kind else {
                    continue;
                };
                let path = without_generics(&target.replace(' ', ""));
                let mut types = self.find(at, &path).into_iter();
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

impl<'w> Scope<'w> {
    fn new(file: &'w Module, home: Home, parent: Option<usize>, hidden: bool) -> Self {
        Self {
            file,
            home,
            parent,
            hidden,
            named: BTreeMap::new(),
            globbed: BTreeMap::new(),
            unknown: BTreeSet::new(),
        }
    }

    /// The items directly in it that ship, each with its place in the file.
    fn items(&self) -> Vec<(usize, &'w Item)> {
        let items = self.file.facts.items.iter().enumerate();
        items
            .filter(|(_, item)| item.home == self.home && !self.file.has_in_tests(item))
            .collect()
    }

    /// The imports directly in it that ship.
    fn imports(&self) -> impl Iterator<Item = &'w Use> {
        let home = self.home;
        let uses = self.file.facts.uses.iter();
        uses.filter(move |import| import.home == home && !import.in_test_scope)
    }

    fn names(&self) -> BTreeSet<&'w str> {
        self.named
            .keys()
            .chain(self.globbed.keys())
            .copied()
            .collect()
    }
}

impl Binding {
    fn scope(self) -> Option<usize> {
        match self.target {
            Target::Scope(at) => Some(at),
            Target::Item { .. } => None,
        }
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
