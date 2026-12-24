//! The scale, whose driver is written in C.

use std::ffi::c_int;

unsafe extern "C" {
    /// Reads the scale. Any thread can call it, and it takes no pointer.
    safe fn scale_read() -> c_int;
    /// Writes the name of the scale. `name` is valid for writes of `size` bytes, stays the
    /// property of the caller, and is not kept.
    fn scale_name(name: *mut u8, size: usize) -> c_int;
}

/// The weight on the scale.
#[must_use]
pub fn weight() -> i32 {
    scale_read()
}

/// The first byte of the name of the scale.
#[must_use]
pub fn initial() -> u8 {
    let mut name = [0; 16];
    // SAFETY: `name` is valid for writes of its own length.
    unsafe { scale_name(name.as_mut_ptr(), name.len()) };
    name[0]
}

#[cfg(test)]
mod tests {
    #[test]
    fn an_empty_scale_shows_nothing() {
        assert_eq!(super::weight(), 0);
    }
}
