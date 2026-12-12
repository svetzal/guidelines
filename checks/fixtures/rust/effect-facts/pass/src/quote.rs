//! Depends on the contract, never on the adapter.

use crate::tariff::{Counter, RateSource};

/// The price of a parcel, in cents, at the rate the source gives.
pub fn quote(weight: u32, counter: &Counter, rates: &dyn RateSource) -> Option<u32> {
    counter.price(weight, rates.base_rate()?)
}
