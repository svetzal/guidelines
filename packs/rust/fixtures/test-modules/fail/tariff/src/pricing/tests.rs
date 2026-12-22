use super::price;
use crate::source::{FileSource, RateSource};

#[test]
fn a_missing_file_has_no_rate() {
    let source = FileSource {
        path: "no-such-file".into(),
    };
    assert!(source.base_rate().is_err());
    assert_eq!(price(501, 100), 120);
}
