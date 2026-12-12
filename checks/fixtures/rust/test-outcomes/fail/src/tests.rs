//! Some tests here run the code and would pass whatever it did.

use std::cell::RefCell;

use super::{grams, hand_over, Desk};

#[test]
fn reads_a_weight() {
    assert_eq!(grams("500g"), Ok(500));
}

#[test]
fn reads_a_word() {
    let _ = grams("heavy");
}

#[test]
fn prints_instead_of_asserting() {
    // assert_eq!(grams("500g"), Ok(500));
    println!("assert that {:?} is 500", grams("500g"));
}

#[test]
fn counts_parcels_and_ignores_the_count() {
    let scale = Scale::default();
    hand_over(&[1, 2], &scale);
    scale.count();
}

#[test]
fn always_ends_well() -> Result<(), String> {
    let _ = grams("500g");
    Ok(())
}

/// Another test's helper of the same kind asserts. This one does not.
#[derive(Default)]
struct Scale {
    accepted: RefCell<Vec<u32>>,
}

impl Scale {
    fn count(&self) -> usize {
        self.accepted.borrow().len()
    }
}

impl Desk for Scale {
    fn accept(&self, weight: u32) {
        self.accepted.borrow_mut().push(weight);
    }
}
