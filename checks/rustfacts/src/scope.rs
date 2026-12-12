//! Which attributes put code in test scope.

use syn::punctuated::Punctuated;
use syn::{Meta, Token};

/// Is code carrying these attributes compiled only for tests?
///
/// True for `#[cfg(...)]` with a predicate that needs the test build, and for a
/// test function (`#[test]`, `#[tokio::test]`), which the compiler drops from
/// every other build.
pub fn is_test_gated(attrs: &[syn::Attribute]) -> bool {
    attrs.iter().any(|attr| {
        if attr.path().is_ident("cfg") {
            attr.parse_args::<Meta>()
                .is_ok_and(|predicate| needs_test(&predicate, false))
        } else {
            attr.path()
                .segments
                .last()
                .is_some_and(|segment| segment.ident == "test")
        }
    })
}

/// Can this predicate hold only in a test build? With `negated`, the question
/// is asked of its opposite, so `not(not(test))` needs a test build and
/// `not(test)` does not.
fn needs_test(predicate: &Meta, negated: bool) -> bool {
    match predicate {
        Meta::Path(path) => !negated && (path.is_ident("test") || path.is_ident("doctest")),
        Meta::NameValue(pair) => {
            !negated && pair.path.is_ident("feature") && names_test_support(&pair.value)
        }
        Meta::List(list) => {
            let Ok(operands) =
                list.parse_args_with(Punctuated::<Meta, Token![,]>::parse_terminated)
            else {
                return false;
            };
            let mut operands = operands.iter();
            if list.path.is_ident("not") {
                return operands.any(|operand| needs_test(operand, !negated));
            }
            // Negating swaps the two: not(any(a, b)) is all(not(a), not(b)).
            let every_operand_holds = list.path.is_ident("all") != negated;
            if every_operand_holds {
                operands.any(|operand| needs_test(operand, negated))
            } else {
                operands.len() > 0 && operands.all(|operand| needs_test(operand, negated))
            }
        }
    }
}

/// Does this feature exist to share test code, as `test-support` does? Any other
/// feature can be on in a shipped build, so `any(test, feature = "std")` is
/// production code.
fn names_test_support(value: &syn::Expr) -> bool {
    let syn::Expr::Lit(syn::ExprLit {
        lit: syn::Lit::Str(feature),
        ..
    }) = value
    else {
        return false;
    };
    feature
        .value()
        .split(['-', '_'])
        .any(|word| matches!(word, "test" | "tests" | "testing"))
}

#[cfg(test)]
mod tests {
    use super::is_test_gated;

    fn gated(attribute: &str) -> bool {
        let item: syn::ItemFn = syn::parse_str(&format!("{attribute} fn subject() {{}}")).unwrap();
        is_test_gated(&item.attrs)
    }

    #[test]
    fn predicates_that_need_a_test_build_are_test_scope() {
        for attribute in [
            "#[cfg(test)]",
            "#[cfg(all(test, unix))]",
            "#[cfg(all(unix, any(test, doctest)))]",
            "#[cfg(any(test, feature = \"test-support\"))]",
            "#[cfg(any(test, feature = \"testing\"))]",
            "#[cfg(not(not(test)))]",
            "#[cfg(not(any(not(test), windows)))]",
            "#[test]",
            "#[tokio::test(flavor = \"current_thread\")]",
        ] {
            assert!(gated(attribute), "{attribute}");
        }
    }

    #[test]
    fn predicates_that_can_hold_in_a_shipped_build_are_not_test_scope() {
        for attribute in [
            "",
            "#[cfg(not(test))]",
            "#[cfg(all(not(test), unix))]",
            "#[cfg(not(all(test, unix)))]",
            "#[cfg(any(test, unix))]",
            "#[cfg(any(test, feature = \"std\"))]",
            "#[cfg(feature = \"latest\")]",
            "#[cfg(any())]",
            "#[cfg_attr(test, derive(Debug))]",
            "#[inline]",
        ] {
            assert!(!gated(attribute), "{attribute}");
        }
    }
}
