//! Where the base rate comes from.

/// Supplies the base rate, in cents.
pub trait RateSource {
    /// The base rate, when there is one.
    fn base_rate(&self) -> Option<u32>;
}
