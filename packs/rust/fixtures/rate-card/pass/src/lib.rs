//! Shipping rate quotes from a zone rate card.
//!
//! Pricing rules live in [`pricing`] and never touch the filesystem. Reading the
//! card is a [`source::RateCardSource`], implemented for real by
//! [`file_source::FileRateCardSource`] and by an in-memory fake in the tests.

pub mod card;
pub mod error;
pub mod file_source;
pub mod model;
pub mod pricing;
pub mod source;
pub mod zones;

pub use card::{Band, RateCard};
pub use error::QuoteError;
pub use file_source::FileRateCardSource;
pub use model::{Parcel, Quote};
pub use source::RateCardSource;

/// Prices a parcel using the rate card named by the environment.
///
/// # Errors
///
/// Returns [`QuoteError::RateCardUnavailable`] when the card cannot be read,
/// [`QuoteError::MalformedRateCard`] when it does not parse,
/// [`QuoteError::UnknownZone`] when the zone is not quoted, and
/// [`QuoteError::Overweight`] when the parcel exceeds every band.
///
/// ```no_run
/// let parcel = ratecard::Parcel { weight_grams: 400, zone: "domestic".into() };
/// println!("{}", ratecard::quote(&parcel)?.total_cents);
/// # Ok::<(), ratecard::QuoteError>(())
/// ```
pub fn quote(parcel: &Parcel) -> Result<Quote, QuoteError> {
    quote_with(parcel, &FileRateCardSource)
}

/// Prices a parcel against an explicit rate card source.
///
/// # Errors
///
/// The same failures as [`quote`], from whichever source is supplied.
///
/// ```
/// use ratecard::{Parcel, QuoteError, RateCardSource};
///
/// struct Fixed;
/// impl RateCardSource for Fixed {
///     fn load(&self) -> Result<String, QuoteError> {
///         Ok("domestic\t500\t599\n".into())
///     }
/// }
///
/// let parcel = Parcel { weight_grams: 400, zone: "domestic".into() };
/// assert_eq!(ratecard::quote_with(&parcel, &Fixed)?.total_cents, 599);
/// # Ok::<(), QuoteError>(())
/// ```
pub fn quote_with(parcel: &Parcel, source: &dyn RateCardSource) -> Result<Quote, QuoteError> {
    let card = RateCard::parse(&source.load()?)?;
    let priced = pricing::price(parcel, &card)?;

    tracing::info!(
        zone = %parcel.zone,
        weight_grams = parcel.weight_grams,
        total_cents = priced.total_cents,
        "quote issued"
    );

    Ok(priced)
}
