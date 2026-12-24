//! Labels.

/// The text of a label, up to its first zero.
#[must_use]
pub fn text(label: &[u8]) -> &str {
    let end = label.iter().position(|byte| !byte.is_ascii() || *byte == 0);
    let text = &label[..end.unwrap_or(label.len())];
    // SAFETY: every byte in front of `end` is ASCII, checked above.
    unsafe { std::str::from_utf8_unchecked(text) }
}

#[cfg(test)]
mod tests {
    use super::text;

    #[test]
    fn a_label_ends_at_a_zero() {
        assert_eq!(text(b"box\0\0"), "box");
    }
}
