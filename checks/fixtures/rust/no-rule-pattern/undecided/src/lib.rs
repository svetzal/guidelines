//! A project that has not said which literals are its business rules.

/// The surcharge for a parcel, in cents.
pub fn surcharge(weight: u32) -> u32 {
    if weight > 500 { 20 } else { 0 }
}
