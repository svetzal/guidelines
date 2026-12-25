//! Which helper in the test code a call goes to.
//!
//! A call is followed only where the source says which function it is. A free function is
//! looked up as the compiler does it, and a method through the type of its receiver. That
//! type is known when the test code defines it, and the value comes from a literal, a
//! parameter, or a function that says what it returns. Everything else leads nowhere.

use std::collections::HashMap;

use crate::facts::{Call, Home, Item, Kind, Origin};
use crate::functions::{Function, enclosing_path};
use crate::imports::without_generics;
use crate::module::Module;
use crate::scopes::{Reading, Scopes, Target};

/// The functions of one test target, and what leads from one to another.
pub struct Helpers<'w, 'f> {
    scopes: Scopes<'w>,
    /// The functions in the files of the target. The rest of this names one by its place.
    pub functions: Vec<&'f Function<'w>>,
    by_item: HashMap<*const Item, usize>,
    /// For each function, the module it is in.
    homes: Vec<usize>,
    /// For each method, the type it is for.
    own_types: Vec<Option<Target>>,
    methods: HashMap<(Target, &'w str), Vec<usize>>,
    /// For each function, the names that it gives to values.
    locals: Vec<Vec<Named<'w>>>,
}

/// A name for a value.
struct Named<'w> {
    /// Its place in the locals of the file.
    at: usize,
    name: &'w str,
    origin: &'w Origin,
    /// Its type, when that is one the test code defines.
    of: Option<Target>,
}

impl<'w, 'f> Helpers<'w, 'f> {
    /// Those of the target that starts in the file `root`, among the functions in test
    /// code.
    pub fn of(modules: &'w [Module], root: &'w Module, functions: &'f [Function<'w>]) -> Self {
        let mut helpers = Self {
            scopes: Scopes::declared_from(modules, root, Reading::Everything),
            functions: Vec::new(),
            by_item: HashMap::new(),
            homes: Vec::new(),
            own_types: Vec::new(),
            methods: HashMap::new(),
            locals: Vec::new(),
        };
        for function in functions {
            let Some(home) = helpers.module_of(function) else {
                continue;
            };
            let place = helpers.functions.len();
            helpers.by_item.insert(function.item, place);
            helpers.functions.push(function);
            helpers.homes.push(home);
            let implemented = function.implemented_path();
            let own = implemented.and_then(|path| helpers.type_at(home, &path));
            helpers.own_types.push(own);
            if let Some(own) = own {
                let named = helpers.methods.entry((own, &function.item.name));
                named.or_default().push(place);
            }
        }
        for place in 0..helpers.functions.len() {
            helpers.locals.push(Vec::new());
            helpers.name_locals(place);
        }
        helpers
    }

    /// The functions that a call in this one goes to. There is more than one only when a
    /// name is defined once for each platform or feature.
    pub fn called(&self, caller: usize, call: &Call) -> Vec<usize> {
        if call.is_method {
            let receiver = self.type_of(caller, &call.receiver, call.locals_before);
            self.method(receiver, &call.name)
        } else {
            self.at_path(caller, &call.full, call.locals_before)
        }
    }

    /// Work out the type of each name in turn. One can rest only on those before it.
    fn name_locals(&mut self, place: usize) {
        let function = self.functions[place];
        for (at, local) in function.module.facts.locals.iter().enumerate() {
            if local.in_item == function.item.path {
                let of = self.type_of(place, &local.origin, at);
                self.locals[place].push(Named {
                    at,
                    name: &local.name,
                    origin: &local.origin,
                    of,
                });
            }
        }
    }

    /// The module that a function is in, when the target loads its file.
    fn module_of(&self, function: &Function<'w>) -> Option<usize> {
        let items = &function.module.facts.items;
        let mut item = function.item;
        let home = loop {
            match item.home {
                Home::File => break Home::File,
                Home::Item(outer) => {
                    item = &items[outer];
                    if matches!(item.kind, Kind::Module { .. }) {
                        break Home::Item(outer);
                    }
                }
                Home::Block => {
                    let outer = enclosing_path(&item.path);
                    item = items.iter().find(|item| item.path == outer)?;
                }
            }
        };
        let is_here = |file: &Module| std::ptr::eq(file, function.module);
        let mut scopes = self.scopes.all.iter();
        scopes.position(|scope| is_here(scope.file) && scope.home == home)
    }

    fn at_path(&self, caller: usize, path: &str, locals_before: usize) -> Vec<usize> {
        let path = without_generics(path);
        let Some((of, name)) = path.rsplit_once("::") else {
            // A closure with the name of a function comes before the function. A value can
            // also be another name for a function: `let named = settled;`.
            let mut locals = self.locals_named(caller, &path, locals_before);
            if let Some(local) = locals.next() {
                return match (local.origin, locals.next()) {
                    (Origin::Name(function), None) => self.at_path(caller, function, local.at),
                    _ => Vec::new(),
                };
            }
            let inner = self.defined_inside(caller, &path);
            return if inner.is_empty() {
                self.free(caller, &path)
            } else {
                inner
            };
        };
        let free = self.free(caller, &path);
        if free.is_empty() {
            self.method(self.type_named(caller, of), name)
        } else {
            free
        }
    }

    /// The functions with this name inside the body of the caller, or of one around it.
    fn defined_inside(&self, caller: usize, name: &str) -> Vec<usize> {
        let caller = self.functions[caller];
        let mut around = caller.item.path.as_str();
        while !around.is_empty() {
            let path = format!("{around}::{name}");
            let items = caller.module.facts.items.iter();
            let found: Vec<usize> = items
                .filter(|item| item.home == Home::Block && item.path == path)
                .filter_map(|item| self.place_of(item))
                .collect();
            if !found.is_empty() {
                return found;
            }
            around = enclosing_path(around);
        }
        Vec::new()
    }

    fn free(&self, caller: usize, path: &str) -> Vec<usize> {
        self.find(self.homes[caller], path)
            .into_iter()
            .filter_map(|target| match target {
                Target::Item { scope, item } => {
                    self.place_of(&self.scopes.all[scope].file.facts.items[item])
                }
                Target::Scope(_) => None,
            })
            .collect()
    }

    fn place_of(&self, item: &Item) -> Option<usize> {
        self.by_item.get(&std::ptr::from_ref(item)).copied()
    }

    fn method(&self, of: Option<Target>, name: &str) -> Vec<usize> {
        of.and_then(|of| self.methods.get(&(of, name)))
            .cloned()
            .unwrap_or_default()
    }

    /// What a path stands for in a module. A `use` in the body of a function counts for a
    /// name that means nothing else there.
    fn find(&self, home: usize, path: &str) -> Vec<Target> {
        let targets = |path: &str| -> Vec<Target> {
            let found = self.scopes.find(home, path).into_iter();
            found.map(|binding| binding.target).collect()
        };
        let found = targets(path);
        let first = path.split("::").next().unwrap_or(path);
        if !found.is_empty() || !targets(first).is_empty() {
            return found;
        }
        let uses = self.scopes.all[home].file.facts.uses.iter();
        let mut inner: Vec<&str> = uses
            .filter(|import| import.home == Home::Block && import.name == first)
            .map(|import| import.path.as_str())
            .collect();
        inner.dedup();
        match inner[..] {
            [import] => targets(&format!("{import}{}", &path[first.len()..])),
            _ => Vec::new(),
        }
    }

    /// The type behind a path, when the test code defines it.
    fn type_at(&self, home: usize, path: &str) -> Option<Target> {
        let mut found = self.find(home, path).into_iter().filter(|target| {
            matches!(target, Target::Item { .. }) && !self.scopes.is_function(*target)
        });
        found.next().filter(|_| found.next().is_none())
    }

    fn type_named(&self, function: usize, path: &str) -> Option<Target> {
        if path == "Self" {
            self.own_types[function]
        } else {
            self.type_at(self.homes[function], path)
        }
    }

    /// The type of a value in a function, as far as the names before it say.
    fn type_of(&self, function: usize, origin: &Origin, locals_before: usize) -> Option<Target> {
        match origin {
            Origin::Type(path) => self.type_named(function, &without_generics(path)),
            Origin::Call(path) => {
                let called = self.at_path(function, path, locals_before);
                if called.is_empty() {
                    // `World(folder)` makes a struct.
                    self.type_named(function, path)
                } else {
                    self.returned_by(&called)
                }
            }
            Origin::Method { receiver, name } => {
                let receiver = self.type_of(function, receiver, locals_before);
                self.returned_by(&self.method(receiver, name))
            }
            Origin::Name(name) if name == "self" => self.own_types[function],
            Origin::Name(name) => {
                let mut types = self
                    .locals_named(function, name, locals_before)
                    .map(|local| local.of)
                    .peekable();
                if types.peek().is_none() {
                    return self.type_named(function, name);
                }
                the_same(types)
            }
            Origin::Unknown => None,
        }
    }

    fn returned_by(&self, functions: &[usize]) -> Option<Target> {
        the_same(functions.iter().map(|function| {
            let returned = Origin::written(self.functions[*function].returns?);
            self.type_of(*function, &returned, 0)
        }))
    }

    /// The values that have this name before a place in the function. Which of them is
    /// meant can depend on the block, so what holds has to hold for all.
    fn locals_named<'a>(
        &'a self,
        function: usize,
        name: &'a str,
        before: usize,
    ) -> impl Iterator<Item = &'a Named<'w>> {
        let locals = self.locals[function].iter();
        locals.filter(move |local| local.name == name && local.at < before)
    }
}

/// The one type that all of these have.
fn the_same(mut types: impl Iterator<Item = Option<Target>>) -> Option<Target> {
    let first = types.next()??;
    types.all(|found| found == Some(first)).then_some(first)
}

#[cfg(test)]
mod tests {
    use super::Helpers;
    use crate::functions::test_functions;
    use crate::testing::krate;

    /// The functions that each call in the first function leads to.
    fn called(files: &[(&str, &str)]) -> Vec<String> {
        let workspace = krate(files);
        let modules = &workspace.modules;
        let functions = test_functions(modules);
        let root = modules.iter().find(|module| module.path == "tests/a.rs");
        let helpers = Helpers::of(modules, root.unwrap(), &functions);
        let is_test = |place: &usize| helpers.functions[*place].is_test();
        let test = (0..helpers.functions.len()).find(is_test).unwrap();
        let calls = helpers.functions[test].calls.iter();
        calls
            .flat_map(|call| helpers.called(test, call))
            .map(|place| helpers.functions[place].name())
            .collect()
    }

    fn called_in(body: &str, rest: &str) -> Vec<String> {
        called(&[("tests/a.rs", &format!("#[test] fn t() {{ {body} }} {rest}"))])
    }

    #[test]
    fn a_free_function_is_found_as_the_compiler_finds_it() {
        let common = ("tests/common/mod.rs", "pub fn copy() {} pub mod deep;");
        let deep = ("tests/common/deep.rs", "pub fn copy() {}");
        for source in [
            "mod common; #[test] fn t() { common::copy(); }",
            "mod common; use common::copy; #[test] fn t() { copy(); }",
            "mod common; use common::copy as made; #[test] fn t() { made(); }",
            "mod common; use common::*; #[test] fn t() { copy(); }",
            "mod common;\nmod inner { use super::*; #[test] fn t() { common::copy(); } }",
            "mod common;\nmod inner { #[test] fn t() { crate::common::deep::copy(); } }",
            "mod common; #[test] fn t() { use common::copy; copy(); }",
            "#[test] fn t() { fn copy() {} copy(); }",
            "fn copy() {} #[test] fn t() { assert!(copy()); }",
            "fn copy() {} #[test] fn t() { let copy = copy(); }",
            "fn copy() {} #[test] fn t() { let made = copy; made(); }",
        ] {
            let found = called(&[("tests/a.rs", source), common, deep]);
            assert_eq!(found, ["copy"], "{source}");
        }
    }

    #[test]
    fn a_name_from_elsewhere_is_no_helper() {
        for source in [
            "use std::fs::copy; mod other { pub fn copy() {} } #[test] fn t() { copy(); }",
            "mod other { pub fn copy() {} } #[test] fn t() { ::other::copy(); }",
            "fn copy() {} #[test] fn t() { let copy = || 1; copy(); }",
            "fn copy() {} #[test] fn t() { let made = copy; let made = other; made(); }",
            "mod other { pub fn copy() {} } #[test] fn t() { copy(); }",
        ] {
            assert_eq!(called(&[("tests/a.rs", source)]), [""; 0], "{source}");
        }
    }

    const WORLD: &str = "struct World; impl World { fn new() -> Self { World } fn run(&self) {} \
                         fn other(&self) -> &World { self } } fn world() -> World { World }";

    #[test]
    fn a_method_is_found_where_the_type_of_its_receiver_is_known() {
        for (body, found) in [
            ("World::new();", vec!["World::new"]),
            ("World.run();", vec!["World::run"]),
            ("let w = World {}; w.run();", vec!["World::run"]),
            ("let w: World = make(); w.run();", vec!["World::run"]),
            ("let w = &world(); w.run();", vec!["world", "World::run"]),
            ("World::new().run();", vec!["World::run", "World::new"]),
            (
                "let w = world(); let w = w.other(); w.run();",
                vec!["world", "World::other", "World::run"],
            ),
            ("each(|w: &World| w.run());", vec!["World::run"]),
        ] {
            assert_eq!(called_in(body, WORLD), found, "{body}");
        }
    }

    #[test]
    fn a_method_of_a_value_of_unknown_type_is_not_guessed() {
        for body in [
            "w.run();",
            "let w = make(); w.run();",
            "each(|w| w.run());",
            "let w = World; let w = make(); w.run();",
            "let Some(w) = make() else { return }; w.run();",
            "for w in make() { w.run(); }",
            "World.missing();",
        ] {
            assert_eq!(called_in(body, WORLD), [""; 0], "{body}");
        }
    }

    #[test]
    fn a_method_reaches_the_others_of_its_type() {
        let source = "struct World; impl World { #[test] fn t(&self) { self.a(); Self::b(); } \
                      fn a(&self) {} } impl Port for World { fn b() {} }";
        assert_eq!(called(&[("tests/a.rs", source)]), ["World::a", "World::b"]);
    }

    #[test]
    fn two_types_with_a_method_of_the_same_name_are_told_apart() {
        let source = "struct Fake; impl Fake { fn run(&self) {} } mod real { pub struct Disk; \
                      impl Disk { pub fn run(&self) {} } }";
        let found = called_in("Fake.run(); let d = real::Disk; d.run();", source);
        assert_eq!(found, ["Fake::run", "Disk::run"]);
    }
}
