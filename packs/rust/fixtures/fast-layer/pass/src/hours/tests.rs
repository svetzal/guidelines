//! Names that sound like the outside world, and none of it is reached.

use std::cell::RefCell;
use std::collections::HashMap;
use std::env::VarError;
use std::net::{IpAddr, Ipv4Addr};
use std::process::{Command, ExitCode};
use std::time::{Duration, Instant};

use super::{is_open, Clock, HourStore};

#[derive(Default)]
struct Held(RefCell<HashMap<String, String>>);

impl HourStore for Held {
    fn read_to_string(&self, name: &str) -> Option<String> {
        self.0.borrow().get(name).cloned()
    }

    fn write(&self, name: &str, text: &str) {
        self.0.borrow_mut().insert(name.into(), text.into());
    }
}

struct At(u32);

impl Clock for At {
    fn now(&self) -> u32 {
        self.0
    }
}

/// A module of the tests with the name of a real one.
mod fs {
    pub fn read_to_string(name: &str) -> String {
        format!("{name}: 9-17")
    }
}

#[test]
fn the_counter_is_open_in_its_hours() {
    let store = Held::default();
    store.write("hours", "9-17");
    assert!(is_open(&store, &At(9)));
    assert!(!is_open(&store, &At(17)));
    assert_eq!(At(9).now(), 9);
}

#[test]
fn a_module_of_our_own_is_not_the_disk() {
    assert_eq!(fs::read_to_string("hours"), "hours: 9-17");
}

#[test]
fn plain_values_reach_nothing() {
    assert!(IpAddr::from(Ipv4Addr::new(127, 0, 0, 1)).is_loopback());
    assert_ne!(VarError::NotUnicode("hours".into()), VarError::NotPresent);
    assert_eq!(format!("{:?}", ExitCode::from(0)), format!("{:?}", ExitCode::SUCCESS));
    assert_eq!(Duration::from_secs(60), Duration::from_millis(60_000));
}

#[test]
fn a_request_can_be_built_and_never_sent() {
    let url = "http://unused.invalid/hours".parse().unwrap();
    let request = reqwest::Request::new(reqwest::Method::GET, url);
    assert_eq!(request.url().path(), "/hours");
}

#[test]
fn a_command_can_be_read_and_never_started() {
    let mut command = Command::new("open-counter");
    command.arg("--now");
    assert_eq!(command.get_args().count(), 1);
}

#[test]
#[ignore = "measures the real clock, so it runs only on request"]
fn is_quick() {
    let started = Instant::now();
    is_open(&Held::default(), &At(9));
    assert!(started.elapsed() < Duration::from_secs(1));
}
