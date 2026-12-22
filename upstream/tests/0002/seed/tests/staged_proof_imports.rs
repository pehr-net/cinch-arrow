//! A module whose proof names an imported function builds with that module.
mod common;
use common::cinch_corpus::source;

/// The proof needs no unfolding (`x - 0 == x`), but naming `sub-of` brings its body into
/// `fixture/seven`, which must still publish only its own definitions: `fixture/sub`'s
/// object provides `sub-of`.
#[test]
fn a_proof_over_an_imported_function_does_not_republish_it() {
    let dir = common::project(
        "staged_proof_imports",
        &[
            ("Main.cinch", source("staged_proof_imports", "main")),
            ("fixture/sub.cinch", source("staged_proof_imports", "sub")),
            ("fixture/seven.cinch", source("staged_proof_imports", "seven")),
        ],
    );
    assert_eq!(common::run_executable(&dir, "Main.cinch").unwrap(), 7);
    common::cleanup(&dir);
}
