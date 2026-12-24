#![no_main]

libfuzzer_sys::fuzz_target!(|net: u16| {
    let _ = parcels::gross(net.into());
});
