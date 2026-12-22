//! Loaded by a production declaration and by a test one, so it ships.

#[allow(dead_code)]
pub(crate) fn rate() -> u32 {
    "100".parse().expect("invalid rate")
}
