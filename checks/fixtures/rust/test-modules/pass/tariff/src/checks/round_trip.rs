// Loaded through #[path], so `mod parcels;` is the file beside this one.
mod parcels;

#[test]
fn every_sample_has_a_price() {
    for weight in parcels::weights() {
        crate::pricing::price(weight, &crate::test_support::scripted(1)).unwrap();
    }
}
