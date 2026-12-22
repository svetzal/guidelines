use crate::source::{RateSource, SourceError};

pub struct ScriptedRates(u32);

impl ScriptedRates {
    pub fn parsed(rate: &str) -> Self {
        Self(rate.parse().expect("tests script whole numbers"))
    }
}

impl RateSource for ScriptedRates {
    fn base_rate(&self) -> Result<u32, SourceError> {
        Ok(self.0)
    }
}
