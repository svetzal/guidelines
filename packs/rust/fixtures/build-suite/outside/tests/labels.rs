//! Tests that reach outside the process, and no mark on them.

mod common;

use common::shelf;

#[test]
fn one_reaches_it_itself() {
    let text = std::fs::read_to_string("no-such-file").unwrap_or_default();
    assert!(shelf::labels(&text).is_empty());
}

#[test]
fn one_reaches_it_through_a_method_of_a_helper() {
    let shelf = shelf();
    assert!(shelf.write("labels.txt").ends_with("labels.txt"));
}

mod listing {
    use super::*;

    #[test]
    fn one_reaches_two_things() {
        assert!(common::list("."));
        std::thread::sleep(std::time::Duration::from_millis(1));
    }
}

#[test]
#[ignore = "integration: the ls program"]
fn a_marked_one_is_not_told() {
    assert!(common::list("."));
}

#[test]
fn one_stays_inside() {
    assert_eq!(shelf::labels("nails"), ["nails"]);
}
