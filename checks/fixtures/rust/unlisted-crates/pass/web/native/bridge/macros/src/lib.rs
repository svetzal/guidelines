//! A crate inside another one, and a workspace of its own.

/// The size of a message with its header.
pub fn framed(size: usize) -> Result<usize, &'static str> {
    size.checked_add(4).ok_or("the message is too large")
}

#[cfg(test)]
mod tests {
    use super::framed;

    #[test]
    fn counts_the_header() {
        assert_eq!(framed(3).unwrap(), 7);
    }
}
