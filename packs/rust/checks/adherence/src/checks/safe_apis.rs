//! Does a library hand its callers raw native functions, or data that anybody can change?

use serde_json::json;

use super::answer::Answer;
use super::ffi_docs::{is_binding, is_generated};
use super::low_level::{low_level, shown};
use crate::facts::{Home, Kind, Visibility};
use crate::libraries::libraries;
use crate::module::Module;
use crate::public_api::{public_functions, public_modules};
use crate::verdict::{Place, Verdict};
use crate::workspace::Workspace;

/// Judge the project.
pub fn check(workspace: &Workspace) -> Verdict {
    let mut raw: Vec<(String, Place)> = Vec::new();
    let mut in_raw_modules: Vec<Place> = Vec::new();
    let mut unsafe_functions: Vec<Place> = Vec::new();
    for library in libraries(workspace) {
        let is_binding = is_binding(workspace, library.package);
        for public in public_modules(&workspace.modules, library.root) {
            let is_raw = is_binding
                || library.is_beside_a_program
                || is_generated(public.module)
                || says_it_is_raw(public.module, public.home);
            for (name, place) in offered(public.module, public.home) {
                if is_raw {
                    in_raw_modules.push(place);
                } else {
                    raw.push((name, place));
                }
            }
        }
        let functions = public_functions(&workspace.modules, library.root).into_iter();
        let functions = functions.filter(|it| {
            matches!(
                it.item.kind,
                Kind::Function {
                    is_unsafe: true,
                    ..
                }
            )
        });
        unsafe_functions.extend(functions.map(|it| it.module.at(it.item.line)));
    }
    let labels = |places: &[Place]| places.iter().map(Place::label).collect::<Vec<_>>();
    let found = low_level(workspace);
    let signals = json!({
        "unsafe_code": found.iter().map(|it| json!({
            "package": it.package,
            "places": labels(&it.places),
        })).collect::<Vec<_>>(),
        "raw_items_for_callers": raw.iter().map(|(name, place)| json!({
            "where": place.label(),
            "name": name,
        })).collect::<Vec<_>>(),
        "unsafe_functions_for_callers": labels(&unsafe_functions),
    });
    if found.is_empty() && raw.is_empty() && in_raw_modules.is_empty() {
        let reason = "there is no unsafe code here that touches memory";
        return Verdict::not_applicable(signals, reason, Vec::new());
    }
    let mut answer = Answer::default();
    if !raw.is_empty() {
        let (names, places): (Vec<String>, Vec<Place>) = raw.into_iter().unzip();
        let text = format!(
            "a library gives its callers {} with no safe function around: {}",
            names.join(", "),
            shown(&places)
        );
        answer.fault(text, places);
    }
    if !in_raw_modules.is_empty() {
        let text = format!(
            "native functions or changeable statics can be reached in a binding, where the name says \
             that they are raw, or beside a program: is there a safe way to do the same? ({})",
            shown(&in_raw_modules)
        );
        answer.question(text, in_raw_modules);
    }
    if !unsafe_functions.is_empty() {
        let text = format!(
            "a library offers its callers {} unsafe function(s): can each one check what it needs, \
             or is there a safe one beside it? ({})",
            unsafe_functions.len(),
            shown(&unsafe_functions)
        );
        answer.question(text, unsafe_functions);
    }
    answer.into_verdict(
        signals,
        "A check cannot tell whether a safe function around unsafe code checks everything that \
         the code needs.",
    )
}

/// The public foreign functions and `static mut`s directly in a module.
fn offered(module: &Module, home: Home) -> Vec<(String, Place)> {
    let foreign = module.facts.foreign.iter().filter(|it| {
        !it.is_offered
            && it.visibility == Visibility::Public
            && it.home == home
            && !it.in_test_scope
    });
    let statics =
        module.facts.mutable_statics.iter().filter(|it| {
            it.visibility == Visibility::Public && it.home == home && !it.in_test_scope
        });
    let foreign = foreign.map(|it| (format!("the native function {}", it.name), it.line));
    let statics = statics.map(|it| (format!("static mut {}", it.name), it.line));
    let found = foreign.chain(statics);
    found.map(|(name, line)| (name, module.at(line))).collect()
}

/// Does the name of a module, or of one around it, tell a caller what to expect?
fn says_it_is_raw(module: &Module, home: Home) -> bool {
    let inline = match home {
        Home::Item(at) => module.facts.items[at].path.as_str(),
        Home::File | Home::Block => "",
    };
    let path = format!("{}::{inline}", module.path_in_package).to_lowercase();
    let mut words = path.split(|letter: char| !letter.is_alphanumeric());
    words.any(|word| {
        [
            "ffi", "sys", "raw", "binding", "bindings", "native", "c", "capi",
        ]
        .contains(&word)
    })
}

#[cfg(test)]
mod tests {
    use serde_json::json;

    use super::check;
    use crate::testing::{krate, read};

    fn followed(source: &str) -> serde_json::Value {
        check(&krate(&[("src/lib.rs", source)])).into_json()["followed"].clone()
    }

    #[test]
    fn a_caller_gets_no_raw_function() {
        assert_eq!(followed("extern \"C\" { pub fn a(); }"), json!(false));
        assert_eq!(
            followed("pub mod b { extern \"C\" { pub fn a(); } }"),
            json!(false)
        );
        assert_eq!(followed("pub static mut A: u8 = 0;"), json!(false));
        for source in [
            "extern \"C\" { fn a(); } pub fn b() { unsafe { a() } }",
            "mod b { extern \"C\" { pub fn a(); } }",
            "mod b { pub static mut A: u8 = 0; } fn c() { unsafe { b::A = 1 } }",
        ] {
            assert_eq!(followed(source), json!(null), "{source}");
        }
    }

    #[test]
    fn a_person_judges_what_says_that_it_is_unsafe() {
        let binding = "extern \"C\" { pub fn a(); }";
        let of = |name: &str, source: &str| {
            let manifest = format!("[package]\nname = \"{name}\"");
            let files = [("Cargo.toml", manifest.as_str()), ("src/lib.rs", source)];
            check(&read(&files).unwrap()).into_json()
        };
        for verdict in [
            of("a", &format!("pub mod ffi {{ {binding} }}")),
            of("a-sys", binding),
            of(
                "a",
                &format!("// This file is automatically generated.\n\n{binding}"),
            ),
            of("a", &binding.repeat(10)),
            of("a", "pub unsafe fn a() {}"),
        ] {
            assert_eq!(verdict["followed"], json!(null));
            assert_eq!(verdict["to_judge"].as_array().unwrap().len(), 1);
        }
    }

    #[test]
    fn safe_code_has_nothing_to_hide() {
        let verdict = check(&krate(&[("src/lib.rs", "pub fn a() {}")]));
        assert_eq!(verdict.into_json()["applicable"], json!(false));
    }
}
