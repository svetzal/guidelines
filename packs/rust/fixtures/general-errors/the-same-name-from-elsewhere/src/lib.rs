//! Rates.

use std::io::Result;

/// Reads the rates.
///
/// # Errors
///
/// When the file cannot be read.
pub fn rates() -> Result<String> {
    std::fs::read_to_string("rates.txt")
}
