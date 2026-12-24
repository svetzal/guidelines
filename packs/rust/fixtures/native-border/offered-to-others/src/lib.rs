//! Rates for programs in C.

/// Writes the rate for a weight.
///
/// # Safety
///
/// `rate` is valid for one write, and no other thread uses it during the call.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn parcels_rate(weight: u32, rate: *mut u32) {
    // SAFETY: the caller promises that `rate` is valid for one write.
    unsafe { rate.write(weight + 1) };
}
