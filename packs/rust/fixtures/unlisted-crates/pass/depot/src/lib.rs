//! The weights that a depot takes.

/// The weight of a parcel in grams, from its label.
pub fn weight(label: &str) -> Result<u32, std::num::ParseIntError> {
    label.parse()
}

#[cfg(test)]
mod tests {
    use super::weight;

    #[test]
    fn reads_a_weight() {
        assert_eq!(weight("250").unwrap(), 250);
    }
}
