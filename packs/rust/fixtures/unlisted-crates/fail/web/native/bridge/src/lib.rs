//! Called from another language, so it is built outside the workspace.

/// The first byte of a message.
pub fn kind(message: &[u8]) -> Result<u8, &'static str> {
    Ok(*message.first().expect("missing first byte"))
}

#[cfg(test)]
mod tests {
    use super::kind;

    #[test]
    fn reads_the_kind() {
        let _ = kind(&[7]);
    }
}
