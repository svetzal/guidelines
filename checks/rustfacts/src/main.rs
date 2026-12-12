//! Emit a fact document for a Rust source tree.
//!
//! The Python adherence checks were written against Python's `ast`. Rust has no
//! such module on the Python side, so this binary supplies the same facts the
//! predicates need — item shapes, call sites, macro invocations, and the scope
//! each one sits in — as JSON.
//!
//! The point of the exercise is to find out which parts of the check design
//! survive a change of parser. So this emits *facts*, not verdicts: no judgement
//! about whether an `unwrap` is acceptable lives here.

mod asserted;
mod modules;
mod scope;

use std::collections::{BTreeMap, BTreeSet};
use std::fs;
use std::path::{Path, PathBuf};

use quote::ToTokens;
use serde::Serialize;
use syn::spanned::Spanned;
use syn::visit::Visit;

use crate::asserted::{asserted_errors, Arguments, AssertedError};
use crate::modules::{Files, Modules};
use crate::scope::is_test_gated;

/// One item definition: function, type, trait, impl block, or module.
#[derive(Serialize, Default)]
struct Item {
    kind: String,
    name: String,
    path: String,
    line: usize,
    /// For a function, the last line of its body.
    #[serde(skip_serializing_if = "Option::is_none")]
    end_line: Option<usize>,
    /// For a function in test scope, the expression that gives its value.
    #[serde(skip_serializing_if = "Option::is_none")]
    tail: Option<String>,
    /// For a function in test scope with nothing in its body, its signature. Only
    /// the compiler gets anything from a call to it.
    #[serde(skip_serializing_if = "Option::is_none")]
    empty_signature: Option<String>,
    visibility: String,
    is_async: bool,
    doc: String,
    attrs: Vec<String>,
    in_test_scope: bool,
    /// For `mod name;`, the file it loads.
    #[serde(skip_serializing_if = "Option::is_none")]
    module_file: Option<String>,
    #[serde(skip_serializing_if = "Option::is_none")]
    return_type: Option<String>,
    #[serde(skip_serializing_if = "Option::is_none")]
    impl_trait: Option<String>,
    #[serde(skip_serializing_if = "Option::is_none")]
    impl_type: Option<String>,
    #[serde(skip_serializing_if = "Vec::is_empty")]
    variants: Vec<Variant>,
}

/// One enum variant, with the arity of the context it carries.
#[derive(Serialize)]
struct Variant {
    name: String,
    fields: usize,
}

/// One call site. `name` is the method or final path segment.
///
/// In test scope the calls in a macro's arguments are here too, because most of
/// what a test does sits inside `assert!`. Elsewhere they are not.
#[derive(Serialize)]
struct Call {
    name: String,
    full: String,
    line: usize,
    in_item: String,
    in_test_scope: bool,
    /// For `.expect(..)`, what is between the brackets.
    #[serde(skip_serializing_if = "Option::is_none")]
    message: Option<String>,
}

/// One macro invocation, which in Rust is where `panic!` and `println!` live.
#[derive(Serialize)]
struct MacroCall {
    name: String,
    line: usize,
    in_item: String,
    in_test_scope: bool,
    arguments: String,
    /// For `macro_rules!`, the macro it defines.
    #[serde(skip_serializing_if = "Option::is_none")]
    defines: Option<String>,
}

/// One `?` in test scope.
#[derive(Serialize)]
struct Try {
    line: usize,
    in_item: String,
}

/// One path a `use` declaration imports. `use std::{env, fs};` gives two.
#[derive(Serialize)]
struct Use {
    path: String,
    /// The name the path has in this file.
    name: String,
    in_test_scope: bool,
}

/// Everything one source file contributes.
#[derive(Serialize, Default)]
struct FileFacts {
    path: String,
    /// Only test, benchmark or example code loads this file. Every record in it
    /// is then in test scope too.
    in_test_scope: bool,
    /// First and last line of each test-gated item, attributes included, in a
    /// file that is not in test scope itself.
    test_spans: Vec<[usize; 2]>,
    crate_doc: String,
    crate_attrs: Vec<String>,
    uses: Vec<Use>,
    items: Vec<Item>,
    calls: Vec<Call>,
    macros: Vec<MacroCall>,
    tries: Vec<Try>,
    asserted_errors: Vec<AssertedError>,
    #[serde(skip_serializing_if = "Option::is_none")]
    parse_error: Option<String>,
}

#[derive(Serialize)]
struct Document {
    root: String,
    files: Vec<FileFacts>,
}

struct Collector<'m> {
    facts: FileFacts,
    modules: &'m Modules,
    scope: Vec<String>,
    in_test_scope: bool,
}

impl<'m> Collector<'m> {
    fn new(path: String, modules: &'m Modules) -> Self {
        let in_test_scope = modules.test_files.contains(&path);
        Self {
            facts: FileFacts {
                path,
                in_test_scope,
                ..FileFacts::default()
            },
            modules,
            scope: Vec::new(),
            in_test_scope,
        }
    }

    /// Visit one definition, in test scope when its attributes put it there.
    fn gated(
        &mut self,
        attrs: &[syn::Attribute],
        span: proc_macro2::Span,
        visit: impl FnOnce(&mut Self),
    ) {
        let enclosing = self.in_test_scope;
        if !enclosing && is_test_gated(attrs) {
            self.in_test_scope = true;
            self.facts
                .test_spans
                .push([span.start().line, span.end().line]);
        }
        visit(self);
        self.in_test_scope = enclosing;
    }

    fn current_item(&self) -> String {
        self.scope.join("::")
    }

    fn record(&mut self, item: Item) {
        self.facts.items.push(item);
    }

    /// What only test code is read for: the claims one function body makes.
    fn read_assertions(&mut self, body: &syn::Block) {
        if self.in_test_scope {
            let found = asserted_errors(body, &self.current_item());
            self.facts.asserted_errors.extend(found);
        }
    }

    fn empty_signature(&self, signature: &syn::Signature, body: &syn::Block) -> Option<String> {
        (self.in_test_scope && body.stmts.is_empty())
            .then(|| signature.to_token_stream().to_string())
    }

    fn tail(&self, body: &syn::Block) -> Option<String> {
        match body.stmts.last() {
            Some(syn::Stmt::Expr(tail, None)) if self.in_test_scope => {
                Some(tail.to_token_stream().to_string())
            }
            _ => None,
        }
    }
}

/// Every full path in a `use` tree, under the names the paths have where they
/// are declared, each with the name it has in this file.
fn imported_paths(tree: &syn::UseTree, prefix: &[String], paths: &mut Vec<(String, String)>) {
    let mut leaf = |name: String, alias: Option<String>| {
        let mut segments = prefix.to_vec();
        if name != "self" || segments.is_empty() {
            segments.push(name);
        }
        let name = alias.or_else(|| segments.last().cloned());
        paths.push((segments.join("::"), name.unwrap_or_default()));
    };
    match tree {
        syn::UseTree::Name(name) => leaf(name.ident.to_string(), None),
        syn::UseTree::Rename(rename) => {
            leaf(rename.ident.to_string(), Some(rename.rename.to_string()))
        }
        syn::UseTree::Glob(_) => leaf("*".to_string(), None),
        syn::UseTree::Path(path) => {
            let prefix = [prefix, &[path.ident.to_string()]].concat();
            imported_paths(&path.tree, &prefix, paths);
        }
        syn::UseTree::Group(group) => {
            for tree in &group.items {
                imported_paths(tree, prefix, paths);
            }
        }
    }
}

fn item_attributes(item: &syn::Item) -> &[syn::Attribute] {
    match item {
        syn::Item::Const(item) => &item.attrs,
        syn::Item::Enum(item) => &item.attrs,
        syn::Item::ExternCrate(item) => &item.attrs,
        syn::Item::Fn(item) => &item.attrs,
        syn::Item::ForeignMod(item) => &item.attrs,
        syn::Item::Impl(item) => &item.attrs,
        syn::Item::Macro(item) => &item.attrs,
        syn::Item::Mod(item) => &item.attrs,
        syn::Item::Static(item) => &item.attrs,
        syn::Item::Struct(item) => &item.attrs,
        syn::Item::Trait(item) => &item.attrs,
        syn::Item::TraitAlias(item) => &item.attrs,
        syn::Item::Type(item) => &item.attrs,
        syn::Item::Union(item) => &item.attrs,
        syn::Item::Use(item) => &item.attrs,
        _ => &[],
    }
}

fn impl_item_attributes(item: &syn::ImplItem) -> &[syn::Attribute] {
    match item {
        syn::ImplItem::Const(item) => &item.attrs,
        syn::ImplItem::Fn(item) => &item.attrs,
        syn::ImplItem::Type(item) => &item.attrs,
        syn::ImplItem::Macro(item) => &item.attrs,
        _ => &[],
    }
}

fn trait_item_attributes(item: &syn::TraitItem) -> &[syn::Attribute] {
    match item {
        syn::TraitItem::Const(item) => &item.attrs,
        syn::TraitItem::Fn(item) => &item.attrs,
        syn::TraitItem::Type(item) => &item.attrs,
        syn::TraitItem::Macro(item) => &item.attrs,
        _ => &[],
    }
}

fn attribute_strings(attrs: &[syn::Attribute]) -> Vec<String> {
    attrs
        .iter()
        .filter(|attr| !attr.path().is_ident("doc"))
        .map(|attr| attr.meta.to_token_stream().to_string())
        .collect()
}

fn doc_string(attrs: &[syn::Attribute]) -> String {
    let mut lines = Vec::new();
    for attr in attrs.iter().filter(|attr| attr.path().is_ident("doc")) {
        if let syn::Meta::NameValue(value) = &attr.meta {
            if let syn::Expr::Lit(expr) = &value.value {
                if let syn::Lit::Str(text) = &expr.lit {
                    lines.push(text.value().trim().to_string());
                }
            }
        }
    }
    lines.join("\n")
}

fn visibility_string(visibility: &syn::Visibility) -> String {
    match visibility {
        syn::Visibility::Public(_) => "pub".to_string(),
        syn::Visibility::Restricted(restricted) => {
            format!("pub({})", restricted.path.to_token_stream())
        }
        syn::Visibility::Inherited => "inherited".to_string(),
    }
}

fn type_string(ty: &syn::ReturnType) -> Option<String> {
    match ty {
        syn::ReturnType::Default => None,
        syn::ReturnType::Type(_, inner) => Some(inner.to_token_stream().to_string()),
    }
}

fn path_tail(path: &syn::Path) -> String {
    path.segments
        .last()
        .map(|segment| segment.ident.to_string())
        .unwrap_or_default()
}

impl<'ast> Visit<'ast> for Collector<'_> {
    fn visit_item(&mut self, node: &'ast syn::Item) {
        self.gated(item_attributes(node), node.span(), |this| {
            syn::visit::visit_item(this, node);
        });
    }

    fn visit_impl_item(&mut self, node: &'ast syn::ImplItem) {
        self.gated(impl_item_attributes(node), node.span(), |this| {
            syn::visit::visit_impl_item(this, node);
        });
    }

    fn visit_trait_item(&mut self, node: &'ast syn::TraitItem) {
        self.gated(trait_item_attributes(node), node.span(), |this| {
            syn::visit::visit_trait_item(this, node);
        });
    }

    fn visit_item_mod(&mut self, node: &'ast syn::ItemMod) {
        let declaration = (self.facts.path.clone(), node.ident.span().start().line);
        self.record(Item {
            kind: "mod".to_string(),
            module_file: self.modules.loaded_by.get(&declaration).cloned(),
            name: node.ident.to_string(),
            path: join(&self.scope, &node.ident.to_string()),
            line: node.ident.span().start().line,
            visibility: visibility_string(&node.vis),
            doc: doc_string(&node.attrs),
            attrs: attribute_strings(&node.attrs),
            in_test_scope: self.in_test_scope,
            ..Item::default()
        });

        self.scope.push(node.ident.to_string());
        syn::visit::visit_item_mod(self, node);
        self.scope.pop();
    }

    fn visit_item_fn(&mut self, node: &'ast syn::ItemFn) {
        self.record(Item {
            kind: "fn".to_string(),
            name: node.sig.ident.to_string(),
            path: join(&self.scope, &node.sig.ident.to_string()),
            line: node.sig.ident.span().start().line,
            end_line: Some(node.block.span().end().line),
            tail: self.tail(&node.block),
            empty_signature: self.empty_signature(&node.sig, &node.block),
            visibility: visibility_string(&node.vis),
            is_async: node.sig.asyncness.is_some(),
            doc: doc_string(&node.attrs),
            attrs: attribute_strings(&node.attrs),
            in_test_scope: self.in_test_scope,
            return_type: type_string(&node.sig.output),
            ..Item::default()
        });

        self.scope.push(node.sig.ident.to_string());
        self.read_assertions(&node.block);
        syn::visit::visit_item_fn(self, node);
        self.scope.pop();
    }

    fn visit_impl_item_fn(&mut self, node: &'ast syn::ImplItemFn) {
        self.record(Item {
            kind: "fn".to_string(),
            name: node.sig.ident.to_string(),
            path: join(&self.scope, &node.sig.ident.to_string()),
            line: node.sig.ident.span().start().line,
            end_line: Some(node.block.span().end().line),
            tail: self.tail(&node.block),
            empty_signature: self.empty_signature(&node.sig, &node.block),
            visibility: visibility_string(&node.vis),
            is_async: node.sig.asyncness.is_some(),
            doc: doc_string(&node.attrs),
            attrs: attribute_strings(&node.attrs),
            in_test_scope: self.in_test_scope,
            return_type: type_string(&node.sig.output),
            ..Item::default()
        });

        self.scope.push(node.sig.ident.to_string());
        self.read_assertions(&node.block);
        syn::visit::visit_impl_item_fn(self, node);
        self.scope.pop();
    }

    fn visit_trait_item_fn(&mut self, node: &'ast syn::TraitItemFn) {
        self.record(Item {
            kind: "trait_fn".to_string(),
            name: node.sig.ident.to_string(),
            path: join(&self.scope, &node.sig.ident.to_string()),
            line: node.sig.ident.span().start().line,
            visibility: "inherited".to_string(),
            is_async: node.sig.asyncness.is_some(),
            doc: doc_string(&node.attrs),
            attrs: attribute_strings(&node.attrs),
            in_test_scope: self.in_test_scope,
            return_type: type_string(&node.sig.output),
            ..Item::default()
        });
        self.scope.push(node.sig.ident.to_string());
        syn::visit::visit_trait_item_fn(self, node);
        self.scope.pop();
    }

    fn visit_item_struct(&mut self, node: &'ast syn::ItemStruct) {
        self.record(Item {
            kind: "struct".to_string(),
            name: node.ident.to_string(),
            path: join(&self.scope, &node.ident.to_string()),
            line: node.ident.span().start().line,
            visibility: visibility_string(&node.vis),
            doc: doc_string(&node.attrs),
            attrs: attribute_strings(&node.attrs),
            in_test_scope: self.in_test_scope,
            ..Item::default()
        });
        syn::visit::visit_item_struct(self, node);
    }

    fn visit_item_enum(&mut self, node: &'ast syn::ItemEnum) {
        let variants = node
            .variants
            .iter()
            .map(|variant| Variant {
                name: variant.ident.to_string(),
                fields: variant.fields.len(),
            })
            .collect();
        self.record(Item {
            kind: "enum".to_string(),
            name: node.ident.to_string(),
            path: join(&self.scope, &node.ident.to_string()),
            line: node.ident.span().start().line,
            visibility: visibility_string(&node.vis),
            doc: doc_string(&node.attrs),
            attrs: attribute_strings(&node.attrs),
            in_test_scope: self.in_test_scope,
            variants,
            ..Item::default()
        });
        syn::visit::visit_item_enum(self, node);
    }

    fn visit_item_trait(&mut self, node: &'ast syn::ItemTrait) {
        self.record(Item {
            kind: "trait".to_string(),
            name: node.ident.to_string(),
            path: join(&self.scope, &node.ident.to_string()),
            line: node.ident.span().start().line,
            visibility: visibility_string(&node.vis),
            doc: doc_string(&node.attrs),
            attrs: attribute_strings(&node.attrs),
            in_test_scope: self.in_test_scope,
            ..Item::default()
        });
        self.scope.push(node.ident.to_string());
        syn::visit::visit_item_trait(self, node);
        self.scope.pop();
    }

    fn visit_item_impl(&mut self, node: &'ast syn::ItemImpl) {
        let implemented = node
            .trait_
            .as_ref()
            .map(|(_, path, _)| path.to_token_stream().to_string());
        let target = node.self_ty.to_token_stream().to_string();
        let label = match &implemented {
            Some(name) => format!("impl {name} for {target}"),
            None => format!("impl {target}"),
        };
        self.record(Item {
            kind: "impl".to_string(),
            name: label.clone(),
            path: join(&self.scope, &label),
            line: node.impl_token.span.start().line,
            visibility: "inherited".to_string(),
            doc: doc_string(&node.attrs),
            attrs: attribute_strings(&node.attrs),
            in_test_scope: self.in_test_scope,
            impl_trait: implemented,
            impl_type: Some(target.clone()),
            ..Item::default()
        });

        self.scope.push(label);
        syn::visit::visit_item_impl(self, node);
        self.scope.pop();
    }

    fn visit_item_use(&mut self, node: &'ast syn::ItemUse) {
        let mut paths = Vec::new();
        imported_paths(&node.tree, &[], &mut paths);
        let in_test_scope = self.in_test_scope;
        self.facts
            .uses
            .extend(paths.into_iter().map(|(path, name)| Use {
                path,
                name,
                in_test_scope,
            }));
        syn::visit::visit_item_use(self, node);
    }

    fn visit_expr_method_call(&mut self, node: &'ast syn::ExprMethodCall) {
        self.facts.calls.push(Call {
            name: node.method.to_string(),
            full: format!("{}.{}", node.receiver.to_token_stream(), node.method).replace(' ', ""),
            line: node.method.span().start().line,
            in_item: self.current_item(),
            in_test_scope: self.in_test_scope,
            message: (node.method == "expect").then(|| node.args.to_token_stream().to_string()),
        });
        syn::visit::visit_expr_method_call(self, node);
    }

    fn visit_expr_call(&mut self, node: &'ast syn::ExprCall) {
        if let syn::Expr::Path(path) = node.func.as_ref() {
            self.facts.calls.push(Call {
                name: path_tail(&path.path),
                full: path.path.to_token_stream().to_string().replace(' ', ""),
                line: path
                    .path
                    .segments
                    .last()
                    .map_or(0, |s| s.ident.span().start().line),
                in_item: self.current_item(),
                in_test_scope: self.in_test_scope,
                message: None,
            });
        }
        syn::visit::visit_expr_call(self, node);
    }

    fn visit_expr_try(&mut self, node: &'ast syn::ExprTry) {
        if self.in_test_scope {
            self.facts.tries.push(Try {
                line: node.question_token.span.start().line,
                in_item: self.current_item(),
            });
        }
        syn::visit::visit_expr_try(self, node);
    }

    fn visit_item_macro(&mut self, node: &'ast syn::ItemMacro) {
        syn::visit::visit_item_macro(self, node);
        if let (Some(name), Some(invocation)) = (&node.ident, self.facts.macros.last_mut()) {
            invocation.defines = Some(name.to_string());
        }
    }

    fn visit_macro(&mut self, node: &'ast syn::Macro) {
        self.facts.macros.push(MacroCall {
            name: path_tail(&node.path),
            line: node
                .path
                .segments
                .last()
                .map_or(0, |s| s.ident.span().start().line),
            in_item: self.current_item(),
            in_test_scope: self.in_test_scope,
            arguments: node.tokens.to_string(),
            defines: None,
        });
        if self.in_test_scope {
            Arguments::of(node).visit(self);
        }
        syn::visit::visit_macro(self, node);
    }
}

fn join(scope: &[String], name: &str) -> String {
    if scope.is_empty() {
        name.to_string()
    } else {
        format!("{}::{name}", scope.join("::"))
    }
}

/// Every Rust source below `root`, and every directory that holds a Cargo.toml.
fn collect_sources(root: &Path, sources: &mut Vec<PathBuf>, crates: &mut Vec<PathBuf>) {
    let skip: BTreeSet<&str> = ["target", ".git"].into_iter().collect();
    let Ok(entries) = fs::read_dir(root) else {
        return;
    };
    for entry in entries.flatten() {
        let path = entry.path();
        let name = entry.file_name().to_string_lossy().to_string();
        if path.is_dir() {
            if !skip.contains(name.as_str()) {
                collect_sources(&path, sources, crates);
            }
        } else if path.extension().is_some_and(|extension| extension == "rs") {
            sources.push(path);
        } else if name == "Cargo.toml" {
            crates.push(root.to_path_buf());
        }
    }
}

fn relative_to(root: &Path, path: &Path) -> String {
    path.strip_prefix(root)
        .unwrap_or(path)
        .to_string_lossy()
        .replace('\\', "/")
}

/// The facts of one parsed file.
fn file_facts(path: &str, file: &syn::File, modules: &Modules) -> FileFacts {
    let mut collector = Collector::new(path.to_string(), modules);
    collector.facts.crate_doc = doc_string(&file.attrs);
    collector.facts.crate_attrs = attribute_strings(&file.attrs);
    collector.visit_file(file);
    collector.facts
}

fn main() {
    let mut arguments = std::env::args().skip(1);
    let Some(root) = arguments.next() else {
        eprintln!("usage: rustfacts <root>");
        std::process::exit(2);
    };
    let root = PathBuf::from(root);

    let mut sources = Vec::new();
    let mut crates = Vec::new();
    collect_sources(&root, &mut sources, &mut crates);
    sources.sort();
    let crates = crates.iter().map(|path| relative_to(&root, path)).collect();

    let mut parsed = Files::new();
    let mut unparsed = BTreeMap::new();
    for path in &sources {
        let source = fs::read_to_string(path).unwrap_or_default();
        match syn::parse_file(&source) {
            Ok(file) => {
                parsed.insert(relative_to(&root, path), file);
            }
            Err(error) => {
                unparsed.insert(relative_to(&root, path), error.to_string());
            }
        }
    }

    let modules = modules::resolve(&parsed, &crates);
    let files = sources
        .iter()
        .map(|path| relative_to(&root, path))
        .map(|path| match parsed.get(&path) {
            Some(file) => file_facts(&path, file, &modules),
            None => FileFacts {
                parse_error: unparsed.remove(&path),
                path,
                ..FileFacts::default()
            },
        })
        .collect();

    let document = Document {
        root: root.to_string_lossy().to_string(),
        files,
    };
    println!(
        "{}",
        serde_json::to_string_pretty(&document).unwrap_or_default()
    );
}

#[cfg(test)]
mod tests {
    use super::*;

    fn facts(source: &str) -> FileFacts {
        let file = syn::parse_file(source).unwrap();
        file_facts("src/lib.rs", &file, &Modules::default())
    }

    #[test]
    fn every_kind_of_gated_definition_is_in_test_scope() {
        let facts = facts(
            "#[cfg(test)] impl Fake { fn a() { gated.unwrap(); } }
             impl Real {
                 #[cfg(test)] fn b() { gated.unwrap(); }
                 fn c() { shipped.unwrap(); }
             }
             trait Port { #[cfg(test)] fn d() { gated.unwrap(); } }
             #[cfg(test)] use std::fs;
             #[cfg(test)] static E: u8 = gated.unwrap();
             #[cfg_attr(test, derive(Debug))] fn f() { shipped.unwrap(); }",
        );
        for call in &facts.calls {
            assert_eq!(
                call.in_test_scope,
                call.full.starts_with("gated"),
                "line {}",
                call.line
            );
        }
        assert_eq!(facts.calls.len(), 6);
        assert!(facts.uses[0].in_test_scope);
    }

    #[test]
    fn a_grouped_import_is_one_path_for_each_name() {
        let facts = facts("use std::{env, fs::{self, File as Handle}, io::*}; use serde;");
        let paths: Vec<&str> = facts.uses.iter().map(|import| &*import.path).collect();
        assert_eq!(
            paths,
            [
                "std::env",
                "std::fs",
                "std::fs::File",
                "std::io::*",
                "serde"
            ]
        );
    }

    #[test]
    fn an_import_keeps_the_name_it_has_in_the_file() {
        let facts = facts("use std::{fs::{self, File as Handle}, io::*};");
        let names: Vec<&str> = facts.uses.iter().map(|import| &*import.name).collect();
        assert_eq!(names, ["fs", "Handle", "*"]);
    }

    #[test]
    fn macro_arguments_are_read_in_test_scope_only() {
        let facts = facts(
            "fn shipped() { println!(\"{}\", seen.unwrap()); }
             #[test] fn gated() {
                 assert!(matches!(a.load(), Ok(n) if n == b.load()), \"{}\", c.load());
                 let _ = vec![d.load(); 2];
                 quote! { e.load() };
             }",
        );
        let calls: Vec<&str> = facts.calls.iter().map(|call| &*call.full).collect();
        assert_eq!(calls, ["a.load", "b.load", "c.load", "d.load"]);
        assert!(facts.calls.iter().all(|call| call.in_item == "gated"));
    }

    #[test]
    fn an_expect_shows_its_message_as_written() {
        let facts = facts(
            "fn shipped() {
                 a.expect(\"non-empty, checked above\");
                 b.expect(REASON);
                 c.unwrap();
                 expect(\"a function of that name\");
             }",
        );
        let messages: Vec<Option<&str>> = facts
            .calls
            .iter()
            .map(|call| call.message.as_deref())
            .collect();
        assert_eq!(
            messages,
            [
                Some("\"non-empty, checked above\""),
                Some("REASON"),
                None,
                None
            ]
        );
    }

    #[test]
    fn a_function_in_test_scope_shows_its_extent_value_and_tries() {
        let facts = facts(
            "#[test] fn gated() -> Result<(), E> {
                 step()?;
                 last()
             }
             #[cfg(test)] fn is_send<T: Send>() {}
             macro_rules! check { () => { panic!() } }",
        );
        assert_eq!(facts.items[0].end_line, Some(4));
        assert_eq!(facts.items[0].tail.as_deref(), Some("last ()"));
        assert_eq!(facts.tries.len(), 1);
        assert_eq!(facts.tries[0].in_item, "gated");
        assert_eq!(facts.items[0].empty_signature, None);
        assert_eq!(
            facts.items[1].empty_signature.as_deref(),
            Some("fn is_send < T : Send > ()")
        );
        assert_eq!(facts.macros[0].defines.as_deref(), Some("check"));
    }

    #[test]
    fn test_spans_cover_attributes_and_are_not_repeated_for_nested_items() {
        let facts = facts(
            "fn shipped() {}

/// Helpers.
#[cfg(test)]
mod tests {
    #[test]
    fn inner() {}
}
",
        );
        assert_eq!(facts.test_spans, [[3, 8]]);
    }

    #[test]
    fn everything_in_a_file_loaded_for_tests_is_in_test_scope() {
        let modules = Modules {
            test_files: ["src/lib.rs".to_string()].into_iter().collect(),
            ..Modules::default()
        };
        let file = syn::parse_file("use std::fs; fn helper() { value.unwrap(); }").unwrap();

        let facts = file_facts("src/lib.rs", &file, &modules);

        assert!(facts.in_test_scope);
        assert!(facts.uses[0].in_test_scope);
        assert!(facts.items[0].in_test_scope);
        assert!(facts.calls[0].in_test_scope);
    }
}
