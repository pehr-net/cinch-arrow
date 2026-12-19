# Changes offered to Cinch

Patches against Cinch at commit `19f6497a8f86`, the pin in `infra/conf.py`, from what
building an Arrow implementation in Cinch taught us. Nothing here has been sent: each item
goes upstream only when Pehr decides to send it, and the reason it would be valued upstream
is written beside it, because a finished patch is not by itself a reason.

`python3 infra/upstream.py` applies every patch below to a copy of the pinned checkout on the
VM and builds that compiler beside the pinned one; `python3 infra/check.py --patched` runs
any steps with it. The friction log in the [README](../README.md#friction-log) has the
full story of each item; the numbers below are its item numbers.

## Compiler

| Patch | Item | What it changes | Evidence | Why upstream would want it |
| --- | --- | --- | --- | --- |
| `compiler/0001-*` | 20 | An executable built against a prebuilt base artifact copies each standard-library `prim` it calls, `linkonce_odr`, with its closure accessor, as an object build already does, so LLVM can inline it | A masked sum written with standard-library operations: 12.6 ns a value pinned, 3.0 patched, under 1 patched with `--interface-optimisations` (Arrow C++: 0.5 to 0.6). All 91 gold cases pass at `--opt-level 2` ([docs/performance-path.md](../docs/performance-path.md)) | Reference 01 promises SIMD at `--opt-level 2`; without this, any loop over standard-library arithmetic makes a call per operation and cannot vectorise |
| `compiler/0002-*` | 18 | A callee the module does not define is taken as the worst case when inferring a caller's `memory`, `speculatable`, `willreturn` and `nofree` | A 9-line program exits 1 at `--opt-level` 1 to 3 and 0 at 0: `twice.j` is marked `memory(none) speculatable` though it calls `string-concat`, and LLVM merges two calls, freeing one string twice | A wrong answer, then a use-after-free, only in optimised builds |

Found, not patched: `--interface-optimisations` with the stored standard library makes
programs that pass a function as a value fail with a reference-count error, with the pinned
compiler too. Reproducer and status in [docs/performance-path.md](../docs/performance-path.md);
a small reproducer is the next step before it can be offered.

## Documentation and doc comments

Each applies to the pinned checkout. Every example the patches add runs as marked with the
pinned compiler, and the patched chapters' examples otherwise behave as before (three
`#[diverges]` examples that failed now pass).

| Patch | Item | Change |
| --- | --- | --- |
| `docs/0001-*` | 13 | `#[diverges]` comes off four foreign-import examples in reference 15, which the compiler refuses verbatim; reference 23's table names functions only |
| `docs/0002-*` | 17 | Reference 15: Rust code links as a shared library; a static one clashes with the runtime's allocator symbols |
| `docs/0003-*` | 6, 7, 8 | Reference 02: `try` and `catch` in the keyword table; what a contextual keyword at a line's start does; how to read a keyword reported as a token |
| `docs/0004-*` | 14 | Reference 09: the three types `main` accepts, and the spelling with two effects |
| `docs/0005-*` | 11 | Reference 06: a branch fact attaches to a variable, not a projection, with a running example |
| `docs/0006-*` | 5 | Reference 07: without a manifest, the source root is the entry file's directory |
| `docs/0007-*` | 12 | Reference 08: a section on termination of executable recursion, its five rules, two running examples |
| `docs/0008-*` | 15 | `Effect.Process`: `process-args` is a value, bound with `<-`, not called with `()` |
| `docs/0009-*` | 16 | `Data.String`: which argument of `string-substring-index` is the needle |

## Not patched

| Item | Why not |
| --- | --- |
| 1, 2 | Build-system choices (committing the generated parser, where the runtime builds) that upstream should weigh; the README gives the alternatives |
| 3, 4, 19 | Diagnostics and CLI output: small, but each is a choice of wording upstream owns |
| 9, 10 | Language-design questions (redefining `Array`, Haskell's `DoAndIfThenElse`) as much as docs |

## Reconnaissance, not claims

Running each `cinch:run`, `cinch:check` and `cinch:reject` block of references 02, 06,
08, 09 and 15 alone with the pinned compiler, 24 of 106 behave differently from their
marker (21 after these patches). Some depend on definitions from an earlier block, so a
harness that runs blocks one at a time is not the docs' own; the rest may be real
divergences between the docs and the seed compiler. Worth asking upstream how the examples
are tested before treating any of them as an error.
