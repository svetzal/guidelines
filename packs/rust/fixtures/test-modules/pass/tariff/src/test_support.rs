mod rates;

pub use rates::ScriptedRates;

pub fn scripted(rate: u32) -> ScriptedRates {
    ScriptedRates::parsed(&rate.to_string())
}
