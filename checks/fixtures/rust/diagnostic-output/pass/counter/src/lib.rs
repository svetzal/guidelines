//! The library part of the same program.

/// Prints the settings in force, one on each line.
pub fn show_settings(debug: bool) {
    println!("debug: {debug}");
}

/// A summary for the person at the counter.
pub fn summary(parcels: usize) -> String {
    eprintln!("{parcels} parcel(s) were not weighed");
    format!("{parcels} parcel(s)")
}
