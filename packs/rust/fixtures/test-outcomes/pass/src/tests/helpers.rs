use crate::grams;

pub fn assert_weight(text: &str, expected: u32) {
    assert_eq!(grams(text), Ok(expected));
}

pub struct Reading(Option<u32>);

impl Reading {
    pub fn of(text: &str) -> Self {
        Self(grams(text).ok())
    }

    pub fn is(&self, expected: u32) {
        assert_eq!(self.0, Some(expected));
    }
}
