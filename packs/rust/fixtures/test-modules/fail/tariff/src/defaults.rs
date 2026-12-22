//! A feature that is on in shipped builds does not make this test code.

/// The base rate when none is configured, in cents.
pub fn base_rate() -> u32 {
    "100".parse().expect("invalid rate")
}
