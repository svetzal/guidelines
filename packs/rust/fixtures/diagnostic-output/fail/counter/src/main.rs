//! A program that prints its diagnostic messages.

fn main() {
    let parcels = dbg!(3);
    eprintln!("[debug] {parcels} parcels");
    eprintln!("DEBUG: {parcels} parcels");
    println!("trace: entering the weighing step");
    eprintln!("{} [INFO] weighed", "12:00:00");
    eprintln!("warning: no price list found");
    println!("{parcels} parcels");
}
