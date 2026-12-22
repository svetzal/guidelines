//! What a macro's arguments say, and which assertions claim only that a result
//! is an error.
//!
//! `syn` leaves the arguments of a macro as tokens. Most of what a test does sits
//! in such arguments, so they are parsed here as far as they are ordinary Rust.

use std::collections::BTreeMap;

use proc_macro2::{TokenStream, TokenTree};
use quote::ToTokens;
use syn::parse::{ParseStream, Parser};
use syn::punctuated::Punctuated;
use syn::spanned::Spanned;
use syn::visit::Visit;
use syn::{Expr, Token};

/// Macros whose arguments are code to produce, or text, and not code that runs.
const QUOTING: [&str; 6] = [
    "quote",
    "quote_spanned",
    "parse_quote",
    "macro_rules",
    "stringify",
    "concat",
];

/// One assertion that a result is an error: `assert!(x.is_err())`,
/// `assert!(!x.is_ok())`, `assert_eq!(x.is_err(), true)` or
/// `assert!(matches!(x, Err(_)))`.
#[derive(Debug, PartialEq)]
pub struct AssertedError {
    /// The line of the claim.
    pub line: usize,
    /// The path of the function that holds it.
    pub in_item: String,
    /// The expression the assertion is about.
    pub subject: String,
    /// The function or method that gave the result, looked up through `let` when
    /// the subject is a variable.
    pub given_by: Option<String>,
    /// Does the function use the same expression anywhere else? Other claims that
    /// it is `Ok` or `Err`, and the message of this assertion, do not count.
    pub used_elsewhere: bool,
}

/// What the arguments of a macro parse to.
pub enum Arguments {
    Expressions(Vec<Expr>),
    /// `matches!(subject, pattern if guard)`, and the `assert_matches!` forms.
    Match {
        subject: Box<Expr>,
        pattern: Box<syn::Pat>,
        rest: Vec<Expr>,
    },
    Statements(Vec<syn::Stmt>),
    /// Not ordinary Rust, or not code that runs.
    Opaque,
}

impl Arguments {
    /// Parse them as far as they are ordinary Rust.
    pub fn of(node: &syn::Macro) -> Self {
        let name = macro_name(node);
        if QUOTING.contains(&name.as_str()) {
            return Self::Opaque;
        }
        if name == "matches" || name.ends_with("assert_matches") {
            return match_arguments
                .parse2(node.tokens.clone())
                .unwrap_or(Self::Opaque);
        }
        let expressions = Punctuated::<Expr, Token![,]>::parse_terminated;
        if let Ok(found) = expressions.parse2(node.tokens.clone()) {
            return Self::Expressions(found.into_iter().collect());
        }
        syn::Block::parse_within
            .parse2(node.tokens.clone())
            .map_or(Self::Opaque, Self::Statements)
    }

    /// Visit everything that parsed.
    pub fn visit(&self, visitor: &mut impl for<'ast> Visit<'ast>) {
        match self {
            Self::Expressions(found) => {
                for expression in found {
                    visitor.visit_expr(expression);
                }
            }
            Self::Match {
                subject,
                pattern,
                rest,
            } => {
                visitor.visit_expr(subject);
                visitor.visit_pat(pattern);
                for expression in rest {
                    visitor.visit_expr(expression);
                }
            }
            Self::Statements(found) => {
                for statement in found {
                    visitor.visit_stmt(statement);
                }
            }
            Self::Opaque => {}
        }
    }
}

fn match_arguments(input: ParseStream) -> syn::Result<Arguments> {
    let subject = input.parse()?;
    input.parse::<Token![,]>()?;
    let pattern = syn::Pat::parse_multi_with_leading_vert(input)?;
    let mut rest = Vec::new();
    if input.peek(Token![if]) {
        input.parse::<Token![if]>()?;
        rest.push(input.parse()?);
    }
    if input.peek(Token![,]) {
        input.parse::<Token![,]>()?;
        rest.extend(Punctuated::<Expr, Token![,]>::parse_terminated(input)?);
    }
    Ok(Arguments::Match {
        subject: Box::new(subject),
        pattern: Box::new(pattern),
        rest,
    })
}

/// Every assertion in one function body that claims only that a result is an
/// error.
pub fn asserted_errors(body: &syn::Block, in_item: &str) -> Vec<AssertedError> {
    let mut reader = BodyReader::default();
    reader.visit_block(body);
    let BodyReader {
        mut errors, used, ..
    } = reader;
    for error in &mut errors {
        error.in_item = in_item.to_string();
        error.used_elsewhere = used.contains(&error.subject);
    }
    errors
}

#[derive(Default)]
struct BodyReader {
    errors: Vec<AssertedError>,
    /// The text of every expression used outside a claim of `Ok` or `Err`.
    used: Vec<String>,
    /// What gave each variable its latest value.
    given: BTreeMap<String, String>,
}

impl BodyReader {
    /// Read one asserted condition. True when a part of it claims `Ok` or `Err`.
    fn condition(&mut self, expression: &Expr) -> bool {
        if let Expr::Binary(binary) = expression {
            if matches!(binary.op, syn::BinOp::And(_)) {
                let left = self.condition(&binary.left);
                return self.condition(&binary.right) || left;
            }
        }
        let Some((subject, is_error)) = claim(expression) else {
            self.visit_expr(expression);
            return false;
        };
        if is_error {
            self.record(&subject, expression);
        }
        true
    }

    fn record(&mut self, subject: &Expr, at: &Expr) {
        self.errors.push(AssertedError {
            line: at.span().start().line,
            in_item: String::new(),
            subject: text(subject),
            given_by: self.giver(subject),
            used_elsewhere: false,
        });
    }

    fn giver(&self, expression: &Expr) -> Option<String> {
        match bare(expression) {
            Expr::Call(call) => Some(text(&call.func)),
            Expr::MethodCall(call) => Some(call.method.to_string()),
            Expr::Path(path) => self.given.get(&text(path)).cloned(),
            Expr::Await(awaited) => self.giver(&awaited.base),
            _ => None,
        }
    }

    fn assertion(&mut self, name: &str, arguments: &Arguments) -> bool {
        match arguments {
            Arguments::Expressions(found) if name == "assert" => {
                found.first().is_some_and(|first| self.condition(first))
            }
            Arguments::Expressions(found) if name == "assert_eq" || name == "assert_ne" => {
                let [left, right, ..] = found.as_slice() else {
                    return false;
                };
                let Some((claimed, value)) = compared(left, right) else {
                    return false;
                };
                let Some((subject, is_error)) = claim(claimed) else {
                    return false;
                };
                if is_error == (value == (name == "assert_eq")) {
                    self.record(&subject, claimed);
                }
                true
            }
            Arguments::Match {
                subject, pattern, ..
            } if name == "assert_matches" => {
                let Some(is_error) = any_content(pattern) else {
                    return false;
                };
                if is_error {
                    self.record(bare(subject), subject);
                }
                true
            }
            _ => false,
        }
    }
}

impl<'ast> Visit<'ast> for BodyReader {
    /// A function inside this one is read on its own.
    fn visit_item(&mut self, _: &'ast syn::Item) {}

    fn visit_expr(&mut self, node: &'ast Expr) {
        self.used.push(text(node));
        syn::visit::visit_expr(self, node);
    }

    fn visit_local(&mut self, node: &'ast syn::Local) {
        syn::visit::visit_local(self, node);
        let pattern = match &node.pat {
            syn::Pat::Type(typed) => &typed.pat,
            pattern => pattern,
        };
        if let (syn::Pat::Ident(name), Some(init)) = (pattern, &node.init) {
            let name = name.ident.to_string();
            match self.giver(&init.expr) {
                Some(giver) => self.given.insert(name, giver),
                None => self.given.remove(&name),
            };
        }
    }

    fn visit_macro(&mut self, node: &'ast syn::Macro) {
        let arguments = Arguments::of(node);
        if self.assertion(&macro_name(node), &arguments) {
            return;
        }
        // A format string names variables too: `format!("{result:?}")`.
        names_in(node.tokens.clone(), &mut self.used);
        arguments.visit(self);
    }
}

/// The subject of a claim that a result is `Err` or `Ok`, and which of the two.
fn claim(expression: &Expr) -> Option<(Expr, bool)> {
    match expression {
        Expr::Paren(inner) => claim(&inner.expr),
        Expr::Unary(unary) if matches!(unary.op, syn::UnOp::Not(_)) => {
            claim(&unary.expr).map(|(subject, is_error)| (subject, !is_error))
        }
        Expr::MethodCall(call) if call.method == "is_err" || call.method == "is_ok" => {
            Some((bare(&call.receiver).clone(), call.method == "is_err"))
        }
        Expr::Macro(inner) if macro_name(&inner.mac) == "matches" => {
            let Arguments::Match {
                subject,
                pattern,
                rest,
            } = Arguments::of(&inner.mac)
            else {
                return None;
            };
            let is_error = any_content(&pattern).filter(|_| rest.is_empty())?;
            Some((bare(&subject).clone(), is_error))
        }
        _ => None,
    }
}

/// For `Err(_)` and `Ok(_)`, whatever they hold: is it `Err`?
fn any_content(pattern: &syn::Pat) -> Option<bool> {
    let syn::Pat::TupleStruct(pattern) = pattern else {
        return None;
    };
    let name = pattern.path.segments.last()?.ident.to_string();
    let open = pattern
        .elems
        .iter()
        .all(|held| matches!(held, syn::Pat::Wild(_) | syn::Pat::Rest(_)));
    (open && (name == "Err" || name == "Ok")).then_some(name == "Err")
}

/// The expression compared with a literal `true` or `false`, and the literal.
fn compared<'e>(left: &'e Expr, right: &'e Expr) -> Option<(&'e Expr, bool)> {
    let literal = |expression: &Expr| match expression {
        Expr::Lit(syn::ExprLit {
            lit: syn::Lit::Bool(value),
            ..
        }) => Some(value.value),
        _ => None,
    };
    literal(right)
        .map(|value| (left, value))
        .or_else(|| literal(left).map(|value| (right, value)))
}

/// The expression without the borrows and brackets around it.
fn bare(expression: &Expr) -> &Expr {
    match expression {
        Expr::Paren(inner) => bare(&inner.expr),
        Expr::Reference(inner) => bare(&inner.expr),
        Expr::MethodCall(call) if call.method == "as_ref" => bare(&call.receiver),
        _ => expression,
    }
}

fn names_in(tokens: TokenStream, names: &mut Vec<String>) {
    for token in tokens {
        match token {
            TokenTree::Ident(name) => names.push(name.to_string()),
            TokenTree::Group(group) => names_in(group.stream(), names),
            TokenTree::Literal(literal) => {
                names.extend(literal.to_string().split('{').skip(1).map(|after| {
                    after
                        .chars()
                        .take_while(|letter| letter.is_alphanumeric() || *letter == '_')
                        .collect()
                }));
            }
            TokenTree::Punct(_) => {}
        }
    }
}

fn macro_name(node: &syn::Macro) -> String {
    node.path
        .segments
        .last()
        .map(|segment| segment.ident.to_string())
        .unwrap_or_default()
}

fn text(node: &impl ToTokens) -> String {
    node.to_token_stream().to_string().replace(' ', "")
}

#[cfg(test)]
mod tests {
    use super::{asserted_errors, AssertedError};

    fn errors(body: &str) -> Vec<AssertedError> {
        asserted_errors(&syn::parse_str(&format!("{{ {body} }}")).unwrap(), "t")
    }

    #[test]
    fn each_way_to_claim_only_an_error_is_read() {
        for claim in [
            "assert!(subject.is_err());",
            "assert!((&subject).is_err(), \"why: {subject:?}\");",
            "assert!(!subject.is_ok());",
            "assert!(ready && subject.is_err());",
            "assert!(subject.as_ref().is_err());",
            "assert_eq!(subject.is_err(), true);",
            "assert_eq!(false, subject.is_ok(), \"why\");",
            "assert_ne!(subject.is_ok(), true);",
            "assert!(matches!(subject, Err(_)));",
            "assert!(matches!(subject, Err(..)), \"{subject:?}\");",
            "assert_matches!(subject, Err(_));",
            "std::assert!(subject.is_err());",
        ] {
            let found = errors(claim);
            assert_eq!(found.len(), 1, "{claim}");
            assert_eq!(found[0].subject, "subject", "{claim}");
            assert!(!found[0].used_elsewhere, "{claim}");
        }
    }

    #[test]
    fn other_claims_are_not_read_as_an_error() {
        for claim in [
            "assert!(!subject.is_err());",
            "assert!(subject.is_ok());",
            "assert_eq!(subject.is_err(), expected);",
            "assert_eq!(subject.is_err(), false);",
            "assert!(subject.is_err() || done);",
            "assert!(matches!(subject, Err(Failure::Empty)));",
            "assert!(matches!(subject, Err(_) if done));",
            "assert!(matches!(subject, Ok(_)));",
            "let failed = subject.is_err();",
        ] {
            assert_eq!(errors(claim), [], "{claim}");
        }
    }

    #[test]
    fn a_second_use_of_the_subject_is_seen() {
        for rest in [
            "subject.unwrap_err();",
            "match subject { Err(error) => check(error), Ok(_) => {} }",
            "if let Err(error) = &subject { check(error) }",
            "assert_eq!(subject, Err(Failure::Empty));",
            "let shown = format!(\"{subject:?}\");",
            "custom!(subject => Empty);",
        ] {
            let found = errors(&format!("assert!(subject.is_err()); {rest}"));
            assert!(found[0].used_elsewhere, "{rest}");
        }
        let unrelated = errors("assert!(subject.is_err()); assert!(subject.is_ok()); other();");
        assert!(!unrelated[0].used_elsewhere);
    }

    #[test]
    fn the_giver_of_a_result_is_found_through_a_variable() {
        let givers = |body: &str| errors(body)[0].given_by.clone();
        for body in [
            "assert!(parse(\"\").is_err());",
            "let result = parse(\"\"); assert!(result.is_err());",
            "let result: Result<u8, E> = parse(\"\").await; assert!(result.is_err());",
        ] {
            assert_eq!(givers(body).as_deref(), Some("parse"), "{body}");
        }
        assert_eq!(
            givers("assert!(channel.try_recv().is_err());").as_deref(),
            Some("try_recv")
        );
        assert_eq!(givers("assert!(result.is_err());"), None);
    }
}
