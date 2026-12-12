//! Every test here can fail, each in a different way.

mod helpers;

use std::cell::RefCell;

use super::{grams, hand_over, Desk};
use helpers::{assert_weight, Reading};

#[test]
fn a_macro_asserts() {
    assert_eq!(grams("500g"), Ok(500));
}

#[test]
fn an_assertion_inside_a_closure_counts() {
    ["1g", "2g"].iter().for_each(|text| assert!(grams(text).is_ok()));
}

#[test]
fn an_unwrap_fails_when_the_call_does() {
    grams("500g").unwrap();
}

#[test]
fn a_question_mark_fails_the_test() -> Result<(), String> {
    grams("500g")?;
    Ok(())
}

#[test]
fn a_returned_error_fails_the_test() -> Result<(), String> {
    grams("500g").map(drop)
}

#[test]
#[should_panic(expected = "no unit")]
fn a_panic_can_be_the_outcome() {
    hand_over(&[grams("500").unwrap()], &Scale::default());
}

#[test]
fn a_panic_in_a_branch_is_an_expectation() {
    if let Ok(weight) = grams("heavy") {
        panic!("read {weight} from a word");
    }
}

#[test]
fn a_helper_asserts() {
    assert_weight("500g", 500);
}

#[test]
fn a_helper_of_a_helper_asserts() {
    both_read("500g");
}

#[test]
fn a_method_of_a_helper_asserts() {
    Reading::of("500g").is(500);
}

#[test]
fn a_helper_passed_by_name_asserts() {
    ["1g", "2g"].into_iter().for_each(both_read);
}

#[test]
fn a_local_macro_asserts() {
    agree!("1g", "2g");
}

#[test]
fn a_double_that_refuses_the_call_asserts() {
    hand_over(&[0], &NeverAsked);
}

#[test]
fn code_that_must_compile_asserts() {
    fn is_send<T: Send>() {}
    is_send::<Scale>();
}

fn both_read(text: &str) {
    Reading::of(text).is(grams(text).unwrap_or_default());
}

macro_rules! agree {
    ($($text:expr),*) => {
        $(both_read($text);)*
    };
}
use agree;

#[derive(Default)]
struct Scale {
    total: RefCell<u32>,
}

impl Desk for Scale {
    fn accept(&self, weight: u32) {
        *self.total.borrow_mut() += weight;
    }
}

/// Stands in for a desk that the code must leave alone.
struct NeverAsked;

impl Desk for NeverAsked {
    fn accept(&self, weight: u32) {
        panic!("offered {weight}");
    }
}
