//! Runs one check: reads the arguments, and prints a verdict or the reason why there
//! is none.

use std::io::{self, Write};
use std::panic;
use std::process::ExitCode;
use std::thread;

use rust_adherence::protocol::Request;
use rust_adherence::refusal::Refusal;
use rust_adherence::tree::Disk;

/// A syntax tree is as deep as the code it is of, and generated code can be very deep.
/// Only what is used of the stack takes memory.
const STACK: usize = 256 * 1024 * 1024;

fn main() -> ExitCode {
    // The report of a panic would come before the reason on standard error.
    panic::set_hook(Box::new(|_| {}));
    match answered().and_then(|document| print(&document)) {
        Ok(()) => ExitCode::SUCCESS,
        Err(refusal) => {
            // Nobody is left to tell when standard error is closed too.
            let _ = writeln!(io::stderr(), "{refusal}");
            ExitCode::FAILURE
        }
    }
}

fn answered() -> Result<Vec<u8>, Refusal> {
    let mut request = Request::parse(std::env::args_os().skip(1))?;
    // The folders above a path such as `.` show only in its full form.
    if let Ok(full) = std::fs::canonicalize(&request.workspace) {
        request.workspace = full;
    }
    thread::Builder::new()
        .stack_size(STACK)
        .spawn(move || request.answer(&Disk))
        .map_err(|fault| Refusal::Stopped(fault.to_string()))?
        .join()
        .unwrap_or_else(|payload| {
            let fault = payload
                .downcast_ref::<String>()
                .map(String::as_str)
                .or_else(|| payload.downcast_ref::<&str>().copied());
            Err(Refusal::Stopped(fault.unwrap_or("a panic").to_string()))
        })
}

fn print(document: &[u8]) -> Result<(), Refusal> {
    let mut out = io::stdout().lock();
    out.write_all(document)
        .and_then(|()| out.write_all(b"\n"))
        .and_then(|()| out.flush())
        .map_err(|fault| Refusal::Unwritable(fault.to_string()))
}
