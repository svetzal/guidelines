//! Its only sign of I/O is an import inside a group.

use std::{fs, path::PathBuf};

use crate::tariff::RateSource;

/// Reads the base rate from a file that holds one byte.
pub struct FileSource {
    /// The file that holds the rate.
    pub path: PathBuf,
}

impl RateSource for FileSource {
    fn base_rate(&self) -> Option<u32> {
        let bytes = fs::read(&self.path).ok()?;
        bytes.first().copied().map(u32::from)
    }
}
