//! Rates.

use std::{fs, thread, time::Duration};

/// Reads the rates when the store is awake.
///
/// # Errors
///
/// When the file cannot be read.
pub async fn rates() -> std::io::Result<String> {
    thread::sleep(Duration::from_secs(1));
    fs::read_to_string("rates.txt")
}
