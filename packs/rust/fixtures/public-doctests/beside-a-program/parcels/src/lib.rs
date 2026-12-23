//! A library with a program beside it, which no other package here depends on.

/// The price of a parcel, in cents.
pub fn price(grams: u32) -> u32 {
    if grams > 500 {
        120
    } else {
        100
    }
}

/// The price of parcels of one weight, in cents.
///
/// ```
/// assert_eq!(parcels::price_of(2, 501), 240);
/// ```
pub fn price_of(count: u32, grams: u32) -> u32 {
    count * price(grams)
}

#[cfg(test)]
mod tests {
    use super::price;

    #[test]
    fn a_heavy_parcel_costs_more() {
        assert!(price(501) > price(500));
    }
}
