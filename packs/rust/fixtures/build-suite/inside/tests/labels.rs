//! What runs on every build stays in memory. The rest is marked.

mod common;

use common::{Held, Shelf};

#[test]
fn labels_are_read_in_order() {
    let mut held = Held::default();
    held.write("nails\n");
    held.write("screws\n");
    assert_eq!(shelf::labels(held.read()), ["nails", "screws"]);
}

#[test]
#[ignore = "integration: the file system"]
fn the_labels_in_a_file_are_counted() {
    let file = Shelf::new("shelf-counted").write("nails\nscrews\n");
    assert_eq!(shelf::count_in(&file), 2);
}

/// The library reads the disk here, and nothing in the test says so. The check does not
/// see it.
#[test]
fn a_file_that_is_not_there_has_no_labels() {
    assert_eq!(shelf::count_in("no-such-file".as_ref()), 0);
}
