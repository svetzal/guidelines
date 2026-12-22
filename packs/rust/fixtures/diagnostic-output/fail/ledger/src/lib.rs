//! A library that logs flat strings.

/// Writes an amount to the ledger.
pub fn write(amount: u32) {
    log::info!("wrote {amount}");
}
