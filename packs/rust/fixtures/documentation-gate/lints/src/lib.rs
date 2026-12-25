//! Works out what a parcel costs.

/// The price of a parcel, in cents.
pub fn price(grams: u32) -> u32 {
    grams / 10
}
