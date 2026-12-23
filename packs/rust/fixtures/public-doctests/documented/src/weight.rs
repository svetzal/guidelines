//! A private module. The crate root exports a part of it.

/// What a parcel weighs.
pub struct Weight(u32);

impl Weight {
    /// A weight in grams.
    ///
    /// The form of a label, which is no code:
    ///
    /// ```text
    /// 501 g
    /// ```
    ///
    /// ~~~rust
    /// assert_eq!(parcels::Weight::grams(501).in_grams(), 501);
    /// ~~~
    pub fn grams(grams: u32) -> Self {
        Self(grams)
    }

    /// The weight in grams.
    ///
    /// ```should_panic
    /// assert_eq!(parcels::Weight::grams(501).in_grams(), 0);
    /// ```
    pub fn in_grams(&self) -> u32 {
        self.0
    }
}

/// The heavier one of two.
///
/// ```no_run
/// use parcels::{heavier_of, Weight};
///
/// heavier_of(Weight::grams(1), Weight::grams(2));
/// ```
pub fn heavier(one: Weight, other: Weight) -> Weight {
    if one.0 < other.0 {
        other
    } else {
        one
    }
}

/// Nothing exports this one.
pub fn lighter(one: Weight, other: Weight) -> Weight {
    if one.0 < other.0 {
        one
    } else {
        other
    }
}
