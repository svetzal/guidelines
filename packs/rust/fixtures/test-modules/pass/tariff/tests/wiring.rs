use std::path::PathBuf;

use tariff::pricing::price;
use tariff::source::FileSource;

#[test]
fn a_missing_rate_file_is_an_error() {
    let source = FileSource {
        path: PathBuf::from("no-such-file"),
    };
    assert!(price(1, &source).is_err());
}
