//! Where the base rate comes from, with the surcharge rule mixed in.

use std::fs;
use std::path::PathBuf;

/// The base rate could not be read.
#[derive(Debug)]
pub struct SourceError;

/// Supplies the base rate.
pub trait RateSource {
    /// The base rate, in cents.
    ///
    /// # Errors
    ///
    /// When the rate cannot be read.
    fn base_rate(&self) -> Result<u32, SourceError>;
}

/// Reads the base rate from a file.
pub struct FileSource {
    /// The file that holds the rate.
    pub path: PathBuf,
}

impl RateSource for FileSource {
    fn base_rate(&self) -> Result<u32, SourceError> {
        let text = fs::read_to_string(&self.path).map_err(|_| SourceError)?;
        text.trim().parse().map_err(|_| SourceError)
    }
}

/// The surcharge for a parcel, in cents.
pub fn surcharge(weight: u32) -> u32 {
    if weight > 500 {
        20
    } else {
        0
    }
}
