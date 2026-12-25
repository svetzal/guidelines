//! Does a message say why the code cannot fail?

use std::sync::LazyLock;

use regex::Regex;

use crate::literals::literal_text;
use crate::words::{WORD, fixed, words};

pub(crate) static PLACEHOLDER: LazyLock<Regex> = LazyLock::new(|| fixed(r"\{[^{}]*\}"));

/// Says that this is a fault in the program, before it says what the fault is.
static BUG_LABEL: LazyLock<Regex> =
    LazyLock::new(|| fixed(r"(?i)^\s*(bug|ice|internal error|unreachable)\s*:\s*"));

static NAMES_A_FAILURE: LazyLock<Regex> = LazyLock::new(|| {
    fixed(&format!(
        "(?i)^[^{WORD}]*(failed|failure|failing|error|could not|couldn't|unable|invalid|missing\
         |no such|unexpected|unknown|unsupported|unrecogni[sz]ed|something went wrong)\
         ([^{WORD}]|$)"
    ))
});

static SAYS_CANNOT: LazyLock<Regex> = LazyLock::new(|| {
    fixed(&format!(
        "(?i)^[^{WORD}]*(cannot|can't|can not)([^{WORD}]|$)"
    ))
});

/// "cannot fail" and "cannot be empty" are reasons.
static SAYS_CANNOT_HAPPEN: LazyLock<Regex> = LazyLock::new(|| {
    fixed(&format!(
        "(?i)^[^{WORD}]*(cannot|can't|can not) (be|fail|happen|panic)([^{WORD}]|$)"
    ))
});

static ENDS_IN_A_FAILURE: LazyLock<Regex> = LazyLock::new(|| {
    fixed(&format!(
        "(?i)(^|[^{WORD}])(failed|missing|not found|panicked|poisoned)[^{WORD}]*$"
    ))
});

static NEGATION: LazyLock<Regex> = LazyLock::new(|| {
    fixed(&format!(
        "(?i)((^|[^{WORD}])(cannot|never|not (be|have))|n't)([^{WORD}]|$)"
    ))
});

/// Does this message, given as token text, say why the code cannot fail, as far as
/// its form shows?
///
/// It does not when it is empty, is one word, is not written in place, or only names
/// the failure. Whether the reason is true is for a reader to judge.
pub fn states_a_reason(tokens: &str) -> bool {
    let written = literal_text(tokens).unwrap_or_default();
    let filled = PLACEHOLDER.replace_all(&written, " ");
    let text = BUG_LABEL.replace(&filled, "");
    if words(&text).count() < 2 || names_a_failure(&text) {
        return false;
    }
    !ENDS_IN_A_FAILURE.is_match(&text) || NEGATION.is_match(&text)
}

fn names_a_failure(text: &str) -> bool {
    NAMES_A_FAILURE.is_match(text)
        || (SAYS_CANNOT.is_match(text) && !SAYS_CANNOT_HAPPEN.is_match(text))
}

#[cfg(test)]
mod tests {
    use super::states_a_reason;

    #[test]
    fn a_message_that_says_why_is_a_reason() {
        for message in [
            r#""ListRowJson is serializable""#,
            r#""non-empty, checked above""#,
            r#""cannot fail: the buffer is in memory""#,
            r#""Can't be empty""#,
            r#""BUG: every row has a key""#,
            r#""the lock is never poisoned""#,
            r#""the file isn't missing""#,
            r#""in range, as {} shows" , name"#,
            r##"r#"the pattern is fixed"#"##,
            r#""errors are handled above""#,
        ] {
            assert!(states_a_reason(message), "{message}");
        }
    }

    #[test]
    fn a_message_that_only_names_the_failure_is_no_reason() {
        for message in [
            "",
            "REASON",
            r#""""#,
            r#""serializable""#,
            r#""{} {}" , a , b"#,
            r#""failed to read the config""#,
            r#""  - Could not open it""#,
            r#""cannot open the file""#,
            r#""cannot""#,
            r#""error-free by construction""#,
            r#""can not believe it""#,
            r#""cannot beat this""#,
            r#""BUG: unexpected token""#,
            r#""weight not found""#,
            r#""the lock was poisoned!""#,
        ] {
            assert!(!states_a_reason(message), "{message}");
        }
    }

    #[test]
    fn an_accent_of_its_own_ends_a_word() {
        assert!(
            states_a_reason("\"de\u{301}cor\""),
            "two words, by its form"
        );
        assert!(!states_a_reason("\"décor\""));
    }
}
