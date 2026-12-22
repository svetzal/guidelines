//! Reads the rate for a zone.

/// Why a rate could not be read.
#[derive(Debug, PartialEq, Eq)]
pub enum RateError {
    /// The line holds nothing.
    Empty,
    /// The rate is not a whole number.
    NotANumber(String),
}

/// The rate on a line, in cents.
///
/// # Errors
///
/// When the line is empty, or is not a whole number.
pub fn rate(line: &str) -> Result<u32, RateError> {
    if line.is_empty() {
        return Err(RateError::Empty);
    }
    line.parse()
        .map_err(|_| RateError::NotANumber(line.to_string()))
}

/// Whether a zone is open. The error holds nothing, because there is one reason.
///
/// # Errors
///
/// When the zone is closed.
pub fn open(zone: u32) -> Result<u32, ()> {
    (zone < 10).then_some(zone).ok_or(())
}

/// The share of a total, in cents.
///
/// # Panics
///
/// When there is nobody to share it.
pub fn share(total: u32, people: u32) -> u32 {
    assert!(people > 0, "nobody to share with");
    total / people
}
