//! The tariff itself, documented in the `mod.rs` that `pub mod pricing;` loads.

use crate::source::{RateSource, SourceError};

/// The price of a parcel, in cents.
///
/// # Errors
///
/// When the base rate cannot be read.
pub fn price(weight: u32, rates: &dyn RateSource) -> Result<u32, SourceError> {
    let surcharge = if weight > 500 { 20 } else { 0 };
    Ok(rates.base_rate()? + surcharge)
}

#[cfg(test)]
mod tests;
