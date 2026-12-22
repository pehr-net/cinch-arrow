//! A module whose proof mentions an imported function builds with that module.
mod common;
use common::cinch_corpus::source;

/// The proof brings the imported body into the module so it can be unfolded;
/// the module still publishes only its own definitions.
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
