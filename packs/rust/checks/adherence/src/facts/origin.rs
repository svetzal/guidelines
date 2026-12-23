//! Where a value comes from, as far as the expression for it says.

use quote::ToTokens;

/// Where a value comes from.
#[derive(Clone, Debug, PartialEq, Eq)]
pub enum Origin {
    /// It has this type, written without spaces: `&World` or `common::World`.
    Type(String),
    /// Calling this path gives it: `World::new`. A struct can be made in this way too.
    Call(String),
    /// Calling a method on another value gives it.
    Method {
        /// Where the other value comes from.
        receiver: Box<Origin>,
        /// The name of the method.
        name: String,
    },
    /// It is the value with this name, or the constant or the unit struct.
    Name(String),
    /// Something else, and nothing is said about it.
    Unknown,
}

impl Origin {
    /// Where the value of an expression comes from.
    pub fn of(value: &syn::Expr) -> Self {
        match value {
            syn::Expr::Path(path) => Self::Name(text(&path.path)),
            syn::Expr::Struct(made) => Self::Type(text(&made.path)),
            syn::Expr::Call(call) => match call.func.as_ref() {
                syn::Expr::Path(path) => Self::Call(text(&path.path)),
                _ => Self::Unknown,
            },
            syn::Expr::MethodCall(call) => Self::Method {
                receiver: Box::new(Self::of(&call.receiver)),
                name: call.method.to_string(),
            },
            syn::Expr::Reference(inner) => Self::of(&inner.expr),
            syn::Expr::Paren(inner) => Self::of(&inner.expr),
            syn::Expr::Await(inner) => Self::of(&inner.base),
            _ => Self::Unknown,
        }
    }

    /// A value of the type that this text writes.
    pub fn written(written: &str) -> Self {
        syn::parse_str(written).map_or(Self::Unknown, |written| Self::of_type(&written))
    }

    /// A value of this type.
    pub fn of_type(written: &syn::Type) -> Self {
        match written {
            syn::Type::Path(path) if path.qself.is_none() => Self::Type(text(&path.path)),
            syn::Type::Reference(inner) => Self::of_type(&inner.elem),
            syn::Type::Paren(inner) => Self::of_type(&inner.elem),
            _ => Self::Unknown,
        }
    }
}

fn text(path: &syn::Path) -> String {
    path.to_token_stream().to_string().replace(' ', "")
}

#[cfg(test)]
mod tests {
    use super::Origin;

    #[test]
    fn an_expression_says_where_its_value_comes_from() {
        let origin = |value: &str| Origin::of(&syn::parse_str(value).unwrap());
        let called = |path: &str| Origin::Call(path.to_string());
        assert_eq!(origin("world"), Origin::Name("world".into()));
        assert_eq!(
            origin("a::World { folder }"),
            Origin::Type("a::World".into())
        );
        assert_eq!(origin("&mut (World::new(1))"), called("World::new"));
        assert_eq!(origin("start().await"), called("start"));
        assert_eq!(
            origin("world().window()"),
            Origin::Method {
                receiver: Box::new(called("world")),
                name: "window".into()
            }
        );
        for value in ["1", "(make)(1)()", "world.folder", "*world"] {
            assert_eq!(origin(value), Origin::Unknown, "{value}");
        }
    }

    #[test]
    fn only_a_path_is_a_type_that_is_known() {
        let origin = |written: &str| Origin::of_type(&syn::parse_str(written).unwrap());
        let world = Origin::Type("World".into());
        assert_eq!(origin("World"), world);
        assert_eq!(origin("&'a mut (World)"), world);
        for written in ["impl Port", "&dyn Port", "[World]", "<A as B>::World"] {
            assert_eq!(origin(written), Origin::Unknown, "{written}");
        }
    }
}
