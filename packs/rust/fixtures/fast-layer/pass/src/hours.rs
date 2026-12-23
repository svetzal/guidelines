//! Whether the counter is open at an hour.

/// Holds the hours as text.
pub trait HourStore {
    /// The text under a name, when there is any.
    fn read_to_string(&self, name: &str) -> Option<String>;
    /// Keep text under a name.
    fn write(&self, name: &str, text: &str);
}

/// The hour it is now.
pub trait Clock {
    /// From 0 to 23.
    fn now(&self) -> u32;
}

/// Is the counter open now?
///
/// ```
/// use counter::hours::{Clock, HourStore, is_open};
///
/// struct Desk(u32);
/// impl HourStore for Desk {
///     fn read_to_string(&self, _: &str) -> Option<String> {
///         Some("9-17".into())
///     }
///     fn write(&self, _: &str, _: &str) {}
/// }
/// impl Clock for Desk {
///     fn now(&self) -> u32 {
///         self.0
///     }
/// }
///
/// assert!(is_open(&Desk(9), &Desk(9)));
/// assert!(!is_open(&Desk(17), &Desk(17)));
/// ```
pub fn is_open(store: &dyn HourStore, clock: &dyn Clock) -> bool {
    let Some(text) = store.read_to_string("hours") else {
        return false;
    };
    let mut hours = text.split('-').filter_map(|hour| hour.parse::<u32>().ok());
    let (Some(from), Some(to)) = (hours.next(), hours.next()) else {
        return false;
    };
    (from..to).contains(&clock.now())
}

#[cfg(test)]
mod tests;
