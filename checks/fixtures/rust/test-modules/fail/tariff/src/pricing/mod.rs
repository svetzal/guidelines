/// The price of a parcel, in cents.
pub fn price(weight: u32, base_rate: u32) -> u32 {
    base_rate + crate::source::surcharge(weight)
}

#[cfg(test)]
mod tests;
