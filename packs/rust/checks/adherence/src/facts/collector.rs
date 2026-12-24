//! Reads the facts of one parsed file.

use proc_macro2::Span;
use quote::ToTokens;
use syn::spanned::Spanned;
use syn::visit::Visit;

use super::asserted::{asserted_errors, Arguments};
use super::docs::{doctest, is_hidden};
use super::modules::Modules;
use super::origin::Origin;
use super::scope::is_test_gated;
use super::unsafety;
use super::{
    Body, Call, FileFacts, ForeignFunction, Home, Item, Kind, Local, MacroCall, MutableStatic,
    UnsafeCode, Use, Visibility,
};

/// The facts of one parsed file.
pub fn file_facts(path: &str, file: &syn::File, modules: &Modules) -> FileFacts {
    let mut collector = Collector::new(path, modules);
    collector.facts.crate_doc = doc_string(&file.attrs);
    collector.facts.crate_attrs = attribute_strings(&file.attrs);
    collector.facts.hidden = is_hidden(&file.attrs);
    collector.visit_file(file);
    collector.facts
}

struct Collector<'m> {
    path: &'m str,
    facts: FileFacts,
    modules: &'m Modules,
    scope: Vec<String>,
    home: Home,
    in_test_scope: bool,
    in_async: bool,
}

impl<'m> Collector<'m> {
    fn new(path: &'m str, modules: &'m Modules) -> Self {
        let in_test_scope = modules.test_files.contains(path);
        Self {
            path,
            facts: FileFacts {
                in_test_scope,
                ..FileFacts::default()
            },
            modules,
            scope: Vec::new(),
            home: Home::File,
            in_test_scope,
            in_async: false,
        }
    }

    /// Visit one definition, in test scope when its attributes put it there.
    fn gated(&mut self, attrs: &[syn::Attribute], span: Span, visit: impl FnOnce(&mut Self)) {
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

    /// Visit what is inside a recorded item, with the name of the item in its path.
    fn inside(&mut self, item: usize, name: String, visit: impl FnOnce(&mut Self)) {
        self.scope.push(name);
        self.at_home(Home::Item(item), visit);
        self.scope.pop();
    }

    fn at_home(&mut self, home: Home, visit: impl FnOnce(&mut Self)) {
        let enclosing = std::mem::replace(&mut self.home, home);
        visit(self);
        self.home = enclosing;
    }

    fn current_item(&self) -> String {
        self.scope.join("::")
    }

    /// Record an item, and give its place among the items.
    fn record(
        &mut self,
        kind: Kind,
        name: &str,
        at: Span,
        visibility: Visibility,
        attrs: &[syn::Attribute],
    ) -> usize {
        self.facts.items.push(Item {
            kind,
            name: name.to_string(),
            path: join(&self.scope, name),
            line: line_of(at),
            visibility,
            doc: doc_string(attrs),
            doctest: doctest(attrs),
            hidden: is_hidden(attrs),
            home: self.home,
            attrs: attribute_strings(attrs),
            in_test_scope: self.in_test_scope,
        });
        self.facts.items.len() - 1
    }

    /// Record a function that has a body, and visit what is inside it.
    fn function(
        &mut self,
        signature: &syn::Signature,
        visibility: &syn::Visibility,
        attrs: &[syn::Attribute],
        block: &syn::Block,
        visit: impl FnOnce(&mut Self),
    ) {
        let kind = Kind::Function {
            returns: returned_type(&signature.output),
            is_unsafe: signature.unsafety.is_some(),
            body: Body {
                end_line: block.span().end().line,
                tail: self.tail(block),
                empty_signature: self.empty_signature(signature, block),
            },
        };
        let name = signature.ident.to_string();
        let at = signature.ident.span();
        if let Some(word) = &signature.unsafety {
            self.unsafe_code(line_of(word.span), false);
        }
        if let Some(offered) = unsafety::offered(signature, attrs) {
            self.facts.foreign.push(ForeignFunction {
                visibility: visibility_of(visibility),
                home: self.home,
                in_test_scope: self.in_test_scope,
                ..offered
            });
        }
        let item = self.record(kind, &name, at, visibility_of(visibility), attrs);
        self.inside(item, name, |this| {
            this.read_assertions(block);
            this.with_async(signature.asyncness.is_some(), visit);
        });
    }

    fn with_async(&mut self, is_async: bool, visit: impl FnOnce(&mut Self)) {
        let enclosing = std::mem::replace(&mut self.in_async, is_async);
        visit(self);
        self.in_async = enclosing;
    }

    fn unsafe_code(&mut self, line: usize, is_about_environment: bool) {
        self.facts.unsafes.push(UnsafeCode {
            line,
            is_about_environment,
            in_test_scope: self.in_test_scope,
        });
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

    /// Record what a pattern gives a name to, and visit it. Only a pattern that is one
    /// name says where its value comes from.
    fn bind(&mut self, pattern: &syn::Pat, origin: Origin) {
        match pattern {
            syn::Pat::Ident(name) if name.subpat.is_none() => self.name(&name.ident, origin),
            syn::Pat::Type(typed) => self.visit_pat_type(typed),
            _ => self.visit_pat(pattern),
        }
    }

    fn name(&mut self, name: &syn::Ident, origin: Origin) {
        if self.in_test_scope {
            self.facts.locals.push(Local {
                name: name.to_string(),
                in_item: self.current_item(),
                origin,
            });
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

fn visibility_of(visibility: &syn::Visibility) -> Visibility {
    match visibility {
        syn::Visibility::Public(_) => Visibility::Public,
        syn::Visibility::Restricted(_) => Visibility::Restricted,
        syn::Visibility::Inherited => Visibility::Inherited,
    }
}

fn returned_type(output: &syn::ReturnType) -> Option<String> {
    match output {
        syn::ReturnType::Default => None,
        syn::ReturnType::Type(_, inner) => Some(inner.to_token_stream().to_string()),
    }
}

/// The name and the line of the last segment of a path.
fn last_segment(path: &syn::Path) -> (String, usize) {
    path.segments
        .last()
        .map(|segment| (segment.ident.to_string(), line_of(segment.ident.span())))
        .unwrap_or_default()
}

fn line_of(span: Span) -> usize {
    span.start().line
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
        let name = node.ident.to_string();
        let at = node.ident.span();
        let declaration = (self.path.to_string(), line_of(at));
        let kind = Kind::Module {
            file: self.modules.loaded_by.get(&declaration).cloned(),
        };
        let item = self.record(kind, &name, at, visibility_of(&node.vis), &node.attrs);
        self.inside(item, name, |this| syn::visit::visit_item_mod(this, node));
    }

    fn visit_item_fn(&mut self, node: &'ast syn::ItemFn) {
        self.function(&node.sig, &node.vis, &node.attrs, &node.block, |this| {
            syn::visit::visit_item_fn(this, node);
        });
    }

    fn visit_impl_item_fn(&mut self, node: &'ast syn::ImplItemFn) {
        self.function(&node.sig, &node.vis, &node.attrs, &node.block, |this| {
            syn::visit::visit_impl_item_fn(this, node);
        });
    }

    fn visit_trait_item_fn(&mut self, node: &'ast syn::TraitItemFn) {
        let name = node.sig.ident.to_string();
        let kind = Kind::TraitFunction {
            returns: returned_type(&node.sig.output),
        };
        let at = node.sig.ident.span();
        let item = self.record(kind, &name, at, Visibility::Inherited, &node.attrs);
        self.inside(item, name, |this| {
            this.with_async(node.sig.asyncness.is_some(), |this| {
                syn::visit::visit_trait_item_fn(this, node);
            });
        });
    }

    fn visit_item_struct(&mut self, node: &'ast syn::ItemStruct) {
        let name = node.ident.to_string();
        let visibility = visibility_of(&node.vis);
        self.record(
            Kind::Struct,
            &name,
            node.ident.span(),
            visibility,
            &node.attrs,
        );
        syn::visit::visit_item_struct(self, node);
    }

    fn visit_item_enum(&mut self, node: &'ast syn::ItemEnum) {
        let name = node.ident.to_string();
        let visibility = visibility_of(&node.vis);
        self.record(
            Kind::Enum,
            &name,
            node.ident.span(),
            visibility,
            &node.attrs,
        );
        syn::visit::visit_item_enum(self, node);
    }

    fn visit_item_trait(&mut self, node: &'ast syn::ItemTrait) {
        let name = node.ident.to_string();
        let visibility = visibility_of(&node.vis);
        let item = self.record(
            Kind::Trait,
            &name,
            node.ident.span(),
            visibility,
            &node.attrs,
        );
        self.inside(item, name, |this| syn::visit::visit_item_trait(this, node));
    }

    fn visit_item_impl(&mut self, node: &'ast syn::ItemImpl) {
        let implemented = node
            .trait_
            .as_ref()
            .map(|(_, path, _)| path.to_token_stream().to_string());
        let target = node.self_ty.to_token_stream().to_string();
        let header = match &implemented {
            Some(name) => format!("impl {name} for {target}"),
            None => format!("impl {target}"),
        };
        let kind = Kind::Impl {
            of: implemented,
            target,
        };
        if let Some(word) = &node.unsafety {
            self.unsafe_code(line_of(word.span), false);
        }
        let at = node.impl_token.span;
        let item = self.record(kind, &header, at, Visibility::Inherited, &node.attrs);
        self.inside(item, header, |this| syn::visit::visit_item_impl(this, node));
    }

    fn visit_item_use(&mut self, node: &'ast syn::ItemUse) {
        let mut paths = Vec::new();
        imported_paths(&node.tree, &[], &mut paths);
        let in_test_scope = self.in_test_scope;
        let home = self.home;
        self.facts
            .uses
            .extend(paths.into_iter().map(|(path, name)| Use {
                path,
                name,
                from_outside: node.leading_colon.is_some(),
                visibility: visibility_of(&node.vis),
                hidden: is_hidden(&node.attrs),
                home,
                in_test_scope,
            }));
        syn::visit::visit_item_use(self, node);
    }

    fn visit_item_foreign_mod(&mut self, node: &'ast syn::ItemForeignMod) {
        for item in &node.items {
            if let syn::ForeignItem::Fn(function) = item {
                let in_test_scope = self.in_test_scope || is_test_gated(&function.attrs);
                self.facts.foreign.push(ForeignFunction {
                    visibility: visibility_of(&function.vis),
                    home: self.home,
                    in_test_scope,
                    ..unsafety::taken(function, node)
                });
            }
        }
        syn::visit::visit_item_foreign_mod(self, node);
    }

    fn visit_item_static(&mut self, node: &'ast syn::ItemStatic) {
        if matches!(node.mutability, syn::StaticMutability::Mut(_)) {
            self.facts.mutable_statics.push(MutableStatic {
                name: node.ident.to_string(),
                line: line_of(node.ident.span()),
                visibility: visibility_of(&node.vis),
                home: self.home,
                in_test_scope: self.in_test_scope,
            });
        }
        syn::visit::visit_item_static(self, node);
    }

    fn visit_expr_unsafe(&mut self, node: &'ast syn::ExprUnsafe) {
        let line = line_of(node.unsafe_token.span);
        self.unsafe_code(line, unsafety::is_about_environment(&node.block));
        syn::visit::visit_expr_unsafe(self, node);
    }

    fn visit_expr_async(&mut self, node: &'ast syn::ExprAsync) {
        self.with_async(true, |this| syn::visit::visit_expr_async(this, node));
    }

    fn visit_expr_closure(&mut self, node: &'ast syn::ExprClosure) {
        self.with_async(node.asyncness.is_some(), |this| {
            syn::visit::visit_expr_closure(this, node);
        });
    }

    fn visit_block(&mut self, node: &'ast syn::Block) {
        self.at_home(Home::Block, |this| syn::visit::visit_block(this, node));
    }

    fn visit_expr_method_call(&mut self, node: &'ast syn::ExprMethodCall) {
        self.facts.calls.push(Call {
            name: node.method.to_string(),
            full: format!("{}.{}", node.receiver.to_token_stream(), node.method).replace(' ', ""),
            is_method: true,
            receiver: if self.in_test_scope {
                Origin::of(&node.receiver)
            } else {
                Origin::Unknown
            },
            locals_before: self.facts.locals.len(),
            line: line_of(node.method.span()),
            in_item: self.current_item(),
            in_async: self.in_async,
            in_test_scope: self.in_test_scope,
            message: (node.method == "expect").then(|| node.args.to_token_stream().to_string()),
        });
        syn::visit::visit_expr_method_call(self, node);
    }

    fn visit_expr_call(&mut self, node: &'ast syn::ExprCall) {
        if let syn::Expr::Path(path) = node.func.as_ref() {
            let (name, line) = last_segment(&path.path);
            self.facts.calls.push(Call {
                name,
                full: path.path.to_token_stream().to_string().replace(' ', ""),
                is_method: false,
                receiver: Origin::Unknown,
                locals_before: self.facts.locals.len(),
                line,
                in_item: self.current_item(),
                in_async: self.in_async,
                in_test_scope: self.in_test_scope,
                message: None,
            });
        }
        syn::visit::visit_expr_call(self, node);
    }

    // A name is there only after the value that it is for.
    fn visit_local(&mut self, node: &'ast syn::Local) {
        let origin = node
            .init
            .as_ref()
            .map_or(Origin::Unknown, |init| Origin::of(&init.expr));
        if let Some(init) = &node.init {
            self.visit_local_init(init);
        }
        self.bind(&node.pat, origin);
    }

    fn visit_expr_let(&mut self, node: &'ast syn::ExprLet) {
        self.visit_expr(&node.expr);
        self.bind(&node.pat, Origin::Unknown);
    }

    fn visit_expr_for_loop(&mut self, node: &'ast syn::ExprForLoop) {
        self.visit_expr(&node.expr);
        self.bind(&node.pat, Origin::Unknown);
        self.visit_block(&node.body);
    }

    /// A parameter of a function or a closure, with its type.
    fn visit_pat_type(&mut self, node: &'ast syn::PatType) {
        self.bind(&node.pat, Origin::of_type(&node.ty));
        self.visit_type(&node.ty);
    }

    fn visit_pat_ident(&mut self, node: &'ast syn::PatIdent) {
        self.name(&node.ident, Origin::Unknown);
        syn::visit::visit_pat_ident(self, node);
    }

    fn visit_expr_try(&mut self, node: &'ast syn::ExprTry) {
        if self.in_test_scope {
            self.facts.tries.push(self.current_item());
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
        let (name, line) = last_segment(&node.path);
        self.facts.macros.push(MacroCall {
            name,
            line,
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

#[cfg(test)]
mod tests {
    use super::super::{FileFacts, Home, Item, Kind, Visibility};
    use super::{file_facts, Modules};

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
    fn an_import_says_who_can_use_its_name() {
        let facts = facts("pub use a::{B, C}; pub(crate) use ::d; #[doc(hidden)] use e;");
        let shown: Vec<_> = facts
            .uses
            .iter()
            .map(|import| (import.visibility, import.from_outside, import.hidden))
            .collect();
        assert_eq!(
            shown,
            [
                (Visibility::Public, false, false),
                (Visibility::Public, false, false),
                (Visibility::Restricted, true, false),
                (Visibility::Inherited, false, true),
            ]
        );
    }

    #[test]
    fn a_definition_knows_what_it_is_directly_inside_of() {
        let facts = facts(
            "mod a { use b::c; struct D; impl D { fn e() { use b::f; fn g() {} } } }
             const _: () = { struct H; };
             struct I;",
        );
        let items: Vec<(&str, Home)> = facts
            .items
            .iter()
            .map(|item| (&*item.name, item.home))
            .collect();
        assert_eq!(
            items,
            [
                ("a", Home::File),
                ("D", Home::Item(0)),
                ("impl D", Home::Item(0)),
                ("e", Home::Item(2)),
                ("g", Home::Block),
                ("H", Home::Block),
                ("I", Home::File),
            ]
        );
        let uses: Vec<Home> = facts.uses.iter().map(|import| import.home).collect();
        assert_eq!(uses, [Home::Item(0), Home::Block]);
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
        let body = |item: &Item| match &item.kind {
            Kind::Function { body, .. } => (
                body.end_line,
                body.tail.clone(),
                body.empty_signature.clone(),
            ),
            _ => panic!("{} is not a function", item.name),
        };
        assert_eq!(
            body(&facts.items[0]),
            (4, Some("last ()".to_string()), None)
        );
        assert_eq!(facts.tries, ["gated"]);
        assert_eq!(
            body(&facts.items[1]),
            (5, None, Some("fn is_send < T : Send > ()".to_string()))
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
