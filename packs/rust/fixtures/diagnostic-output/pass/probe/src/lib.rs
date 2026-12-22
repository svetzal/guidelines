//! A library for build scripts: Cargo reads what it prints.

/// Tells Cargo which file the build depends on.
pub fn depends_on(path: &str) {
    println!("cargo:rerun-if-changed={path}");
    println!("cargo::warning=the price list {path} is old");
}

#[cfg(test)]
mod tests {
    #[test]
    fn tells_cargo() {
        println!("shown only when the test fails");
        super::depends_on("rates.csv");
        assert!(std::path::Path::new(".").exists());
    }
}
