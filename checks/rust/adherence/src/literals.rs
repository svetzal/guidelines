//! The string literals and comments in Rust source, or in token text.
//!
//! The end of a raw string depends on how it starts, which a regular expression of
//! the `regex` crate cannot say. So this reads them by hand.

use std::ops::Range;

/// One string literal.
struct Literal<'t> {
    /// Where it is, quotes included.
    span: Range<usize>,
    /// What is between its quotes, as written.
    content: &'t str,
}

/// The string literals in these tokens as one text, or `None` when there are none.
/// Layout inside a literal, such as `\n` or an escaped line end, is only a space.
pub fn literal_text(tokens: &str) -> Option<String> {
    let found = literals(tokens);
    if found.is_empty() {
        return None;
    }
    let contents: Vec<&str> = found.iter().map(|literal| literal.content).collect();
    let mut text = without_escaped_line_ends(&contents.join(" "));
    for layout in ["\\n", "\\r", "\\t"] {
        text = text.replace(layout, " ");
    }
    Some(text)
}

/// The tokens with nothing in their string literals.
pub fn with_empty_literals(tokens: &str) -> String {
    let spans = literals(tokens).into_iter().map(|literal| literal.span);
    replaced(tokens, spans, "\"\"")
}

/// Rust source with a space in place of each string and comment.
pub fn without_strings_and_comments(code: &str) -> String {
    let mut spans = Vec::new();
    let mut at = 0;
    while at < code.len() {
        match string_or_comment(code, at) {
            Some(end) => {
                spans.push(at..end);
                at = end;
            }
            None => at += 1,
        }
    }
    replaced(code, spans.into_iter(), " ")
}

fn literals(tokens: &str) -> Vec<Literal<'_>> {
    let mut found = Vec::new();
    let mut at = 0;
    while at < tokens.len() {
        match raw_string(tokens, at).or_else(|| quoted_string(tokens, at)) {
            Some(literal) => {
                at = literal.span.end;
                found.push(literal);
            }
            None => at += 1,
        }
    }
    found
}

/// The raw string whose `r` is at this byte.
fn raw_string(text: &str, at: usize) -> Option<Literal<'_>> {
    let bytes = text.as_bytes();
    if bytes[at] != b'r' {
        return None;
    }
    let hashes = bytes[at + 1..]
        .iter()
        .take_while(|byte| **byte == b'#')
        .count();
    let start = at + 1 + hashes + 1;
    if bytes.get(start - 1) != Some(&b'"') {
        return None;
    }
    let closing = format!("\"{}", "#".repeat(hashes));
    let content = &text[start..start + text[start..].find(&closing)?];
    Some(Literal {
        span: at..start + content.len() + closing.len(),
        content,
    })
}

/// The ordinary string whose first quote is at this byte.
fn quoted_string(text: &str, at: usize) -> Option<Literal<'_>> {
    let bytes = text.as_bytes();
    if bytes[at] != b'"' {
        return None;
    }
    let start = at + 1;
    let mut end = start;
    while *bytes.get(end)? != b'"' {
        end += if bytes[end] == b'\\' { 2 } else { 1 };
    }
    Some(Literal {
        span: at..end + 1,
        content: &text[start..end],
    })
}

/// The end of the string or the comment that starts at this byte.
fn string_or_comment(code: &str, at: usize) -> Option<usize> {
    let bytes = code.as_bytes();
    let string = match (bytes[at], bytes.get(at + 1)) {
        (b'b', Some(b'r')) => raw_string(code, at + 1),
        (b'r', _) => raw_string(code, at),
        (b'"', _) => quoted_string(code, at),
        (b'/', Some(b'/')) => {
            let length = code[at..].find('\n').unwrap_or(code.len() - at);
            return Some(at + length);
        }
        (b'/', Some(b'*')) => {
            let start = at + 2;
            return code[start..].find("*/").map(|length| start + length + 2);
        }
        _ => None,
    };
    string.map(|literal| literal.span.end)
}

fn replaced(text: &str, spans: impl Iterator<Item = Range<usize>>, with: &str) -> String {
    let mut result = String::with_capacity(text.len());
    let mut copied = 0;
    for span in spans {
        result.push_str(&text[copied..span.start]);
        result.push_str(with);
        copied = span.end;
    }
    result.push_str(&text[copied..]);
    result
}

fn without_escaped_line_ends(text: &str) -> String {
    let mut parts = text.split("\\\n");
    let mut result = parts.next().unwrap_or_default().to_string();
    for part in parts {
        result.push_str(part.trim_start());
    }
    result
}

#[cfg(test)]
mod tests {
    use super::{literal_text, with_empty_literals, without_strings_and_comments};

    #[test]
    fn the_text_of_every_kind_of_literal_is_read() {
        for (tokens, text) in [
            (r#""plain""#, "plain"),
            (r#""an \"inner\" quote""#, r#"an \"inner\" quote"#),
            (r##"r#"raw "inner" one"#"##, r#"raw "inner" one"#),
            (r#"r"raw \""#, r"raw \"),
            (r#""a" , "b""#, "a b"),
            (r#""one\ntwo""#, "one two"),
            ("\"one \\\n      two\"", "one two"),
            (r#""""#, ""),
            ("\"é\\\u{1f980}\"", "é\\\u{1f980}"),
        ] {
            assert_eq!(literal_text(tokens).as_deref(), Some(text), "{tokens}");
        }
    }

    #[test]
    fn tokens_without_a_whole_literal_have_no_text() {
        for tokens in ["", "REASON", "\"open", "r#\"open", "\"open\\", "r#match"] {
            assert_eq!(literal_text(tokens), None, "{tokens}");
        }
    }

    #[test]
    fn literals_can_be_emptied_in_place() {
        assert_eq!(
            with_empty_literals(r##"a = "x, y" , r#"z"# , b"##),
            r#"a = "" , "" , b"#
        );
    }

    #[test]
    fn code_is_left_when_strings_and_comments_are_taken_out() {
        assert_eq!(
            without_strings_and_comments(
                "a // b \"c\nd /* e\nf */ g \"h // i\" br#\"j\"# k / l /* open"
            ),
            "a  \nd   g     k / l /* open"
        );
    }
}
