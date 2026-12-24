fn main() {
    cc::Build::new().file("native/scale.c").compile("scale");
}
