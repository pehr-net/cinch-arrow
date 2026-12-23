# Changes offered to Cinch: the Cinch Patch Series

The Cinch Patch Series, one of our three Cinch projects (README.md, "Three projects"):
patches against Cinch at commit `e5cec2255531`, the pin in `infra/conf.py`, from what the
ports and the bindings taught us. Each item goes upstream only when Pehr decides to send it,
and the reason it would be valued upstream is written beside it, because a finished patch is
not by itself a reason. One has been sent: 0014, as iand675/cinch#351.

**The compiler patches are parked** (Pehr, 2026-12-20) in `parked-seed/`. Each changes the
Rust seed (`seed/`, Stage 0), which bootstraps Cinch; the compiler users install is Stage
3, written in Cinch (`compiler/`), with an optimiser of its own. Every speed figure below
was measured on the seed. Performance work starts again from an evaluation on Stage 3
([docs/stage3-evaluation.md](../docs/stage3-evaluation.md)); a parked patch returns only
where Stage 3 shows the same gap, then changed where Stage 3 has it.
`parked-seed/compiler/0008-*` and `0009-*` (a literal reaching a callback through a join
point; no literal clone of a parameter the recursion changes) were built and measured on
main only and never entered the table below. `infra/upstream.py` applies `upstream/compiler/`,
which holds only the seed half of a checker change our code needs ("Seed halves" below), and
the documentation patches.

- **A compiler patch states which compiler it changes, and is measured on Stage 3.** A
  speed gap is real for users only where the compiler they install has it.

**Every item is held** (Pehr, 2026-12-20). Where a branch upstream already does the same
work, we expect that branch to land, and offer nothing that would compete with it.

## Rules for a compiler patch

- **Our code compiles on both compilers, the Rust seed and Stage 3** (Pehr, 2026-12-21). A
  form one of them refuses is not written in our code until both accept it, so a checker
  patch that admits a new form comes as a pair, one change to each compiler, each proved
  on the same accept and refuse cases. The seed half lives in `compiler/` (applied by
  `infra/upstream.py`), the Stage 3 half in `stage3/`, and each row names its partner.
- **A speed patch must not leave the more strongly stated form behind.** Cinch's point is
  code whose properties the checker proves, so a patch that speeds up code in its cheapest
  form (wrapping `I64` positions) and not the same code stated more strongly (exact `Nat`
  positions, bounds as evidence) widens the price of stating it, and a production team then
  picks the cheap form. Every speed patch is measured on both forms of one workload, and
  the series is extended until the strong form is within noise of the cheap one, or the gap
  is named with its cause as the next item. The workload is cinch-flatbuffers' reader
  bench: `python3 infra/run.py --bench --stage3` there times the shipped reader on `I64`
  positions against one on `Nat` positions, 2M table reads each; both are proved in bounds.
- **Speed is Stage 3's** (Pehr, 2026-12-22). Stage 3 is the compiler users install, and
  its behaviour and speed are where Cinch succeeds or fails; nobody needs the Rust seed to
  be faster. A patch's speed is measured on Stage 3, and the seed's own speed is not a
  question we pursue. The seed still has to accept and refuse what Stage 3 does.
- **A speed gap that can be closed without weakening a proof is closed in the compiler,
  not in every program.** Where today's compiler is fast only when the author restructures
  code by hand (a branch per width so constant-argument clones fire, `if` in place of
  `case decide`), and a compiler change can give the plainly written form the same speed
  with the same proofs, that change is a patch here. A workaround a library documents is
  paid again by every developer who writes the next loop; a patch is paid once. The hand
  form stays only until the patch lands, and the patch is measured against it.
- **Fetch upstream every few hours while working on a patch** (`python3 infra/upstream.py
  --watch`). Main merges dozens of compiler changes a day; a patch is checked against
  today's main, and against any branch doing the same work, before it is called ours to
  offer.

## How an item reaches upstream

Each item goes as its own pull request, and only when Pehr decides to send that item.

- **The fork** is `github.com/pehr-net/cinch`, made with upstream's `main` only. A pull
  request's branch is pushed there and opened against `iand675/cinch` `main`.
- **Branches are built and tested in the VM** and carried to wasilla as a git bundle, then
  pushed from `~/src/cinch-fork.git`, a bare copy that is never checked out and has hooks
  off. The GitHub token stays on wasilla, never in the VM, where Cinch code runs.
- **Upstream's form, from its `AGENTS.md`.** A checker feature is done only when the
  self-hosted compiler matches the seed, which is our own pairing rule. Tests are Cinch
  files under `seed/tests/cinch/<suite>/<case>.cinch` carrying a `-- expect:` comment
  (`check`, `refuse "needle"` or `run N`), loaded with `common::cinch_corpus::source`, and
  run through `common::source_frontend` so the same case passes on the seed and, through
  `tooling/run-stage-targets.sh --stage 3`, on Stage 3. Our accept and refuse cases become
  those files. The gates a lane keeps are the Stage 3 fixed point
  (`tooling/bootstrap.sh --seed-stage3 auto check`), `cargo test --lib`, smokes and leak
  checks. Upstream's lanes are `lane/<name>` branches landed by its integration train; a
  pull request from a fork waits for a maintainer to board it.
- **A branch holds one improvement and nothing else:** its commits and the cases that show
  it. Each message stands on its own: it names no repository of ours, and every claim in it
  is one a maintainer can see from the branch, a test case or a reproducer in the message.
  The friction log stays in our README and is not sent; a documentation fix found there
  reaches upstream as a docs branch like any other.

## Stage 3 compiler (`stage3/`)

Patches to the self-hosted compiler (`compiler/`) and its build crate
(`tools/cinch-bootstrap`), against main `afc1a8f94` (2026-12-21), built with
`python3 infra/stage3.py build --patched` (applies `stage3/*.patch` in order, in
`work/cinch-stage3-up`, and stops at one that does not apply) and used with
`infra/stage3.py program --patched` (whose driver links the patched crate).

**Each patch is one change for one reason, and stands alone.** No two touch the same
function; two share a file (0009 and 0013 both edit `core/reduce.cinch`, in different
functions). Each applies by itself to main and in order (`git apply --check`, 2026-12-21). Where one
patch's evidence needs another's, the row says so: 0009's region case needs 0003, its plain
case does not. Built alone to Stage 1 (`infra/stage3.py build --only N --stages 1`,
2026-12-21): with 0009 only, a plain `Box`'s guarded `get` is accepted and its unguarded
and off-by-one calls refused, while a region `Box`'s `get` cannot be declared; with 0003
only, the region `get` is declared and every guarded call, plain or region, is refused. With 0013 only, `i <= wrapping-sub-i64 n 4` under `0 <= i` and the bounded `wrapping-add-i64` guard are accepted before a word load, and the open sum, the off-by-one, the wrapping subtraction and the missing lower bound refused; with 0012 only, all of them are refused. A patch that does two things is split, and a fix found while writing one is
its own patch. No upstream branch touches these spots (0001 and 0002
checked 2026-12-20 over the 80 most recent). The number 0005 is unused (its first form is in
`superseded/`). `held/0010` is the export half of friction 9's fifth gap, not applied: alone
it moves the refusal from the exporting module to every module that imports it. Arrow needs none of it: with 0001 to 0013, `main.cinch` runs and the
integration driver passes the gold files, 91 of 91 (2026-12-21). With 0015 added, the
patched series builds itself through stage 3 and the driver Stage 3 builds passes the gold
files, 91 of 91 (`infra/stage3.py gold --patched`, chatg, 2026-12-23).

**A number names one change, across every directory.** `compiler/0004` and `stage3/0004` are
one fix made in each compiler, `tests/0014` is `compiler/0014`'s test, and so on, so a new
change takes the next number unused in all of upstream/, whichever compiler it is for.
0015 is the first Stage 3 change with no seed half. The rule covers the fork's branches too,
whoever writes them: a revision of a patch is a different patch and takes its own number
(0017 to 0035 revise earlier ones, below), and a documentation branch keeps its `d` with a
number from the same sequence.

The `crates` and `pypi` routes (project/README.md, "Calling Rust and Python") need no patch
and have none: a foreign import's symbol is any string and Stage 3 emits it as written, so
the driver builds the bridge the symbols name. What a route-gated Stage 3 option could add,
if one is wanted, is in docs/cross-language.md, "The crates and pypi routes".

| Patch | Friction | What it changes | Evidence | Why upstream would want it |
| --- | --- | --- | --- | --- |
| `stage3/0001-*` | 11 | When a module's generated units cannot be indexed, the refusal names the cause (a unit the library object already provides, a unit emitted twice, a unit with no symbol), the symbol, and the unit row's text fields; before, all three said only "source and provider symbols collide" | The FlatBuffers build went from that sentence to "unit flatbuffers/build.abs-of is already provided by the library object", which led to the reproducer behind 0002 in one run. One new function beside the check; the three call sites print it; no signature changes | A refusal that names nothing cannot be acted on by the person who hits it, and this one fires on ordinary user code (0002) |
| `stage3/0002-*` | 12 | A module's default library roots exclude definitions of other modules when the compile knows its own (the export contexts name them); with no contexts nothing changes | Eight-line reproducer in the patch (a library module's proof mentions an imported function): refused on Stage 3, exit 7 on the seed and on Stage 3 with 0002. It unblocked cinch-flatbuffers' whole suite. Four lines changed | Any library module that proves something about an imported function cannot be built on Stage 3: the proved style the docs teach fails exactly where code is split into modules |
| `stage3/0003-*` | 9 | A precondition may call a word-valued function whose signature has quantifiers (`forall {s: Region}.`): `lookup-forall-bv-result` reads the signature past them, and the predicate builds the same `fn:` application it builds for a plain arrow, each argument at its own type. A local or bisimulation function keeps its reading | The friction 9 declaration now checks, and its obligation reads `2 < (fn:len b)` as the plain one does; before, "type mismatch: expected Int, found I64" and "ill-sorted proof predicate". Two earlier attempts (converting at the call's type; teaching the solver an applied index) are gone: the closure check rejected their form | Region-indexed views are how safe buffer code is written; every proved view in a region refused its own declaration |
| `stage3/0004-*` | 13 | A declaration that fails to parse and uses a reserved keyword as a name (a keyword token followed by `:` or `=`: a signature, a method, a parameter, a `let` binder) is refused at the keyword, naming it and the reference anchor; a signature member the parser could not model reports the parser's text, not an elaboration message | `own`, `proof` as methods, `own` at top level, `let own` (3:12), the parameter `spec` (2:5) each say "`own` is a reserved keyword and cannot be used as a name (every reserved word: reference/02-lexical-structure.md#identifiers-and-keywords)"; before, a declaration's slice or "source signature member needs checked default or declaration elaboration". Only declarations that already fail to parse are touched | The reader looks for a syntax error that is not there, and the reserved set holds ordinary words (`own`, `proof`, `spec`, `try`) |
| `stage3/0006-*` | 13 | The retired-form refusal for `target` needs the `rewrite` its message names, as `implicit instance` beside it does | A function named `target` compiles; `target rewrite foo: Int` still gets "`target rewrite` is retired". Before, the function got that message | `target` is not reserved; the refusal named a form the program did not use |
| `stage3/0007-*` | 14 | Every compile of a source file (`run-source`) appends `(in file:line:col)` to each `rung:line:col:` line of its refusal, with the path as given; the rung and the rest of the line are unchanged | `bootstrap.check:3:12: type mismatch: expected Int, found Bool (in single.cinch:3:12)`. One function in the CLI module, one wrapper in the program | An exact `path:line:col` opens in an editor or terminal and lets an agent act without searching a tree; it is the form a labelled bundle already gets |
| `stage3/0008-*` | 14 | `cinch-bootstrap` labels each module's diagnostics with the module's file in the program, replacing the build copy's path; the entry's lines name `Main.cinch` | `lib/bump: ... found Bool (in lib/bump.cinch:6:14)`; a crate test covers it (`diagnostics_name_the_module_file`). Our driver maps `Main.cinch` to the real entry file | Without it, a multi-module build's error names a module, or for the entry nothing, and never a file |
| `stage3/0011-*` | 21 | `Base::import_scalars` gives a program built through `run_pass` from a stage directory the provider's scalar implementations at each call site, as `with_scalar_imports` (since 1f5110689, `CINCH_SCALAR_IMPORTS=1`) gives upstream's own optimised build; the `library.ll` beside the base object is refused unless its hash is the one the interface package records | Arrow's bench at -O2 on Stage 3: the proved column sum over 32M int64 slots 0.31 s to 0.02 s (16.0 ms, 0.5 ns a slot; pyarrow 0.4), the view kernel 9.3 to 0.8 ns a slot; `prim/machine` calls left in the executable 344 to 3; every sum unchanged, gold 91/91. A crate unit test (`a_base_imports_scalars_only_from_the_ir_its_interfaces_record`): another library's IR refused before clang runs, the recorded IR without a scalar implementation a no-op, with one the bitcode; `cargo test --lib` 49/49 on `e5cec2255`. One public method and a split of `Imports::build`; nothing changes for a caller that does not opt in | A program built the way upstream's own tests build one pays an external call for every `wrapping-add-i64` into the prebuilt library: on Stage 3 that, not the proof, was most of a proved loop's cost |
| `stage3/0012-*` | none | The runtime word `cinch.runtime.natFromI64` lowers through `nat-from-i64-fast`, the inline tagging the bytes and array workers use for a count, instead of always calling `cinch_nat_from_i64`; a value past 2^62 - 1 or below 0 still calls it | cinch-flatbuffers' reader bench, ThinLTO, -O2: 96M of 3.73G instructions (2.6%) were that call, one per bounded `u32` load; now none, output unchanged; gold 91/91, FlatBuffers 51/51. Three lines in `runtime-ir` | The standard library's bound for an `I64` load position (`nat-from-i64 i <= n - 4`, as `crypto/ml-dsa` writes it) reaches this word, so every bounds-checked word load paid a runtime call that the same operation, named directly, does not |
| `stage3/0013-*` | 23 | `wrapping-add-i64` and `wrapping-sub-i64` of the base library by an integer literal read as the exact sum and difference where the facts in force prove that value lies in `I64`'s range, through the checker's own prover; elsewhere they are not read, as before | Accepted, each refused before: `0 <= i && i <= wrapping-sub-i64 n 4` before `bytes-load-le32-at b i` (with or without `4 <= n`), and `wrapping-add-i64 i 4 <= n` under `i < 2^31`. Refused: the open sum that can wrap, an off-by-one, a subtraction that wraps, the bound without `0 <= i`. cinch-flatbuffers' reader bench with its `u32` load on the `I64` bound: 2.21G to 1.68G instructions (24%), 0.06 s to 0.05 s; gold 91/91, FlatBuffers 51/51 | The guard a reader of `bytes-load-le32-at`'s signature writes first is refused, and the form that passes routes an `I64` through `Nat` on every load |
| `stage3/0015-*` | 32 | A value of a linear (`%1`) type is updated in place and freed without a count test only where the compiler proved it unique (a fresh allocation, a consumed parameter); the type alone no longer counts as proof, so elsewhere the reuse path tests the count at run time, as it does for every other type. Two clauses removed, in `ownership.cinch` (`term-is-unique-alloc`) and `runtime-ir/match.cinch` (`case-value-mode-u`) | The 30-line reproducer in the patch (a `%1` record threaded through `#[noinline]` helpers) prints 112 on the seed; on Stage 3 it prints 112 by luck and under `CINCH_RC_DEBUG=1` stops with "reference count operation on a freed or corrupt block" (exit 71); cinch-flatbuffers' linear builder segfaulted in `alloc.ctor` the same way. With 0014: 112 under both, no unconditional `cinch_free` of a parameter in the IR; Stage 3 builds itself through stage 3; Arrow's `main.cinch` exits 0 at `--opt 0` and `--opt 2`, RC debug included; FlatBuffers 51/51; its build and read benches unchanged (0.74 to 0.77 s, 0.025 s). The case in `tests/0015` (`perceus_reuse_elision/linear_argument_held_by_its_caller_is_not_freed`, `run 0`) needs no debug mode: the freed cell goes to the records built next, so the value still held reads their fields, and plain Stage 3 exits 1 (`corpus-stage3` fails on main without 0015, through `tooling/run-stage-targets.sh --stage 3`); with 0015 and on the seed it exits 0 (`infra/pr.py check 0015`: bootstrap check 466 s, corpus on the seed 185 s, on Stage 3 127 s, girdwood, 2026-12-23) | Safe code frees memory its caller still holds: a use after free behind a type the language presents as its strongest ownership guarantee |
| `stage3/0036-*` | none | A program with foreign exports and no `main`, a library its caller loads, carries the module constructor the seed emits for every program (`reclaim_init`): `__cinch_reclaim_init`, in `llvm.global_ctors`, calling `cinch_reclaim_enable`. Before, only a program's generated `main` called it, so a library never told the runtime it counts references. One function in `runtime-ir/plan.cinch` (`library-entry`), called in the export-only branch of `runtime-ir.cinch` | With the series and 0036, Stage 3 builds itself through stage 3 (stage 3 in 185 s), and `infra/stage3.py routes` and `package --patched` pass (chatg, 2026-12-23); `libroute_exports.so`'s `.init_array` holds `__cinch_reclaim_init`, and the driver, finding it in the entry's `main.ll`, links no constructor of its own. Without 0036 that library's `.init_array` has no Cinch entry at all, so the runtime never reclaims task bodies or results. Upstream's corpus cannot hold the test: every `run` case has a `main`, and the seed's own library tests assert on objects, not programs; a test in `tools/cinch-bootstrap/tests` building an export-only program is the open question before posting | The runtime's documentation already says "the code generator's global constructor calls it"; Stage 3 is the code generator that did not, so every Stage 3 library leaks what the seed's reclaims |
| `stage3/0009-*` | 9 | A branch on a call's word result is evidence for a precondition: the guard reads `len b` as the same `fn:` application the precondition holds, through the same reader, for a pure call to a defined value | Plain and region `Box`: `if 2 < len b` and `if 0 <= i && i < len b` before `get b i` accepted; unguarded, `get b 3` under `2 < len b`, a guard on another box, another function, the wrong direction or the else branch refused. Before, every guard over an `I64`-returning call was refused, which the seed accepts | Without it a precondition over a call can be stated and never met, except by `decide` |

## Where each item stands, 2026-12-20

Checked against main `f73e3d019` and every upstream branch with commits not on main
(`python3 infra/upstream.py --watch`; the branch scan and builds in
[docs/cinch-upstream.md](../docs/cinch-upstream.md)). No upstream issue or pull request
mentions any item.

| Item | On main | Branch doing the same work | Ours to offer? |
| --- | --- | --- | --- |
| 20 and 29, compiler 0006 (the standard library is linked as an object the optimiser cannot see into) | Main `ac57ce2aa` (fetched 2026-12-20 11:50) still links it at every level; 0006 is unchanged there | `lane/research-20261218-aegraph` copies imported prims as local `alwaysinline` copies, which covers prims only, not wrappers of one prim or functions returning a boxed value | Yes: smaller than aegraph's and covers more. 0001, 0002 and 0005 are superseded by it (`superseded/`) |
| 18, compiler 0003 (`twice` miscompiled at -O2) | Still exits 1 | None; aegraph still exits 1 | Yes, unchanged on main |
| 21, compiler 0004 (closure crash with `--interface-optimisations`) | Still crashes the bench | aegraph on main runs the bench without crashing, but keeps the skip that causes it, so it may only hide the bug | Wait: re-test once aegraph lands; a smaller reproducer would settle it. Rebased as `main/0004-*` |
| 35, compiler 0007 (`case decide` tests a static `Yes` or `No` at run time) | Main `ef24169a4` (fetched 2026-12-20 14:50) has no such rule; 0007 applies unchanged | None found in the branch list | Yes |
| 25 (a type named `Task` is linear) | Still compares the bare name | None | Yes; no patch yet |
| 13, docs 0001 (`#[diverges]` on a foreign import) | Withdrawn: Stage 3 accepts it, as main's reference 23 now says; only the seed refuses | None | No |
| docs 0002 to 0009 | Apply unchanged; the three examples they add run on main; the `<=` termination rule is unchanged | None (branches touching the same words change only test fixtures or add a warning) | Yes |
| 22, 23, 24 (three diagnostics) | Same messages on main | None | Yes; no patch yet |

## Compiler

| Patch | Item | What it changes | Evidence | Why upstream would want it |
| --- | --- | --- | --- | --- |
| `compiler/0003-*` | 18 | A callee the module does not define is taken as the worst case when inferring a caller's `memory`, `speculatable`, `willreturn` and `nofree` | A 9-line program exits 1 at `--opt-level` 1 to 3 and 0 at 0: `twice.j` is marked `memory(none) speculatable` though it calls `string-concat`, and LLVM merges two calls, freeing one string twice | A wrong answer, then a use-after-free, only in optimised builds. Stands alone on the pinned source |
| `compiler/0004-*` | 21 | Closure-set lowering keeps out every closure created in a body its scan skips, a specialised clone of an imported unfolding among them | With `--interface-optimisations`, the bench's `sum` mode exited 71 ("reference count operation on a freed or corrupt block") and `slots` segfaulted, pinned compiler included; with 0004 every mode agrees with pyarrow and all 91 gold cases pass. The clone `data/list.foldr@OR.sp37.sp128` was traced after each pass: the rewrite turned the `array-sum` closure it passes to itself into the tag `0` | Memory corruption from a documented flag on ordinary higher-order code. Stands alone on the pinned source |
| `compiler/0007-*` | `stage3/0007` | A check failure's `(in file)` suffix carries the span's line and column, `(in file:line:col)`, as Stage 3's 0007 writes it; a span with no position keeps the file alone | Compiles (`cargo check`); the same type mismatch sits at 9:10 on both compilers, and the shared case in `tests/0007` expects `.cinch:9:10)` from each | An exact place in the line an agent or an editor reads, from both compilers alike |


| `compiler/0006-*` | 20, 29 | At `--opt-level 2` and above a native build lowers the standard-library units it reaches with the program instead of linking the prebuilt base artifact, as `CINCH_BASE_ARTIFACT=0` already does; below that the artifact keeps unoptimised builds fast | With 0003, 0004 and 0006: the Arrow bench's `std` sum 0.4 ns a value (pinned 9.6; pyarrow 0.4), `column-sum` 3.2; cinch-flatbuffers' reader bench 0.09 s on `I64` positions and 0.21 s on `Nat` positions (pinned 0.82 and 0.79). The column bench builds in 13.5 s at 291 MB rather than 21.3 s at 385 MB. All 91 gold cases pass at `--opt-level 2`; the flatbuffers suite passes at 0 and 2. Stands alone on the pinned source | The prebuilt object makes every standard-library call opaque at the levels meant for speed: a prim, a wrapper of one prim, an instance method, and a returned `Option` boxed on the heap. One condition in one function removes all of it |
| `compiler/0007-*` | 35 | A new simplifier rule, case-of-if: `let t = if c then K1 else K2 in case t of ...`, with two field-less constructors selecting different binder-free alternatives, becomes `if c then a1 else a2`. Nothing is copied, so it is on by default, unlike case-of-case | cinch-flatbuffers' `Nat` reader with bounds written `case decide`: 0.21 to 0.16 s, equal to the `if` form; Arrow bench unchanged; gold 91/91 and 51/51 at -O0 and -O2 | `decide` is how the reference teaches a bound to be discharged, and without this it costs a quarter of a reader's time against `if`; the rule is 50 lines, needs no flag and makes the two forms cost the same |

`superseded/` keeps 0001 and 0002 (copy the standard library's prims into the executable)
and 0005 (whole-program lowering at `--opt-level 2`): each worked around the prebuilt object
for one kind of call, and 0006 removes the object from optimised builds instead. Not to
offer.

`python3 infra/upstream.py --series` checks that the series compiles a patch at a time and
says which patches stand alone on the pinned source.

Against upstream main, see the table above.

## Documentation and doc comments

Each applies to the pinned checkout. Every example the patches add runs as marked with the
pinned compiler, and the patched chapters' examples otherwise behave as before (three
`#[diverges]` examples that failed now pass).

| Patch | Item | Change |
| --- | --- | --- |
| `superseded/0001-docs-*` | 13 | Withdrawn 2026-12-22. It took `#[diverges]` off reference 15's foreign-import examples because the seed refuses it there, but Stage 3 accepts it and main's reference 23 now admits it on a `foreign` declaration: the documentation is right for the compiler users get, and the seed is the one behind. What could go instead is a seed change admitting it, the other direction |
| `docs/0002-*` | 17 | Reference 15: Rust code links as a shared library; a static one clashes with the runtime's allocator symbols |
| `docs/0003-*` | 13 (Stage 3) | Reference 02 against main `f62aebdfa`: the keyword table as the shared lexer reads it (`try`, `catch` in; `to`, `target` are names), the message a reserved name gives (with `stage3/0004`), and the retired words that cannot start a definition (with `stage3/0006`). Supersedes the seed-era 0003, now in `superseded/` |
| `docs/0004-*` | 14 | Reference 09: the three types `main` accepts, and the spelling with two effects |
| `docs/0005-*` | 11 | Reference 06: a branch fact attaches to a variable, not a projection, with a running example |
| `docs/0006-*` | 5 | Reference 07: without a manifest, the source root is the entry file's directory |
| `docs/0007-*` | 12 | Reference 08: a section on termination of executable recursion, its five rules, two running examples |
| `docs/0008-*` | 15 | `Effect.Process`: `process-args` is a value, bound with `<-`, not called with `()` |
| `docs/0009-*` | 16 | `Data.String`: which argument of `string-substring-index` is the needle |
| `docs/0010-*` | 13 (Stage 3) | Learn 03, where a reader first writes definitions: why keywords are reserved wherever a name stands (no `def`), which ordinary words are among them, a link to the table, the message; learn 00 tells Haskell readers the reserved set is larger. Quotes `stage3/0004`'s message |

## Seed halves (`compiler/`)

A checker change that admits a form our code writes has a seed half here, so the code
compiles on both compilers. `infra/upstream.py --base origin/main` applies it with the
documentation patches and builds `target/seed-up`; `infra/check.py --patched` and
cinch-flatbuffers' `infra/run.py --patched` build with that seed.

| Patch | Pair | What it changes | Evidence | Why upstream would want it |
| --- | --- | --- | --- | --- |
| `compiler/0013-*` | `stage3/0013` | A comparison's operand that is the base `wrapping-add-i64` or `wrapping-sub-i64` by an integer literal reads as the exact sum or difference where `facts_prove` shows the operand keeps it in range (the condition stated on the operand, since the seed's difference reader gives a machine-sorted sum its carrier's range); a comparison against such a difference is stated with the literal added on the other side, the form a precondition states | The same eight cases give the same answers as on Stage 3: the `I64` load guard with or without `4 <= n` and the bounded sum accepted, each refused before; the open sum, the off-by-one, the wrapping subtraction and the missing lower bound refused; a bound held in a `let` refused on both. cinch-flatbuffers 51/51 at -O0 and -O2; every Arrow check step passes, gold 91/91 | As for its pair: the guard a reader of `bytes-load-le32-at`'s signature writes first is refused today |
| `compiler/0004-*` | `stage3/0004` | A keyword token where the parser expects a name, or a keyword followed by `:` as a signature member, is refused at its line and column as a reserved keyword, in the words Stage 3's 0004 uses and with the reference anchor; before, "expected a name, found Own", and for `proof` as a method a complaint about modifiers | Compiles (`cargo check`); the shared cases in `tests/0004` (a function and a signature method named `own`, a method named `proof`, a record field named `own` still accepted) expect one message from both compilers, run by `infra/pr.py check 0004` | Upstream's definition of done counts diagnostics among what both compilers must share; with it, one test covers both |

## The seed proves a false bound (`compiler/0014`)

The seed proves `i + 4 <= 9223372036854775807` for any `I64` `i`, with no fact about `i`;
the bound is false at `i = 2^63 - 1`. Stage 3 refuses it. Found 2026-12-21 on main
`afc1a8f94` and on our pin, building the seed half of 0013. Reproducer:

```
import data/core

g: (i + 4 <= 9223372036854775807) => (i: I64) -> I64
g i = i

h: I64 -> I64
h i = g i
```

`cinch check` accepts it. `i + 1 <= 9223372036854775807` and `i + 4 <= 9223372036854775808`
are accepted too; `i + 4 <= 9223372036854775803` is refused, as it should be. *Cause:*
`Sorts::term` (`seed/src/types.rs`) gives arithmetic with a machine operand that operand's
sort ("machine arithmetic keeps its carrier's sort", `09c43893d`), and `sort_domain` then
states the carrier's range of any term of a bounded sort, so the difference reader holds
`i + 4 <= 2^63 - 1` as a fact. That is right where a `Bin` denotes the wrapped value, as in
the termination reader's `wrapping-sub-i64`; in a precondition the same `Bin` is exact
arithmetic (`has_arith`: "index arithmetic is mathematical"), and the fact is false. The
`Nat` arm beside it already refuses a difference (`!has_sub`).

*Patched as `compiler/0014`, sent 2026-12-22 as iand675/cinch#351.* Two rules, in one commit. A bounded sort's
range is stated only of a term that is not arithmetic, in `sort_domain` and omega's
`sort_domain_rows` alike, which refuses the three false bounds. That alone also refused a
true bound Stage 3 accepts, `i + 4 <= 2^63 - 1` under `if i <= 100`, so the guarded step is
proved from its operand: for a literal step k >= 0 and a bound b in the carrier, refuting
`x + k <= b` adds `x > b - k`, an edge that holds for the exact and the wrapping reading
alike, since the step fits wherever it applies (and symmetrically for `x - k`). It covers
one bounded variable, a literal step and a constant bound. The operand rule is Codex's,
written for this branch after our first version was held; the commits carry both agents'
trailers. Checked through `infra/pr.py check 0014` on `e5cec2255`, 2026-12-22: the bootstrap
check, all ten `machine_arithmetic_range` cases with the same answers on the seed and Stage
3, `machine_arithmetic_range.rs`, and the seed's `termination_regressions`, `linear_facts`,
`range_facts`, `grind_omega`, `tactic_omega` and `machine_clauses`, each giving the same
results as on main. The longer-term fix, separating the two meanings one machine-sorted
`Bin` carries, stays upstream's design (`09c43893d`); the pull request asks about it. Its
description: `compiler/0014-description.md`.

Three of the seed's own test files fail one test each on main `e5cec2255`, with or without
any patch: `range_facts` (`a_cps_call_drops_its_argument_fact`, "clause for poke has too
many patterns"), `grind_omega` (`presburger_exchange_saturates_beyond_four_rounds`,
"expected end of input, found Backslash") and `tactic_omega`
(`omega_gcd_cuts_prove_parity_and_tightened_bounds`, "expected a `Bisim` proof"). Each is a
test source the current parser no longer reads, not a wrong proof. A report, if Pehr
decides to send one.

## The fork's branches and this directory

Each fix exists twice today: as a branch of the fork, `pr/NNNN` (made from the files here by
`infra/pr.py check N`, then `take`), and as the patch files here it was made from,
`stage3/NNNN-*` and `compiler/NNNN-*`. They hold the same change, and the branch is the one
that counts once it exists: it carries the tests, the commit messages and any rebase.

- **The Debian package reads the fork.** `infra/deb.py branch` turns every `pr/NNNN` that is
  not documentation into a quilt patch, and takes a `stage3/` file only for a number with no
  branch yet (0015, until its branch lands). So the package is built from the branches.
- **`infra/stage3.py --patched` and `infra/upstream.py` still read the files here.** Moving
  them to the fork's branches makes the fork the single source of our patches; until then a
  fix changed on its branch is changed here by hand, in the same commit series.

## The review agent's revisions (`codex/NNNN`)

A Codex agent on chatg, running as `ubuntu` with read-write on the fork and nothing else,
reviewed every unposted branch and revised nineteen (its review is
`~/src/cinch-review` there). Its revisions are `codex/NNNN` on the fork, each one commit on
upstream main with its own number:

| Revision | Revises | Revision | Revises |
|---|---|---|---|
| 0017 | 0001 | d0027 | d0002 |
| 0018 | 0003 | d0028 | d0003 |
| 0019 | 0004 | d0029 | d0004 |
| 0020 | 0006 | d0030 | d0005 |
| 0021 | 0007 | d0031 | d0006 |
| 0022 | 0008 | d0032 | d0007 |
| 0023 | 0009 | d0033 | d0008 |
| 0024 | 0011 | d0034 | d0009 |
| 0025 | 0012 | d0035 | d0010 |
| 0026 | 0013 | | |

Each commit's diff is its patch file in the agent's review set (named, with its sha256, in the
commit message); 0020 and 0026 also match its build trees file for file. Its evidence shows
four of the branches revised are wrong: `pr/0012` miscomputes on wasm32 (4105 of 8205
conversions), `pr/0003` accepts preconditions both stock compilers refuse, `pr/0008` cuts
diagnostic prose at "(in ", and `pr/0004` likely breaks a reference doc-test on the seed. None
is posted, and none will be in that form. Our verdict on each revision and our requests to the
agent: `scratch/chatg-agent/2026-12-23-notes.md` (renumbered there as here).

- **`pr/NNNN` stays ours, `codex/NNNN` the agent's.** A revision we accept becomes a `pr/`
  branch under the revision's number; the branch it revises is then retired.
- **The agent cannot reach devops.** It pushes to GitHub only; we fetch its branches into
  `~/src/cinch-fork.git` and push them to devops from there.
- **Nothing reads `codex/` branches.** `infra/deb.py branch` takes `pr/NNNN` only, so the
  package never carries two versions of a fix.

## The Debian package (`pr/0016`, `pehr/patched-deb`)

Cinch has no package of its own; upstream ships a nightly binary and Nix. `pr/0016` adds
`debian/`, shaped so upstream could take it as it is: it builds the bootstrap ladder from
source with no network (stage 0 from the pinned revision's sources, a `pinned-seed` orig
component, its crates from a `vendor` component) with clang 20, the version upstream's CI
uses, and installs Stage 3 with the library object, its IR, the runtime archive and
`packages/stdlib` under `/usr/lib/cinch`, and `/usr/bin/cinch`. `debian/get-orig-source`
makes the three orig tarballs from a git clone; `debian/README.source` says how. It names
none of our patches.

`pehr/patched-deb` is ours: `pr/0016` plus a quilt patch per fix, version
`0.0~gitYYYYMMDD.HASH-1+pehrN`, N the number of patches. That sorts after upstream's `-1` of
the same revision and before its `-2`; at one revision, a build with fewer patches would
sort lower than one with more, so N only grows while the revision stays. One command
rebuilds it after the fork moves: `python3 infra/deb.py all --stack girdwood`. It is pushed
to devops only; `pr/0016` to the fork and devops, as an item waiting on Pehr's decision to
send it.

What it gave, 2026-12-23, `0.0~git20261222.e5cec2255-1+pehr13` on girdwood's VM: a .deb of
29 MB installing 313 MB under `/usr/lib/cinch` (apt adds clang 20 and lld 20 beside it).
The ladder took 7.4 to 12 min with the bootstrap's content-addressed cache warm, Stage 3
alone 2.5 min; the first cold build, stage 0's Rust seed built from the vendored crates
included, about an hour. Lintian, pedantic: no error and no warning; info and pedantic
tags only (patches not forwarded, no watch file, eight prebuilt wasm files in website/,
no bindnow in Stage 3's own link, and 717 long lines in sources). Installed with apt and
tried there: `cinch --version`; `main.cinch` built and run; `stage3.py gold`, `routes`
and `embed --installed` all pass (gold 91 of 91). It was left installed.

Waiting on decisions:

- **Which apt repository hosts it.** Not chosen; nothing is published.
- **The build tools on the VMs.** `conf.APT` lacks the Build-Depends (debhelper, cargo and
  rustc from the archive, clang-20, llvm-20, lld-20, libclang-rt-20-dev) and lintian;
  `infra/deb.py tools` unpacks them into `src/deb-tools` meanwhile, without installing
  anything (its docstring). devscripts and sbuild are not needed.
- **The pinned seed's licence.** The revision the pins name, `00f57ec7a` (2026-12-18),
  predates the LICENSE file (2026-12-21), and its `seed/Cargo.toml` says `UNLICENSED`. The
  package carries that source as the `pinned-seed` component, so publishing the source
  package redistributes it; a question for upstream before anything is published. Every
  vendored crate is under a permissive licence (MIT, Apache-2.0, BSL-1.0, Unicode-3.0,
  Unlicense, Zlib; one offers LGPL-2.1+ as a third choice).

## Not patched

| Item | Why not |
| --- | --- |
| 1, 2 | Build-system choices (committing the generated parser, where the runtime builds) that upstream should weigh; the README gives the alternatives |
| 3, 4, 19 | Diagnostics and CLI output: small, but each is a choice of wording upstream owns |
| 9, 10 | Language-design questions (redefining `Array`, Haskell's `DoAndIfThenElse`) as much as docs |
| 26, 28 (the routes) | A library output and a standard library object without text relocations need changes to the build and to the pinned library-provider seed, upstream's to make; cinch-project does both today without a compiler patch, so no `--route` patch is kept. docs/cross-language.md, "Library mode on Stage 3", has each proposal |

## Reconnaissance, not claims

Running each `cinch:run`, `cinch:check` and `cinch:reject` block of references 02, 06,
08, 09 and 15 alone with the pinned compiler, 24 of 106 behave differently from their
marker (21 after these patches). Some depend on definitions from an earlier block, so a
harness that runs blocks one at a time is not the docs' own; the rest may be real
divergences between the docs and the seed compiler. Worth asking upstream how the examples
are tested before treating any of them as an error.
