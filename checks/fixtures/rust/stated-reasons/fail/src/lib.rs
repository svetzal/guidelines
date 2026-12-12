//! Code that stops the process, and at best names the failure.

const REASON: &str = "the caller checked the weight";

/// Reads a weight.
pub fn weight(text: &str) -> Result<u32, std::num::ParseIntError> {
    text.parse()
}

/// Every message here says what went wrong, or nothing.
pub fn weights(text: &str) -> Vec<u32> {
    let mut found = Vec::new();
    found.push(weight(text).unwrap());
    found.push(weight(text).expect(""));
    found.push(weight(text).expect("weight"));
    found.push(weight(text).expect("failed to read the weight"));
    found.push(weight(text).expect("could not read the weight"));
    found.push(weight(text).expect("Unable to read the weight"));
    found.push(weight(text).expect("cannot read the weight"));
    found.push(weight(text).expect("weight not found"));
    found.push(weight(text).expect(REASON));
    found.push(weight(text).expect(&format!("{text}")));
    found
}

/// The zone of a parcel.
pub fn zone(distance: u32) -> &'static str {
    match distance {
        0 => "local",
        1 => unreachable!(),
        2 => unreachable!("{distance}"),
        3 => unreachable!("unexpected distance {}", distance),
        4 => panic!("the caller never asks for four"),
        5 => todo!("zones beyond the border are not priced yet"),
        _ => unimplemented!("the carrier has no such zone"),
    }
}

/// This one states its reason, so it is not among the findings.
pub fn smallest() -> u32 {
    weight("1").expect("1 is a number")
}
