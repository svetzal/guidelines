//! Trace events that hold their data in the text.

/// The rate for a zone, in cents.
pub fn rate(zone: &str) -> u32 {
    tracing::info!("rate read for zone={zone}");
    tracing::debug!("rate table {name} in use", name = "standard");
    500
}
