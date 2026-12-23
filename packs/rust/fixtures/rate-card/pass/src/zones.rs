//! Display names for the shipping zones operations currently sells.

/// Returns the operator-facing label for a zone code.
///
/// ```
/// use ratecard::zones::zone_label;
///
/// assert_eq!(zone_label("domestic"), "Domestic ground");
/// assert_eq!(zone_label("moon"), "moon");
/// ```
pub fn zone_label(zone: &str) -> &str {
    match zone {
        "domestic" => "Domestic ground",
        "international" => "International air",
        other => other,
    }
}
