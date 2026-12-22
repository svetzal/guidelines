//! A gateway, and a file that nobody can read.

mod broken;
mod disk;
mod quote;

/// Where the rates come from.
pub trait RateSource {
    /// The rate for a code.
    fn rate(&self, code: &str) -> Option<u32>;
}

/// The price of a parcel.
pub fn price(rates: &dyn RateSource, code: &str) -> Option<u32> {
    rates.rate(code)
}
