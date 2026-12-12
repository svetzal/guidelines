//! Parcel weights, and the desk that takes the parcels.

/// Takes parcels.
pub trait Desk {
    /// Accept a parcel of this weight, in grams.
    fn accept(&self, weight: u32);
}

/// A weight in grams, from text such as `"500g"`.
///
/// # Errors
///
/// When the text is not a whole number followed by `g`.
pub fn grams(text: &str) -> Result<u32, String> {
    let digits = text.strip_suffix('g').ok_or("no unit")?;
    digits.parse().map_err(|_| format!("not a number: {digits}"))
}

/// Hand every parcel that is not empty to the desk.
pub fn hand_over(weights: &[u32], desk: &dyn Desk) {
    for weight in weights.iter().filter(|weight| **weight > 0) {
        desk.accept(*weight);
    }
}

#[cfg(test)]
mod tests;
