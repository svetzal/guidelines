//! Only the tests load this file.

pub fn greeting() -> Vec<u8> {
    "7".parse().map(|kind| vec![kind]).unwrap()
}
