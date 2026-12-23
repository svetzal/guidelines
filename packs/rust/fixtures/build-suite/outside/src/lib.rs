//! Labels for the boxes on a shelf, and a file that holds them.

use std::path::Path;

/// The labels in a text, one on each line.
///
/// ```
/// assert_eq!(shelf::labels("nails\n\nscrews\n"), ["nails", "screws"]);
/// ```
pub fn labels(text: &str) -> Vec<&str> {
    text.lines().filter(|line| !line.is_empty()).collect()
}

/// How many labels a file holds.
///
/// ```no_run
/// let count = shelf::count_in("labels.txt".as_ref());
/// ```
pub fn count_in(file: &Path) -> usize {
    std::fs::read_to_string(file).map_or(0, |text| labels(&text).len())
}

#[cfg(test)]
mod tests {
    use super::labels;

    #[test]
    fn an_empty_line_is_no_label() {
        assert_eq!(labels("nails\n\n"), ["nails"]);
    }
}
