//! Parcels, in a library where some of the functions lack an example that compiles.

mod labels;
mod rules;
pub mod weight;

pub use labels::*;

/// The price of a parcel, in cents.
///
/// ```
/// assert_eq!(parcels::price(501), 120);
/// ```
pub fn price(grams: u32) -> u32 {
    if grams > 500 {
        120
    } else {
        100
    }
}

#[cfg(test)]
mod tests {
    use super::price;

    #[test]
    fn a_heavy_parcel_costs_more() {
        assert!(price(501) > price(500));
    }
}
