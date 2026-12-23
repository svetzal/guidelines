//! A program with no library. Nobody can call its functions from outside.

/// The line it prints.
pub fn line(grams: u32) -> String {
    format!("{} g", scales::rounded(grams))
}

fn main() {
    println!("{}", line(501));
}
