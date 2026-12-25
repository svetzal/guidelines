//! Writes JSON the way the verdicts of every pack are written: sorted keys, a space
//! after each comma and colon, and only ASCII.

use std::io;

use serde_json::Value;
use serde_json::ser::{Formatter, Serializer};

/// One JSON document, without a newline at the end.
pub fn document(value: &Value) -> Result<Vec<u8>, serde_json::Error> {
    let mut written = Vec::new();
    let mut serializer = Serializer::with_formatter(&mut written, Spaced);
    serde::Serialize::serialize(value, &mut serializer)?;
    Ok(written)
}

struct Spaced;

impl Formatter for Spaced {
    fn begin_array_value<W: ?Sized + io::Write>(
        &mut self,
        out: &mut W,
        first: bool,
    ) -> io::Result<()> {
        out.write_all(if first { b"" } else { b", " })
    }

    fn begin_object_key<W: ?Sized + io::Write>(
        &mut self,
        out: &mut W,
        first: bool,
    ) -> io::Result<()> {
        out.write_all(if first { b"" } else { b", " })
    }

    fn begin_object_value<W: ?Sized + io::Write>(&mut self, out: &mut W) -> io::Result<()> {
        out.write_all(b": ")
    }

    fn write_string_fragment<W: ?Sized + io::Write>(
        &mut self,
        out: &mut W,
        fragment: &str,
    ) -> io::Result<()> {
        for run in fragment.split_inclusive(|letter| !is_printable_ascii(letter)) {
            let plain = run.trim_end_matches(|letter| !is_printable_ascii(letter));
            out.write_all(plain.as_bytes())?;
            for unit in run[plain.len()..].encode_utf16() {
                write!(out, "\\u{unit:04x}")?;
            }
        }
        Ok(())
    }
}

/// DEL is the one ASCII control character that JSON lets through as it is.
fn is_printable_ascii(letter: char) -> bool {
    matches!(letter, ' '..='~')
}

#[cfg(test)]
mod tests {
    use super::document;
    use serde_json::json;

    fn written(value: &serde_json::Value) -> String {
        String::from_utf8(document(value).unwrap()).unwrap()
    }

    #[test]
    fn keys_are_sorted_and_spaced() {
        let value = json!({"b": [1, null, []], "a": {}, "_": true});
        assert_eq!(
            written(&value),
            r#"{"_": true, "a": {}, "b": [1, null, []]}"#
        );
    }

    #[test]
    fn everything_outside_ascii_is_escaped() {
        let value = json!("é\u{7f}\u{1f980}\"\\/\n\t\r\u{8}\u{c}\u{1b}~ü\u{e9}z");
        assert_eq!(
            written(&value),
            r#""\u00e9\u007f\ud83e\udd80\"\\/\n\t\r\b\f\u001b~\u00fc\u00e9z""#
        );
    }
}
