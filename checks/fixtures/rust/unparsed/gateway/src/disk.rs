//! Rates on disk.

use std::fs;

use crate::RateSource;

struct RatesOnDisk;

impl RateSource for RatesOnDisk {
    fn rate(&self, code: &str) -> Option<u32> {
        fs::read_to_string(code).ok()?.trim().parse().ok()
    }
}
