use bridge::kind;

#[test]
fn an_empty_message_has_no_kind() {
    assert_eq!(kind(&[]).unwrap_err(), "the message is empty");
}
