//! Pure, though it names an exit code and has a method called `open`.

use std::process::ExitCode;

/// Supplies the base rate, in cents.
pub trait RateSource {
    /// The base rate, when there is one.
    fn base_rate(&self) -> Option<u32>;
}

/// A counter that takes parcels during its hours.
pub struct Counter {
    /// The hour now.
    pub hour: u32,
}

impl Counter {
    /// Is the counter taking parcels?
    pub fn open(&self) -> bool {
        (9..17).contains(&self.hour)
    }

    /// The price of a parcel, in cents, while the counter is open.
    pub fn price(&self, weight: u32, base_rate: u32) -> Option<u32> {
        let surcharge = if weight > 500 { 20 } else { 0 };
        self.open().then_some(base_rate + surcharge)
    }
}

/// How the program reports a price.
pub fn outcome(price: Option<u32>) -> ExitCode {
    price.map_or(ExitCode::FAILURE, |_| ExitCode::SUCCESS)
}
