use super::price;
use crate::test_support::scripted;

#[test]
fn heavy_parcels_pay_the_surcharge() {
    let price = price(501, &scripted(100)).unwrap();
    println!("priced at {price}");
    assert_eq!(price, 120);
}
