//! Parcels, in a library that shows how to call each function it offers.

mod weight;

pub use weight::{heavier as heavier_of, Weight};

/// The price of a parcel, in cents.
///
/// ```
/// use parcels::{price, Weight};
///
/// assert_eq!(price(&Weight::grams(501)), 120);
/// ```
pub fn price(weight: &Weight) -> u32 {
    if weight.in_grams() > 500 {
        120
    } else {
        100
    }
}

/// For the macros of this crate, and for nobody else.
#[doc(hidden)]
pub fn checked(price: u32) -> u32 {
    price
}

#[cfg(test)]
mod tests {
    use super::{price, Weight};

    #[test]
    fn a_heavy_parcel_costs_more() {
        assert!(price(&Weight::grams(501)) > price(&Weight::grams(500)));
    }
}
