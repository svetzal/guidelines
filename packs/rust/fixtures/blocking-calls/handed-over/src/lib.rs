//! Rates.

use std::time::Duration;

use tokio::{fs, time};

/// Reads the rates when the store is awake.
///
/// # Errors
///
/// When the file cannot be read.
pub async fn rates() -> std::io::Result<String> {
    time::sleep(Duration::from_secs(1)).await;
    fs::read_to_string("rates.txt").await
}

/// Reads them with code that blocks.
///
/// # Errors
///
/// When the file cannot be read.
pub async fn old_rates() -> std::io::Result<String> {
    tokio::task::spawn_blocking(|| std::fs::read_to_string("old.txt")).await?
}
