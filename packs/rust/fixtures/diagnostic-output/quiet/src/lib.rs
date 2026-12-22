//! A library with no diagnostic messages at all.

/// The rate for a zone, in cents.
pub fn rate(zone: &str) -> u32 {
    if zone == "local" { 300 } else { 500 }
}
