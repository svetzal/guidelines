//! What unsafe code and the border with other languages look like in syntax.

use syn::spanned::Spanned;
use syn::visit::Visit;

use super::{ForeignFunction, Home, Visibility};

/// A function in an `extern` block. The caller says where it is and who can name it.
pub fn taken(function: &syn::ForeignItemFn, block: &syn::ItemForeignMod) -> ForeignFunction {
    ForeignFunction {
        starts: [start(function.span()), start(block.span())],
        ..border(
            &function.sig,
            false,
            has_doc(&function.attrs) || has_doc(&block.attrs),
        )
    }
}

/// A function that has a name for other languages. The caller says where it is and who can
/// name it.
pub fn offered(signature: &syn::Signature, attrs: &[syn::Attribute]) -> Option<ForeignFunction> {
    let names = ["no_mangle", "export_name"];
    let is_named = attrs.iter().any(|attr| match &attr.meta {
        // `#[unsafe(no_mangle)]`
        syn::Meta::List(list) if list.path.is_ident("unsafe") => {
            let inner = list.tokens.to_string();
            names.iter().any(|name| inner.starts_with(name))
        }
        meta => names.iter().any(|name| meta.path().is_ident(name)),
    });
    let line = attrs.first().map_or(signature.span(), Spanned::span);
    (is_named && signature.abi.is_some()).then(|| ForeignFunction {
        starts: [start(line); 2],
        ..border(signature, true, has_doc(attrs))
    })
}

fn border(signature: &syn::Signature, is_offered: bool, is_documented: bool) -> ForeignFunction {
    let mut pointers = Pointers(false);
    pointers.visit_signature(signature);
    let line = start(signature.ident.span());
    ForeignFunction {
        name: signature.ident.to_string(),
        line,
        is_offered,
        has_pointers: pointers.0,
        is_documented,
        starts: [line; 2],
        visibility: Visibility::Inherited,
        home: Home::File,
        in_test_scope: false,
    }
}

fn start(span: proc_macro2::Span) -> usize {
    span.start().line
}

fn has_doc(attrs: &[syn::Attribute]) -> bool {
    attrs.iter().any(|attr| attr.path().is_ident("doc"))
}

struct Pointers(bool);

impl<'ast> Visit<'ast> for Pointers {
    fn visit_type_ptr(&mut self, _: &'ast syn::TypePtr) {
        self.0 = true;
    }
}

/// Does an unsafe block set or remove variables of the environment, and nothing that reads
/// or writes memory by itself?
pub fn is_about_environment(block: &syn::Block) -> bool {
    let mut seen = Seen::default();
    seen.visit_block(block);
    seen.changes_environment && !seen.does_more
}

#[derive(Default)]
struct Seen {
    changes_environment: bool,
    does_more: bool,
}

impl<'ast> Visit<'ast> for Seen {
    fn visit_expr_call(&mut self, node: &'ast syn::ExprCall) {
        if let syn::Expr::Path(path) = node.func.as_ref() {
            let name = path.path.segments.last().map(|last| last.ident.to_string());
            let name = name.unwrap_or_default();
            if matches!(name.as_str(), "set_var" | "remove_var") {
                self.changes_environment = true;
            } else if !name.starts_with(char::is_uppercase) && name != "from" && name != "new" {
                self.does_more = true;
            }
        }
        syn::visit::visit_expr_call(self, node);
    }

    fn visit_expr_method_call(&mut self, node: &'ast syn::ExprMethodCall) {
        self.does_more |= node.method.to_string().contains("unchecked");
        syn::visit::visit_expr_method_call(self, node);
    }

    fn visit_expr_unary(&mut self, node: &'ast syn::ExprUnary) {
        self.does_more |= matches!(node.op, syn::UnOp::Deref(_));
        syn::visit::visit_expr_unary(self, node);
    }

    fn visit_macro(&mut self, _: &'ast syn::Macro) {
        self.does_more = true;
    }
}

#[cfg(test)]
mod tests {
    use crate::testing::module;

    #[test]
    fn unsafe_code_is_found_in_each_form() {
        let source = "unsafe fn a() {}\nunsafe impl Send for A {}\nfn b() { unsafe { c(); } }
            fn d() { unsafe { std::env::set_var(\"A\", \"b\") } }
            fn e() { unsafe { std::env::set_var(\"A\", *p) } }
            #[cfg(test)] mod tests { fn f() { unsafe { c() } } }";
        let facts = module("src/lib.rs", source).facts;
        let found: Vec<_> = facts
            .unsafes
            .iter()
            .map(|it| (it.line, it.is_about_environment, it.in_test_scope))
            .collect();
        let expected = [
            (1, false, false),
            (2, false, false),
            (3, false, false),
            (4, true, false),
            (5, false, false),
            (6, false, true),
        ];
        assert_eq!(found, expected);
    }

    #[test]
    fn functions_at_the_border_are_found_on_both_sides() {
        let source = "unsafe extern \"C\" {
                fn a(p: *const u8) -> i32;
                /// Says how many.
                pub fn b() -> i32;
            }
            #[unsafe(no_mangle)]
            pub extern \"C\" fn c(p: *mut u8) {}
            #[no_mangle] extern \"C\" fn d() {}
            extern \"C\" fn e(p: *mut u8) {}";
        let facts = module("src/lib.rs", source).facts;
        let found: Vec<_> = facts
            .foreign
            .iter()
            .map(|it| (&*it.name, it.is_offered, it.has_pointers, it.is_documented))
            .collect();
        let expected = [
            ("a", false, true, false),
            ("b", false, false, true),
            ("c", true, true, false),
            ("d", true, false, false),
        ];
        assert_eq!(found, expected);
        assert_eq!(facts.foreign[0].starts, [2, 1]);
        assert_eq!(facts.foreign[2].starts, [6, 6]);
    }

    #[test]
    fn a_call_is_async_only_where_the_async_code_makes_it() {
        let source = "async fn a() { one(); blocking(|| two()); tasks(async { three() }); }
            fn b() { four(); run(async move || five()); }
            async fn c() { fn d() { six() } }";
        let facts = module("src/lib.rs", source).facts;
        let calls = facts.calls.iter().filter(|call| call.in_async);
        let mut found: Vec<&str> = calls.map(|call| call.name.as_str()).collect();
        found.sort_unstable();
        assert_eq!(found, ["blocking", "five", "one", "tasks", "three"]);
    }
}
