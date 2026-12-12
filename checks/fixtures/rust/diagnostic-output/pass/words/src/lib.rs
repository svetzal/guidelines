//! How the programs of this workspace speak to the person who runs them.

/// Says why the program did not do what it was asked.
pub fn refuse(reason: &str) {
    eprintln!("error: {reason}");
}
