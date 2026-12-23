use parcels::{crate_label, label, stamp, weight::Weight};

#[test]
fn a_label_says_what_is_in_it() {
    assert_eq!(label(501), "501 g");
    assert_eq!(crate_label(3), "3 parcels");
    assert_eq!(stamp(), "paid");
    assert!(Weight(501).is_heavy());
}
