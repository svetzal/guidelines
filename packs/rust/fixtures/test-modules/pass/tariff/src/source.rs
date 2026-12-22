//! Where the base rate comes from.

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

#[cfg(test)]
impl FileSource {
    fn holding(rate: u32) -> Self {
        let path = std::env::temp_dir().join(format!("tariff-{rate}"));
        fs::write(&path, rate.to_string()).unwrap();
        Self { path }
    }
}

// The tariff's own numbers appear below, but only in a test.
#[cfg(test)]
mod tests {
    use super::{FileSource, RateSource};

    #[test]
    fn reads_the_rate_it_was_given() {
        for rate in [500, 20] {
            assert_eq!(FileSource::holding(rate).base_rate().unwrap(), rate);
        }
    }
}
