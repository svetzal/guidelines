//! Parcel tariffs. Every unwrap, print and undocumented item in this crate is in
//! code that only tests compile, and most of it is in files of its own.

pub mod pricing;
pub mod source;

#[cfg(any(test, feature = "test-support"))]
pub mod test_support;

mod samples;

#[cfg(test)]
#[path = "checks/round_trip.rs"]
mod tests;
