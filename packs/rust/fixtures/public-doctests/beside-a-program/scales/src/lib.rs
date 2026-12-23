//! A library with a program beside it. Another package depends on it, so it has callers.

/// The weight to the nearest ten grams.
pub fn rounded(grams: u32) -> u32 {
    (grams + 5) / 10 * 10
}
