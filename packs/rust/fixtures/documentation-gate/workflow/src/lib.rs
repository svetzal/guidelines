//! Works out what a parcel costs.

pub fn price_in_cents(grams: u32) -> u32 {
    grams / 10
}
