//! Called from another language, so it is built outside the workspace.

#[cfg(test)]
mod samples;

/// The first byte of a message.
pub fn kind(message: &[u8]) -> Result<u8, &'static str> {
    message.first().copied().ok_or("the message is empty")
}

#[cfg(test)]
mod tests {
    use super::{kind, samples};

    #[test]
    fn reads_the_kind() {
        assert_eq!(kind(&samples::greeting()).unwrap(), 7);
    }
}
