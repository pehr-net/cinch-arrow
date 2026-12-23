//! Links the `embed` bench (src/bin/embed.rs) with the Cinch library named by
//! `CINCH_ARROW_LIB`, a `libcinch_arrow.so` or `libcinch_arrow.a` built by
//! `cinch-project --lib`; a shared one is found at run time through an rpath. Only the
//! bench is linked with it: the library and cdylib never are.
use std::path::Path;

fn main() {
    println!("cargo:rerun-if-env-changed=CINCH_ARROW_LIB");
    let Ok(lib) = std::env::var("CINCH_ARROW_LIB") else { return };
    println!("cargo:rerun-if-changed={lib}");
    println!("cargo:rustc-link-arg-bin=embed={lib}");
    // A static Cinch library carries text relocations (project/README.md, "Library
    // mode"), which a position-independent executable takes only when told to.
    if lib.ends_with(".a") {
        println!("cargo:rustc-link-arg-bin=embed=-Wl,-z,notext");
    }
    if lib.ends_with(".so") {
        if let Some(dir) = Path::new(&lib).parent() {
            println!("cargo:rustc-link-arg-bin=embed=-Wl,-rpath,{}", dir.display());
        }
    }
}
