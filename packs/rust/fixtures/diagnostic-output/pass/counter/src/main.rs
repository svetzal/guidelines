//! A program: what it prints is for the person who runs it.

fn main() {
    let debug = std::env::args().any(|argument| argument == "--debug");
    counter::show_settings(debug);
    println!("{}", counter::summary(3));
    eprintln!("warning: no price list found, so the built-in one was used");
    eprintln!("error: the parcel has no weight");
    eprintln!("info: 3 parcels were read");
    eprintln!("[1/3] reading parcels");
    eprintln!("debug build written to the output folder");
    words::refuse("the scale is in use");
    print!("Trace number: ");
    println!();
}
