//! Not the project's own code.

pub fn port() -> u16 {
    "7700".parse().unwrap()
}

#[test]
fn runs() {
    port();
}
