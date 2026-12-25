//! Each failure here would pass for the wrong reason too, but for the last one: whether a
//! parser could say more is for a person to judge.

use rates::{allow_dispatch, rate, share, RateError, Zone};

#[test]
fn any_error_will_do() {
    assert!(rate("").is_err());
}

#[test]
fn a_message_is_not_a_look_at_the_error() {
    let result = rate("ten");
    assert!(result.is_err(), "a word is not a rate: {result:?}");
}

#[test]
fn a_comparison_with_true_says_no_more() {
    assert_eq!(rate("").is_err(), true);
}

#[test]
fn a_pattern_that_takes_any_error_says_no_more() {
    assert!(matches!(rate(""), Err(_)));
}

#[test]
fn one_named_error_does_not_name_the_other() {
    assert_eq!(rate(""), Err(RateError::Empty));
    for line in ["ten", "1.5"] {
        assert!(rate(line).is_err());
    }
}

#[test]
#[should_panic]
fn any_panic_will_do() {
    share(100, 0);
}

#[test]
fn a_guard_that_stops_for_any_reason_will_do() {
    assert!(allow_dispatch(20, 10).is_err());
}

#[test]
#[should_panic]
fn any_panic_around_a_parser_will_do() {
    "moon".parse::<Zone>().unwrap();
}

#[test]
fn a_parser_refuses_a_name_it_does_not_know() {
    assert!("moon".parse::<Zone>().is_err());
}
