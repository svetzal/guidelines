//! A crate that only the tests of another crate use.

pub fn port() -> u16 {
    "7700".parse().unwrap()
}
