//! A library: its diagnostic messages are trace events with named fields.

/// The rate for a zone, in cents.
pub fn rate(zone: &str) -> u32 {
    let cents = 500;
    tracing::info!(zone, cents, "rate read");
    tracing::debug!("rate table {} in use", "standard");
    cents
}
