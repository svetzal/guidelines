//! Rates.

mod broken;

/// The rate for a weight.
pub fn rate(weights: &[u32]) -> Result<u32, String> {
    let first = weights.first().expect("weight not found");
    Ok(first * 2)
}
