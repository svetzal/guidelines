//! A library that prints. The program that uses it may need its output for data.

/// The rate for a zone, in cents.
pub fn rate(zone: &str) -> u32 {
    println!("reading the rate for {zone}");
    500
}
