//! What the documentation of an item says about itself: whether it has a doctest, and
//! whether it is hidden.

use syn::punctuated::Punctuated;
use syn::{Meta, Token};

/// Does the documentation of an item have an example that rustdoc compiles?
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Doctest {
    /// It has one.
    Present,
    /// It has none.
    Absent,
    /// A part of it is not written in place, or is there in some builds only, and the
    /// rest has none.
    Unreadable,
}

/// Look for a doctest in the documentation among these attributes.
pub fn doctest(attrs: &[syn::Attribute]) -> Doctest {
    let mut lines = Vec::new();
    let mut is_whole = true;
    for (meta, is_conditional) in documentation(attrs) {
        let Meta::NameValue(pair) = meta else {
            continue;
        };
        match pair.value {
            syn::Expr::Lit(syn::ExprLit {
                lit: syn::Lit::Str(text),
                ..
            }) if !is_conditional => lines.extend(written_lines(&text.value())),
            _ => is_whole = false,
        }
    }
    if has_doctest(lines.iter().map(String::as_str)) {
        Doctest::Present
    } else if is_whole {
        Doctest::Absent
    } else {
        Doctest::Unreadable
    }
}

/// Is there a `#[doc(hidden)]` among these attributes? One that only some builds have
/// counts too.
pub fn is_hidden(attrs: &[syn::Attribute]) -> bool {
    documentation(attrs).iter().any(|(meta, _)| match meta {
        Meta::List(list) => list
            .parse_args_with(Punctuated::<Meta, Token![,]>::parse_terminated)
            .is_ok_and(|words| words.iter().any(|word| word.path().is_ident("hidden"))),
        _ => false,
    })
}

/// Every `doc` attribute, with whether it is inside a `cfg_attr`.
fn documentation(attrs: &[syn::Attribute]) -> Vec<(Meta, bool)> {
    let mut found = Vec::new();
    let mut waiting: Vec<(Meta, bool)> = attrs
        .iter()
        .rev()
        .map(|attr| (attr.meta.clone(), false))
        .collect();
    while let Some((meta, is_conditional)) = waiting.pop() {
        if meta.path().is_ident("doc") {
            found.push((meta, is_conditional));
        } else if let Meta::List(list) = &meta {
            if !list.path.is_ident("cfg_attr") {
                continue;
            }
            let inner = list.parse_args_with(Punctuated::<Meta, Token![,]>::parse_terminated);
            // The first one is the condition.
            waiting.extend(inner.into_iter().flatten().skip(1).map(|meta| (meta, true)));
        }
    }
    found
}

/// The lines of one comment, without the `*` that a `/** .. */` can have in front.
fn written_lines(text: &str) -> Vec<String> {
    let lines: Vec<&str> = text.lines().collect();
    let mut inner = lines
        .iter()
        .skip(1)
        .filter(|line| !line.trim().is_empty())
        .peekable();
    let is_starred = inner.peek().is_some() && inner.all(|line| line.trim_start().starts_with('*'));
    lines
        .into_iter()
        .map(|line| match line.trim_start().strip_prefix('*') {
            Some(rest) if is_starred => rest.to_string(),
            _ => line.to_string(),
        })
        .collect()
}

/// Is there a fenced block that rustdoc compiles as Rust?
fn has_doctest<'l>(lines: impl Iterator<Item = &'l str>) -> bool {
    let mut open: Option<Fence<'_>> = None;
    for line in lines {
        let Some(fence) = Fence::of(line) else {
            continue;
        };
        match &open {
            None if fence.opens() => {
                if is_compiled(fence.info) {
                    return true;
                }
                open = Some(fence);
            }
            Some(opening) if fence.closes(opening) => open = None,
            _ => {}
        }
    }
    false
}

/// A line that starts with three or more backticks or tildes.
struct Fence<'l> {
    mark: char,
    length: usize,
    indent: usize,
    /// What comes after the marks.
    info: &'l str,
}

impl<'l> Fence<'l> {
    fn of(line: &'l str) -> Option<Self> {
        let text = line.trim_start();
        let mark = text.chars().next().filter(|mark| "`~".contains(*mark))?;
        let info = text.trim_start_matches(mark);
        let length = text.len() - info.len();
        (length >= 3).then(|| Self {
            mark,
            length,
            indent: line.len() - text.len(),
            info: info.trim(),
        })
    }

    /// Text such as `` ```a``` `` is code in a line, and opens nothing.
    fn opens(&self) -> bool {
        self.mark == '~' || !self.info.contains('`')
    }

    fn closes(&self, opening: &Fence<'_>) -> bool {
        self.mark == opening.mark
            && self.length >= opening.length
            && self.info.is_empty()
            && self.indent < opening.indent + 4
    }
}

/// Does rustdoc compile a block with this after its opening fence?
fn is_compiled(info: &str) -> bool {
    info.split([',', ' ', '\t'])
        .filter(|tag| !tag.is_empty())
        .all(|tag| {
            let is_edition =
                |year: &str| year.len() == 4 && year.bytes().all(|b| b.is_ascii_digit());
            matches!(
                tag,
                "rust" | "no_run" | "should_panic" | "standalone_crate" | "test_harness"
            ) || tag.strip_prefix("edition").is_some_and(is_edition)
                || tag
                    .strip_prefix("ignore-")
                    .is_some_and(|target| !target.is_empty())
        })
}

#[cfg(test)]
mod tests {
    use super::{doctest, has_doctest, is_hidden, Doctest};

    fn attributes(source: &str) -> Vec<syn::Attribute> {
        let source = format!("{source}\nfn subject() {{}}");
        syn::parse_str::<syn::ItemFn>(&source).unwrap().attrs
    }

    fn found(source: &str) -> Doctest {
        doctest(&attributes(source))
    }

    #[test]
    fn a_block_that_rustdoc_compiles_is_a_doctest() {
        for tags in [
            "",
            "rust",
            "no_run",
            "should_panic",
            "edition2021",
            "standalone_crate",
            "test_harness",
            "ignore-windows",
            "rust,no_run",
            " rust, should_panic edition2024",
        ] {
            assert!(
                has_doctest(format!("```{tags}\na();\n```").lines()),
                "{tags}"
            );
            assert!(
                has_doctest(format!("~~~{tags}\na();\n~~~").lines()),
                "{tags}"
            );
        }
    }

    #[test]
    fn a_block_that_rustdoc_leaves_out_is_no_doctest() {
        for tags in [
            "ignore",
            "rust,ignore",
            "ignore-",
            "text",
            "toml",
            "compile_fail",
            "compile_fail,E0277",
            "rust,compile_fail",
            "edition",
            "Rust",
        ] {
            assert!(
                !has_doctest(format!("```{tags}\na();\n```").lines()),
                "{tags}"
            );
        }
    }

    #[test]
    fn a_closing_fence_opens_nothing() {
        assert!(!has_doctest("```text\na\n```\nWords.".lines()));
        assert!(has_doctest("```text\na\n```\n\n```\na();\n```".lines()));
    }

    #[test]
    fn only_a_fence_of_the_same_kind_and_length_closes_a_block() {
        for text in [
            "````text\n```\na();\n```\n````",
            "~~~text\n```\na();\n```\n~~~",
            "```text\n~~~\na();\n~~~\n```",
            "```text\n```rust\na();\n```",
            "```text\n    ```\n```",
        ] {
            assert!(!has_doctest(text.lines()), "{text}");
        }
        assert!(has_doctest("```text\na\n`````\n```\na();\n```".lines()));
    }

    #[test]
    fn code_inside_a_line_is_no_block() {
        assert!(!has_doctest("```a``` is code.\n``\n`a`".lines()));
    }

    #[test]
    fn a_block_in_a_list_or_without_an_end_is_a_doctest() {
        assert!(has_doctest(
            "1.  One:\n\n    ```\n    a();\n    ```".lines()
        ));
        assert!(has_doctest("```\na();".lines()));
    }

    #[test]
    fn every_way_to_write_a_comment_is_read() {
        for source in [
            "/// Words.\n///\n/// ```\n/// a();\n/// ```",
            "/** Words.\n * ```\n * a();\n * ```\n */",
            "/**\nWords.\n```\na();\n```\n*/",
            "#[doc = \"```\\na();\\n```\"]",
        ] {
            assert_eq!(found(source), Doctest::Present, "{source}");
        }
        assert_eq!(found("/// Words."), Doctest::Absent);
        assert_eq!(found("// ```"), Doctest::Absent);
    }

    #[test]
    fn documentation_that_is_not_written_in_place_cannot_be_read() {
        for source in [
            "#[doc = include_str!(\"a.md\")]",
            "/// Words.\n#[doc = concat!(\"a\", \"b\")]",
            "#[cfg_attr(unix, doc = \"```\\na();\\n```\")]",
        ] {
            assert_eq!(found(source), Doctest::Unreadable, "{source}");
        }
        assert_eq!(
            found("#[doc = include_str!(\"a.md\")]\n/// ```\n/// a();\n/// ```"),
            Doctest::Present
        );
        assert_eq!(
            found("#[cfg_attr(docsrs, doc(cfg(unix)))]"),
            Doctest::Absent
        );
    }

    #[test]
    fn an_item_can_be_hidden_in_every_build_or_in_some() {
        for source in [
            "#[doc(hidden)]",
            "#[doc(alias = \"b\", hidden)]",
            "#[cfg_attr(docsrs, doc(hidden))]",
        ] {
            assert!(is_hidden(&attributes(source)), "{source}");
        }
        for source in [
            "/// hidden",
            "#[doc(inline)]",
            "#[cfg_attr(docsrs, hidden)]",
        ] {
            assert!(!is_hidden(&attributes(source)), "{source}");
        }
    }
}
