//! The rule is pure, and its tests reach outside all the same.

use std::fs::write as put;
use std::process::Command;
use std::thread;
use std::time::{Duration, SystemTime};

use super::*;
use crate::store::FileStore;

struct RealHour;

impl Clock for RealHour {
    fn now(&self) -> u32 {
        let since = SystemTime::now().duration_since(SystemTime::UNIX_EPOCH);
        (since.unwrap().as_secs() / 3600 % 24) as u32
    }
}

#[test]
fn the_counter_is_open_all_day() {
    let folder = std::env::temp_dir();
    put(folder.join("hours"), "0-24").unwrap();
    thread::sleep(Duration::from_millis(1));
    assert!(is_open(&FileStore { folder }, &RealHour));
}

#[test]
fn a_file_is_removed_inside_an_assertion() {
    assert!(std::fs::remove_file("no-such-file").is_err_and(|error| error.raw_os_error().is_some()));
}

#[test]
fn a_program_is_started() {
    assert!(Command::new("true").status().is_ok());
}
