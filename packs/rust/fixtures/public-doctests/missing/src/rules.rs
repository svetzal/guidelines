//! What the crate does with a weight.

use crate::weight::Weight;

impl Weight {
    /// Is it a heavy one?
    pub fn is_heavy(&self) -> bool {
        self.0 > limit()
    }
}

/// Only this crate can reach it.
pub fn limit() -> u32 {
    500
}
