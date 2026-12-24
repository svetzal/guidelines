//! Parcels.

/// Adds the weight of the box.
///
/// ```
/// assert_eq!(parcels::gross(5), 6);
/// ```
#[must_use]
pub fn gross(net: u32) -> u32 {
    net + 1
}

#[cfg(test)]
mod tests {
    use super::gross;

    #[test]
    fn a_box_weighs_one() {
        assert_eq!(gross(0), 1);
    }
}
