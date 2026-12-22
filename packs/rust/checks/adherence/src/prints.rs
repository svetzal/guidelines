//! What prints and trace events say.

use std::sync::LazyLock;

use regex::Regex;

use crate::literals::{literal_text, with_empty_literals};
use crate::reasons::PLACEHOLDER;
use crate::words::{fixed, WORD};

/// The macros that print.
pub const PRINT_MACROS: [&str; 5] = ["println", "print", "eprintln", "eprint", "dbg"];

/// `[debug]`, `DEBUG:`, `trace:`, with a time or a colour before it. `warning:`,
/// `error:` and `info:` are how a program speaks to the person who runs it.
static LOG_TAG: LazyLock<Regex> = LazyLock::new(|| {
    fixed(&format!(
        r"^(\{{[^{{}}]*\}}|[^{WORD}\[{{])*(\[\s*(?i:trace|debug|info|warn|error)\s*\]|(?i:trace|debug)\s*:|(INFO|WARN)\s*:|(TRACE|DEBUG)([^{WORD}]|$))"
    ))
});

/// `debug: {}` on standard output is a setting and its value.
static SETTING: LazyLock<Regex> =
    LazyLock::new(|| fixed(r"^\s*(trace|debug)\s*:\s*\{[^{}]*\}\s*$"));

static FIELD: LazyLock<Regex> = LazyLock::new(|| {
    fixed(&format!(
        r"^\{{?\s*([{WORD}.\s]+=([^=]|$)|[%?]?\s*[a-z_][{WORD}.\s]*$)"
    ))
});

/// Does this print stand in for a trace event, whoever runs the program?
pub fn is_diagnostic_print(name: &str, arguments: &str) -> bool {
    if name == "dbg" {
        return true;
    }
    let text = literal_text(arguments).unwrap_or_default();
    let is_setting = !name.starts_with('e') && SETTING.is_match(&text);
    !is_setting && LOG_TAG.is_match(&text)
}

/// Is this an instruction from a build script, such as `cargo:rustc-cfg=..`?
pub fn speaks_to_cargo(arguments: &str) -> bool {
    literal_text(arguments).is_some_and(|text| text.starts_with("cargo:"))
}

/// Does this trace event or span carry a value under a name of its own?
///
/// The fields of an event come before its message. What follows the message fills
/// the placeholders in it. A span has its name first.
pub fn has_named_fields(name: &str, arguments: &str) -> bool {
    let is_span = name.ends_with("span");
    with_empty_literals(arguments)
        .split(',')
        .map(str::trim)
        .take_while(|part| is_span || *part != "\"\"")
        .any(|part| FIELD.is_match(part))
}

/// Is a value put into the text of this message?
pub fn interpolates(arguments: &str) -> bool {
    literal_text(arguments).is_some_and(|text| PLACEHOLDER.is_match(&text))
}

#[cfg(test)]
mod tests {
    use super::{has_named_fields, interpolates, is_diagnostic_print, speaks_to_cargo};

    #[test]
    fn a_print_with_a_log_tag_is_diagnostic() {
        for text in [
            "[debug] read {n} rows",
            "[ WARN ] slow",
            "{now} [info] started",
            "DEBUG: x",
            "DEBUG x",
            "debug: x",
            "Trace: {x}",
            "INFO: ready",
            "… WARN: slow",
        ] {
            assert!(
                is_diagnostic_print("println", &format!("\"{text}\"")),
                "{text}"
            );
        }
        assert!(is_diagnostic_print("dbg", "value"));
    }

    #[test]
    fn a_notice_to_a_person_is_not_diagnostic() {
        for text in [
            "warning: no config",
            "error: no such file",
            "info: 3 rows",
            "Info: 3 rows",
            "[3] rows",
            "DEBUGGER",
            "read 3 rows [debug]",
            "",
        ] {
            assert!(
                !is_diagnostic_print("eprintln", &format!("\"{text}\"")),
                "{text}"
            );
        }
        assert!(!is_diagnostic_print("println", "message"));
    }

    #[test]
    fn a_setting_and_its_value_is_output_on_standard_output_only() {
        assert!(!is_diagnostic_print("println", "\"debug: {}\" , on"));
        assert!(is_diagnostic_print("eprintln", "\"debug: {}\" , on"));
    }

    #[test]
    fn a_build_script_speaks_to_cargo() {
        assert!(speaks_to_cargo("\"cargo:rustc-cfg=fast\""));
        assert!(!speaks_to_cargo("\"see cargo: docs\""));
        assert!(!speaks_to_cargo("line"));
    }

    #[test]
    fn the_fields_of_an_event_come_before_its_message() {
        for (name, arguments, has_fields) in [
            ("info", r#"rows = n , "read""#, true),
            ("info", r#"% path , "read""#, true),
            ("info", r#"count"#, true),
            ("info", r#""read" , rows = n"#, false),
            ("info", r#""read {} rows" , n"#, false),
            ("info", r#"a == b , "read""#, false),
            ("info", r#""rows = {}" , n"#, false),
            ("info_span", r#""read" , rows = n"#, true),
            ("info_span", r#""read""#, false),
        ] {
            assert_eq!(has_named_fields(name, arguments), has_fields, "{arguments}");
        }
    }

    #[test]
    fn a_placeholder_puts_a_value_into_the_text() {
        assert!(interpolates("\"read {n} rows\""));
        assert!(!interpolates("rows = n , \"read\""));
    }
}
