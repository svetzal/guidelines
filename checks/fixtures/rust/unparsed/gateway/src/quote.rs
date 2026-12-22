//! Quotes.

use crate::RateSource;

/// Twice the rate.
pub fn quote(rates: &dyn RateSource) -> Option<u32> {
    rates.rate("a").map(|rate| rate * 2)
}
