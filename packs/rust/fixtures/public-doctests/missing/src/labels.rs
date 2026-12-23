//! A private module that the crate root exports.

/// The text on a parcel.
///
/// ```ignore
/// label(501)
/// ```
pub fn label(grams: u32) -> String {
    format!("{grams} g")
}

/// The text on a crate of parcels.
///
/// ```text
/// 3 parcels
/// ```
pub fn crate_label(parcels: u32) -> String {
    format!("{parcels} parcels")
}

/// Its documentation is in another file, so a check cannot tell.
#[doc = include_str!("../stamp.md")]
pub fn stamp() -> &'static str {
    "paid"
}
