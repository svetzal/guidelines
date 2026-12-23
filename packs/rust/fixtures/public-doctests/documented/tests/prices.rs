use parcels::{heavier_of, price, Weight};

#[test]
fn the_heavier_parcel_sets_the_price() {
    assert_eq!(price(&heavier_of(Weight::grams(1), Weight::grams(501))), 120);
}
