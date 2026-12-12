//! Every place that could stop the process says why it never does.

use std::fmt::Write;
use std::num::ParseIntError;

/// Reads the weights of a shipment, such as `500,1200`.
pub fn weights(list: &str) -> Result<Vec<u32>, ParseIntError> {
    list.split(',').map(str::parse).collect()
}

/// The heaviest of the weights, or 0 when there are none.
pub fn heaviest(weights: &[u32]) -> u32 {
    if weights.is_empty() {
        return 0;
    }
    *weights.iter().max().expect("non-empty, checked above")
}

/// The zone of a parcel.
pub fn zone(distance: u32) -> &'static str {
    match distance % 3 {
        0 => "local",
        1 => "regional",
        2 => "national",
        rest => unreachable!("a remainder of three is below three, not {rest}"),
    }
}

/// A label for a parcel.
pub fn label(weight: u32) -> String {
    let mut text = String::new();
    write!(text, "{weight} g").expect("writing to a String cannot fail");
    text
}

/// The first line of a label.
pub fn first_line(label: &str) -> &str {
    label
        .split('\n')
        .next()
        .expect("`split` yields one part even when the separator is not found, never none")
}

/// The gross weight for a tare weight from the fixed list.
pub fn gross(net: u32, tare: &str) -> u32 {
    let known = ["50", "100"].into_iter().find(|known| *known == tare);
    let tare: u32 = known
        .unwrap_or("50")
        .parse()
        .unwrap_or_else(|_| unreachable!("BUG: the fixed tare weights are numbers"));
    net + tare
}

/// Reads tokens one at a time.
pub struct Reader<'a> {
    rest: &'a str,
}

impl<'a> Reader<'a> {
    /// The text after a grams unit.
    pub fn after_unit(mut self) -> Option<&'a str> {
        self.expect('g')?;
        Some(self.rest)
    }

    // The reader's own method. It stops nothing.
    fn expect(&mut self, token: char) -> Option<()> {
        self.rest = self.rest.strip_prefix(token)?;
        Some(())
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn reads_weights() {
        assert_eq!(weights("500,1200").unwrap(), [500, 1200]);
    }
}
