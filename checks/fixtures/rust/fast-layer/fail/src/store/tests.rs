//! Its `fs` is the one the parent module imports.

use super::*;

#[test]
fn a_missing_file_has_no_hours() {
    let store = FileStore {
        folder: "no-such-folder".into(),
    };
    assert_eq!(store.read_to_string("hours"), None);
    assert!(!fs::exists("no-such-folder").unwrap());
}
