//! The scale, whose driver is written in C.

use std::ffi::c_int;

unsafe extern "C" {
    /// Reads the scale. No other thread may read it at the same time.
    pub fn scale_read() -> c_int;
}

/// How often the scale was read.
pub static mut READS: u32 = 0;
