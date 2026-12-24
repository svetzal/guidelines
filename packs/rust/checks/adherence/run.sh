# Runs one Rust check. An entry point in packs/rust/checks/ sets `intent` and `here`, the
# folder that it is in, and reads this file in. ../../../../checks/README.md has the protocol.
#
# The program is built once for each state of its source, into a cache outside this
# tree. The cache is keyed by a SHA-256 over Cargo.toml, Cargo.lock and everything
# under src/. Only POSIX tools are used, and cargo when the program is not there yet.

name=rust-adherence

refuse() {
  printf '%s\n' "$1" >&2
  exit 1
}

# One line for each file, with its hash and its path. The hash of those lines is the
# digest, so a file that moves or changes gives another one.
digest() {
  if command -v sha256sum >/dev/null 2>&1; then
    set -- sha256sum
  else
    set -- shasum -a 256
  fi
  CDPATH= cd -- "$crate" &&
    find Cargo.toml Cargo.lock src -type f -exec "$@" {} + | LC_ALL=C sort | "$@"
}

# Several checks can start on an empty cache. Each builds into a folder of its own and
# moves the finished program into place, so none sees half of one. A cargo that knows
# build.build-dir compiles only once for all of them.
build() {
  command -v cargo >/dev/null 2>&1 ||
    refuse "The Rust checks need cargo to build $name, and there is no cargo on the PATH."
  own=$cache/$digest.$$
  said=$(mkdir -p "$cache/$digest/release" "$own" 2>&1) ||
    refuse "The folder $cache/$digest cannot be made, and the Rust checks keep $name there.
$said"
  trap 'rm -rf "$own"' EXIT
  trap 'exit 1' HUP INT TERM
  # From the crate, so that no settings of the folder a person is in apply.
  said=$(CDPATH= cd -- "$crate" && CARGO_BUILD_BUILD_DIR=$cache/$digest/build \
    cargo build --release --locked --target-dir "$own" 2>&1) ||
    refuse "The Rust checks cannot run, because cargo could not build $name.
$said"
  # Cargo gives each of them a hard link to one file, and GNU mv does not replace a file
  # with another link to it. A copy is a file of its own.
  { cp "$own/release/$name" "$own/$name" && mv -f "$own/$name" "$program"; } 2>/dev/null ||
    refuse "The Rust checks cannot run, because cargo built no $name in $own/release.
$said"
  rm -rf "$own"
  trap - EXIT HUP INT TERM
}

crate=$here/adherence
if [ -z "${XDG_CACHE_HOME:-}${HOME:-}" ]; then
  refuse "The Rust checks need HOME or XDG_CACHE_HOME to be set, to keep $name there."
fi
cache=${XDG_CACHE_HOME:-$HOME/.cache}/guidelines-checks/$name
case $cache in
  /*) ;;
  *) cache=$PWD/$cache ;;
esac

digest=$(digest 2>/dev/null)
digest=${digest%% *}
[ ${#digest} -eq 64 ] ||
  refuse "The Rust checks need sha256sum or shasum, and read access to $crate."
program=$cache/$digest/release/$name

[ -x "$program" ] || build
exec "$program" "$intent" "$@"
