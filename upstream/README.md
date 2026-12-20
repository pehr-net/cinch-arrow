# Changes offered to Cinch

Patches against Cinch at commit `19f6497a8f86`, the pin in `infra/conf.py`, from what
building an Arrow implementation in Cinch taught us. Nothing here has been sent: each item
goes upstream only when Pehr decides to send it, and the reason it would be valued upstream
is written beside it, because a finished patch is not by itself a reason.

**Every item is held** (Pehr, 2026-12-20). Where a branch upstream already does the same
work, we expect that branch to land, and offer nothing that would compete with it.

## Rules for a compiler patch

- **A speed patch must not leave provable code behind.** Cinch's point is code whose safety
  the checker proves, so a patch that speeds up unchecked code (wrapping `I64` positions, no
  bound evidence) and not the proved form of the same code widens the price of a proof, and
  a production team then picks the unchecked one. Every speed patch is measured on both
  forms of one workload, and the series is extended until the proved form is within noise of
  the unchecked one, or the gap is named with its cause as the next item. The workload is
  cinch-flatbuffers' reader bench: `python3 infra/run.py --bench --patched` there times
  the shipped `I64` reader against one proved in bounds, 2M table reads each.
- **Fetch upstream every few hours while working on a patch** (`python3 infra/upstream.py
  --watch`). Main merges dozens of compiler changes a day; a patch is checked against
  today's main, and against any branch doing the same work, before it is called ours to
  offer.

## Where each item stands, 2026-12-20

Checked against main `f73e3d019` and every upstream branch with commits not on main
(`python3 infra/upstream.py --watch`; the branch scan and builds in
[docs/cinch-upstream.md](../docs/cinch-upstream.md)). No upstream issue or pull request
mentions any item.

| Item | On main | Branch doing the same work | Ours to offer? |
| --- | --- | --- | --- |
| 20, compiler 0001 and 0002 (prims not inlined) | Still slow | Yes: `lane/research-20261218-aegraph` makes a local `alwaysinline` copy of each imported prim. Not merged; it conflicts with main and predates main's `GlobalId` | No. Expect aegraph. After it lands, re-time `sum` without the flag, the one case where ours is still ahead |
| 18, compiler 0003 (`twice` miscompiled at -O2) | Still exits 1 | None; aegraph still exits 1 | Yes, unchanged on main |
| 21, compiler 0004 (closure crash with `--interface-optimisations`) | Still crashes the bench | aegraph on main runs the bench without crashing, but keeps the skip that causes it, so it may only hide the bug | Wait: re-test once aegraph lands; a smaller reproducer would settle it. Rebased as `main/0004-*` |
| 25 (a type named `Task` is linear) | Still compares the bare name | None | Yes; no patch yet |
| 13, docs 0001 (`#[diverges]` on a foreign import) | Main's compiler still refuses all three of reference 15's examples | None | Yes, rebased as `main/docs-0001-*` |
| docs 0002 to 0009 | Apply unchanged; the three examples they add run on main; the `<=` termination rule is unchanged | None (branches touching the same words change only test fixtures or add a warning) | Yes |
| 22, 23, 24 (three diagnostics) | Same messages on main | None | Yes; no patch yet |
| 29, compiler 0005 (proved code pays for instance-method calls) | Main `f5cb1c017` (fetched 2026-12-20 11:15) still defaults to module scope; 0005 applies unchanged | None found | Yes |

## Compiler

| Patch | Item | What it changes | Evidence | Why upstream would want it |
| --- | --- | --- | --- | --- |
| `compiler/0001-*` | 20 | Refactor, no change in output: a prim's units are built from its plan, so a caller can build them for a prim whose definition the program does not carry | Compiles alone on the pinned source and as 0002's base (`--series`); it moves code and changes no decision | Makes 0002 a small change |
| `compiler/0002-*` | 20 | An executable built against a prebuilt base artifact copies each standard-library `prim` it calls, `linkonce_odr`, with its closure accessor, as an object build already does, so LLVM can inline it | A masked sum written with standard-library operations: 12.6 ns a value pinned, 3.0 with 0001 to 0003, 0.4 with all four and `--interface-optimisations`, the same as Arrow C++ (pyarrow) in the same run. All 91 gold cases pass at `--opt-level 2` ([docs/performance-path.md](../docs/performance-path.md)) | Reference 01 promises SIMD at `--opt-level 2`; without this, any loop over standard-library arithmetic makes a call per operation and cannot vectorise |
| `compiler/0003-*` | 18 | A callee the module does not define is taken as the worst case when inferring a caller's `memory`, `speculatable`, `willreturn` and `nofree` | A 9-line program exits 1 at `--opt-level` 1 to 3 and 0 at 0: `twice.j` is marked `memory(none) speculatable` though it calls `string-concat`, and LLVM merges two calls, freeing one string twice | A wrong answer, then a use-after-free, only in optimised builds. Stands alone on the pinned source |
| `compiler/0004-*` | 21 | Closure-set lowering keeps out every closure created in a body its scan skips, a specialised clone of an imported unfolding among them | With `--interface-optimisations`, the bench's `sum` mode exited 71 ("reference count operation on a freed or corrupt block") and `slots` segfaulted, pinned compiler included; with 0004 every mode agrees with pyarrow and all 91 gold cases pass. The clone `data/list.foldr@OR.sp37.sp128` was traced after each pass: the rewrite turned the `array-sum` closure it passes to itself into the tag `0` | Memory corruption from a documented flag on ordinary higher-order code. Stands alone on the pinned source |

| `compiler/0005-*` | 29 | A build at `--opt-level 2` or above defaults to `--lowering-scope whole`, so instance methods (`Add_Nat.+`, `Ord_I64.<`) inline; an explicit scope still wins, and checking is unchanged | cinch-flatbuffers' reader, 2M table reads, with 0001 to 0004: a reader whose every load is proved in bounds over `Nat` goes from 0.73 to 0.43 s; the same reader on unchecked `I64` positions from 0.52 to 0.39 s. Build time and memory unchanged (8.4 against 7.8 s, 400 MB). All 91 gold cases pass at `--opt-level 2`; the proved reader's 51 tests pass. Measured by cinch-flatbuffers' checked-in bench, the gap is wider: 0.42 s unchecked against 0.55 s proved (pinned: 0.89 against 0.90), and the same proved reader text ran in 0.37 s inside another program, so whole-program lowering's result depends on the rest of the program. The series does not yet meet the first rule above; the cause is the next item | Without it, stating a bound over `Nat`, as reference 06 teaches, costs a call per operation, and proved code loses to unchecked code by 40% |

`python3 infra/upstream.py --series` checks that the series compiles a patch at a time and
says which patches stand alone on the pinned source.

Against upstream main, see the table above.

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
