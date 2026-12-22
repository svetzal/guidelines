//! The words in a text.
//!
//! A letter, a number and `_` belong to a word. An accent that is a character of its
//! own does not. `\w` of the `regex` crate takes it in, so the patterns that read
//! prose use `WORD` in its place.

use std::collections::HashSet;
use std::sync::LazyLock;

use regex::Regex;

use crate::literals::without_strings_and_comments;

/// What a word is made of, for use inside `[..]` in a pattern.
pub const WORD: &str = r"\p{L}\p{N}_";

static WORDS: LazyLock<Regex> = LazyLock::new(|| fixed(&format!("[{WORD}]+")));

/// A pattern that is written in this program.
pub fn fixed(pattern: &str) -> Regex {
    Regex::new(pattern).expect("each pattern is written in this program, and a test uses it")
}

/// Every word in a text.
pub fn words(text: &str) -> impl Iterator<Item = &str> {
    WORDS.find_iter(text).map(|word| word.as_str())
}

/// Every name and keyword in Rust source, outside its strings and comments.
pub fn words_in_code(code: &str) -> HashSet<String> {
    words(&without_strings_and_comments(code))
        .map(str::to_string)
        .collect()
}

/// `words_in_code` of a function, without the mention of its name that declares it.
pub fn words_of_function(code: &str, name: &str) -> HashSet<String> {
    match declaration(code, name) {
        Some((start, end)) => words_in_code(&format!("{}fn{}", &code[..start], &code[end..])),
        None => words_in_code(code),
    }
}

/// Where the first `fn name` starts and ends.
fn declaration(code: &str, name: &str) -> Option<(usize, usize)> {
    code.match_indices("fn").find_map(|(start, keyword)| {
        let after = &code[start + keyword.len()..];
        let rest = after.trim_start().strip_prefix(name)?;
        let is_whole = after.starts_with(char::is_whitespace)
            && !code[..start].ends_with(is_in_word)
            && !rest.starts_with(is_in_word);
        is_whole.then_some((start, code.len() - rest.len()))
    })
}

fn is_in_word(letter: char) -> bool {
    letter == '_' || WORDS.is_match(letter.encode_utf8(&mut [0; 4]))
}

#[cfg(test)]
mod tests {
    use super::{words, words_of_function};

    #[test]
    fn a_word_is_letters_numbers_and_underscores() {
        let found: Vec<&str> = words("it's x² for_all naïve cafe\u{301}s").collect();
        assert_eq!(found, ["it", "s", "x²", "for_all", "naïve", "cafe", "s"]);
    }

    #[test]
    fn only_the_declaration_of_a_function_is_left_out_of_its_words() {
        let words = |code| {
            let mut found: Vec<String> = words_of_function(code, "run").into_iter().collect();
            found.sort();
            found
        };
        assert_eq!(words("fn run() { other(\"run\") } // run"), ["fn", "other"]);
        assert_eq!(words("fn  run() { run() }"), ["fn", "run"]);
        assert_eq!(words("fn runs() { xfn run }"), ["fn", "run", "runs", "xfn"]);
    }
}
