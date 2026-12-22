//! Compiled into every build except the tests.

/// The base rate in force, in cents.
pub fn base_rate() -> u32 {
    println!("reading the rate");
    "100".parse().expect("invalid rate")
}
