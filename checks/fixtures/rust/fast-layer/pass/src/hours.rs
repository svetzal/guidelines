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
