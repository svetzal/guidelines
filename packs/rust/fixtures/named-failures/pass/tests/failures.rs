//! Each test of a failure says which failure it expects, or could not say more.

use std::sync::mpsc;

use rates::{open, rate, share, RateError};

#[test]
fn the_error_is_taken_out_and_compared() {
    let result = rate("");
    assert!(result.is_err());
    assert_eq!(result.unwrap_err(), RateError::Empty);
}

#[test]
fn the_whole_result_is_compared() {
    assert_eq!(rate(""), Err(RateError::Empty));
}

#[test]
fn a_pattern_names_the_error() {
    assert!(matches!(rate("ten"), Err(RateError::NotANumber(_))));
}

#[test]
fn a_guard_looks_into_the_error() {
    assert!(matches!(rate("ten"), Err(error) if error != RateError::Empty));
}

#[test]
fn a_match_names_the_error() {
    let result = rate("ten");
    assert!(result.is_err(), "a word is not a rate");
    match result {
        Err(RateError::NotANumber(text)) => assert_eq!(text, "ten"),
        other => panic!("{other:?}"),
    }
}

#[test]
fn the_text_of_the_error_is_read() {
    let result = rate("ten");
    assert!(result.is_err());
    let shown = format!("{result:?}");
    assert!(shown.contains("ten"));
}

#[test]
fn the_same_call_is_read_again() {
    assert!(rate("").is_err());
    assert_eq!(rate("").err(), Some(RateError::Empty));
}

#[test]
fn a_success_is_not_a_failure() {
    assert!(!rate("10").is_err());
    assert!(rate("10").is_ok());
}

#[test]
fn an_error_that_holds_nothing_has_no_more_to_say() {
    assert!(open(11).is_err());
    let closed = open(12);
    assert!(closed.is_err());
}

#[test]
fn nothing_received_is_the_outcome() {
    let (_sender, receiver) = mpsc::channel::<u32>();
    assert!(receiver.try_recv().is_err());
}

#[test]
#[should_panic(expected = "nobody to share with")]
fn the_panic_is_named() {
    share(100, 0);
}
