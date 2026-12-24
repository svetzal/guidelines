//! Rates.

use anyhow::Result;

/// Why there is no rate.
#[derive(Debug, thiserror::Error)]
#[error("no rate for {0}")]
pub struct Missing(pub u32);

/// The rate for a weight.
///
/// # Errors
///
/// When the weight has no rate.
pub fn rate(weight: u32) -> Result<u32> {
    Ok((weight < 30).then_some(9).ok_or(Missing(weight))?)
}
