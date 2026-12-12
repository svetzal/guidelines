use std::path::PathBuf;

use tariff::pricing::price;
use tariff::source::FileSource;

fn main() {
    let source = FileSource {
        path: PathBuf::from("rate.txt"),
    };
    println!("{}", price(501, &source).unwrap());
}
