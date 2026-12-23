use parcels::price_of;

#[test]
fn a_price_is_for_all_parcels() {
    assert_eq!(price_of(3, 1), 300);
}
