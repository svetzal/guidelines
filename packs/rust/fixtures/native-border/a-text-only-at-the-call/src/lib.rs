//! The scale, whose driver is written in C.

use std::ffi::c_int;

unsafe extern "C" {
    fn scale_name(name: *mut u8, size: usize) -> c_int;
}

/// The first byte of the name of the scale.
#[must_use]
pub fn initial() -> u8 {
    let mut name = [0; 16];
    // SAFETY: `name` is valid for writes of its own length.
    unsafe { scale_name(name.as_mut_ptr(), name.len()) };
    name[0]
}
