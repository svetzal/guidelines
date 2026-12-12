//! The surcharge rule, beside a command that the grouped import brings in.

use std::{
    fmt::Display,
    process::{Command, Stdio},
};

use crate::source::RateSource;

/// Asks another program for the base rate.
pub struct CommandSource;

impl RateSource for CommandSource {
    fn base_rate(&self) -> Option<u32> {
        let output = Command::new("base-rate")
            .stderr(Stdio::null())
            .output()
            .ok()?;
        String::from_utf8(output.stdout).ok()?.trim().parse().ok()
    }
}

/// The price of a parcel, in cents.
pub fn price(weight: u32, rates: &dyn RateSource) -> Option<u32> {
    let surcharge = if weight > 500 { 20 } else { 0 };
    Some(rates.base_rate()? + surcharge)
}

/// How a price is shown.
pub fn shown(price: impl Display) -> String {
    format!("{price} cents")
}
