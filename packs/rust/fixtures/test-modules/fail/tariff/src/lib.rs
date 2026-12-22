//! Parcel tariffs. Each file here looks like test code and is compiled into the
//! shipped crate, and what does hold the intents is only in test code.

mod archive;
pub mod pricing;
pub mod source;

#[cfg(not(test))]
pub mod live;

#[cfg(any(test, feature = "std"))]
pub mod defaults;

mod shared;

#[cfg(test)]
#[path = "shared.rs"]
mod shared_again;
