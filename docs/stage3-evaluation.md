# Performance on Stage 3, the self-hosted compiler

Cinch's install gives the Stage 3 compiler: `compiler/`, written in Cinch, built by the
four-stage ladder (the Rust seed builds Stage 1, Stage 1 builds Stage 2, Stage 2 builds
Stage 3, and Stages 2 and 3 must agree byte for byte). Everything measured before this
page used the seed. This page starts over on Stage 3: build it on the VM, time each stage,
run the Arrow gold tests and the FlatBuffers suite with it, then the benches.

The times given for patched Stage 3 are not what Cinch gives today: it does not have those patches
yet. Patch 0011, which makes the largest difference, reaches a program only through our driver,
`cinch-project`, never through `cinch build`.

## Building it

`python3 infra/stage3.py fetch`, then `python3 infra/stage3.py build`: upstream's ladder,
`tooling/bootstrap.sh build --stage N` for N = 0 to 3 in turn, with `CINCH_HEAP_LIMIT=2G`
and `-j 3`, in the build sandbox (no network) on the VM (4 cores, 7.9 GB). Main `d7a1b47e4`,
2026-12-20; the stage-0 seed is upstream's pin `00f57ec7`, built from source.

| Stage | What builds it | Wall | Peak memory |
| --- | --- | --- | --- |
| 0 | cargo, the Rust seed | 945 s | 6.9 GB |
| 1 | the seed, compiling `compiler/` | 659 s | 3.2 GB |
| 2 | Stage 1 | 351 s | 2.0 GB |
| 3 | Stage 2 | 186 s | 1.9 GB |

36 minutes from a cold cache; the Stage 3 binary is 28.6 MB. The peak is the Rust build of
the seed, within 1 GB of the VM's memory; the self-hosted stages stay under 2 GB each. Not
yet run: `bootstrap.sh check`, which also requires Stages 2 and 3 to agree byte for byte.

## First use

- The binary prints nothing and exits 1 for `--help` and with no arguments, as
  `tooling/nightly-release.md` says it does; its forms are in `compiler/README.md`.
- It needs the standard library's compiled interfaces named on every call:
  `--interfaces build/bootstrap/stage3/base.cpk`, and for `build`, `--objects
  base-objects.json`, `--clang` and the runtime archive. With them, a program importing
  `data/core` builds in 1.7 s at 220 MB and runs.
- It compiles one source file. A program's own modules (`arrow/buf` and the rest) are
  not looked for beside it: each needs its interfaces emitted (`--emit-interfaces` or
  `--emit-object`) and listed in a manifest, which is what upstream's `module_build` does
  for the compiler's own modules. We have not yet driven that for our tree.
- `arrow/buf.cinch` alone is refused: every proved view's precondition calls a
  region-polymorphic function, which Stage 3 mis-sorts (README friction item 9, reduced
  to five lines; the seed accepts it).

## What upstream recommends for build, test and prove

Read from upstream's docs at main `d7a1b47e4` (the site is built from them) and from the
live site, 2026-12-20, then checked against what Stage 3's driver
(`compiler/programs/Run.Pipeline.cinch`) parses and does.

**Project layout.** Upstream's own packages (`packages/cli` is the clearest) are a
`package.toml` (schema 2) naming every module and its path, sources under `src/`, and
tests as programs under `tests/`, each exiting with the number of failed checks.
Workspaces list member packages in `packages.toml`. A module's name is its path from the
package root. Reference 01 and learn 08 say imports resolve to files beside the entry,
then `vendor/`, then the standard library.

**Build.** The docs give `cinch check|build|run FILE`. Stage 3 spells them `--check
SOURCE DIAG`, and `--interfaces PKG --objects CFG build|run --clang CLANG RUNTIME PREFIX
SOURCE`, as `compiler/README.md` and `tooling/nightly-release.md` say.

**Test and benchmark.** Stage 3 has both runners, which no page on the site shows:

- `cinch test`: `#[test]` functions returning `Bool`, `Result` or `Check`
  (`effect/test`), with `#[test(should_fail)]`, `#[ignore("why")]` and `#[test_only]`
  helpers. It runs them as isolated processes in parallel, with filters, retries, leak
  checks (`--leak-check`), JUnit and JSON reports, and CI sharding (`--partition`).
- `cinch bench`: `#[bench(group, tag, throughput_elements)]` functions over
  `effect/benchmark`'s `Bencher`, Criterion-style: warm-up, samples, bootstrap
  confidence intervals, saved baselines (`--save-baseline`, `--baseline`) and
  `--fail-on-regression` (exit 3). This replaces our hand-timed `bench.cinch`.
- `cinch mutate [--verify | --tests]`: mutation testing against proofs or tests.

**Prove.** Proofs are checked by `check` and by every build. `cinch proof-state FILE
[--line N] [--json]` shows the goals and hypotheses at each proof site. `by todo
"reason"` defers a proof with a warning and is recorded in the build manifest; `--deny-todo`
or the stricter `--jpl` profile refuses it. `axiom` is recorded in the trust manifest. All
of these are in Stage 3's driver.

**The gap: Stage 3 cannot build a program of several modules.** It resolves an import only
from the one `--interfaces` package it is given. It does not look beside the entry, and
reads `package.toml` only for compile-time rules (`pipeline/cli.cinch`). `--emit-interfaces`
writes a module's own package (2.7 KB for a one-function module), but that package does
not carry the standard library, so the next module cannot be checked against both. Upstream
joins packages in its Rust bootstrap tool, for the compiler's own modules only
(`module-build`). `cinch pkg`, which would vendor and compile a package, is seed-only
(reference 16). So the layout the docs recommend can be built today only by the seed.
README friction item 10.

## What this means for our layout and harness

- Layout: adopt upstream's: `package.toml` at each repository's root naming the modules,
  library modules under `src/`, test programs under `tests/`. Our modules keep their
  names (`arrow/buf`), so imports do not change.
- Tests: `#[test]` functions for unit checks, run by `cinch test`; the gold and
  integration programs stay as `tests/` programs, as upstream's packages do.
- Benchmarks: `#[bench]` under `cinch bench`, with a saved baseline, so a compiler change
  that slows a kernel fails rather than being noticed.
- Proofs: `--deny-todo` in every check, so a deferred proof cannot ship.
- Until Stage 3 can join packages, the seed is the only compiler that can build these
  repositories whole. The options are to join them ourselves (a package-merge step, which
  is the work upstream's Rust tool does for the compiler) or to flatten each program into
  one file for Stage 3. That choice is open.

## Which compiler upstream prefers

Checked 2026-12-20 after a fetch: main is still `d7a1b47e4`, and the two branches named for
Stage 3 (`lane/stage3-parity-close`, `perf/share-fast-stage3`) are already merged.

- No page tells a user to prefer the seed. `AGENTS.md` (upstream's working rules) makes
  Stage 3 the target: a feature is "not done" until the self-hosted compiler has full
  parity with the seed, passes the fixed point, and its tests pass on Stage 3 as well as
  the seed. install.sh gives Stage 3.
- The user-facing docs still describe the seed. The README offers the seed build "for a
  quick compiler build ... useful when working on `seed/` or running examples"; tutorial
  01 and reference 01 use the seed's command line; reference 16 says the seed hosts
  workflows the self-hosted driver does not expose yet (`pkg`, `doc`, `repl`, `watch`).
- Upstream's own tests run multi-module programs on Stage 3 through Rust: the
  `cinch-bootstrap` crate's `module_build` drives Stage 3 one module at a time, and
  `pack_interfaces` joins a module's interfaces with the standard library's
  (`seed/tests/common/source_frontend.rs`, `external_frontend/modules.rs`; a comment there
  says the normal driver "accepts only base interfaces"). That orchestration is a library
  and a test harness, not a command: `cinch-bootstrap`'s commands build and check the
  ladder only.

So the direction is Stage 3, and its compiler is complete enough to be the target; what is
missing is the project driver around it, which upstream has written in Rust for its own
tests but not shipped. The seed is the only shipped tool that builds a project of several
modules today.

## Building our programs on Stage 3: `cinch-project`

`project/` is a small Rust driver on upstream's `cinch-bootstrap` crate (pure std, built
offline on the VM from the Stage 3 tree): it finds the entry's modules under the
repository, adds any standard-library module Stage 3's base package lacks from the tree's
`packages/stdlib` (the base package holds 146 of the library's 536 modules, those the
compiler itself imports), and calls `module_build::run_pass`, which has Stage 3 compile one
module at a time and links them. `python3 infra/stage3.py program ENTRY [--link ARG]...
[--run]` ships the tree, builds the driver and builds ENTRY; `--link` hands a library a
foreign import needs to the link, as the seed's `--native-object` does.

- A two-module program, and one whose module calls into `data/float` (not in the base
  package), build and run: about 2 s each.
- Arrow builds and passes on patched Stage 3 (`upstream/stage3/0001` to `0013`, main
  `afc1a8f94`): `main.cinch` exits 0 (the round trip), and the integration driver, built
  with `--link` to the codecs' shared library, passes the gold files, 91 of 91, as on the
  seed. Unpatched Stage 3 still stops at `arrow/buf` (friction 9, the region gaps).
  Getting there took four changes to our code, each to the form upstream's own code uses
  (README friction 15 to 18): proved reads stay in the module that proves them, with
  checked readers exported instead; a conversion moves out of a `let`-bound lambda; the
  codecs' foreign import declares `[IO]`; two comparisons passed as values are wrapped.
- Speed, the bench of README "Speed", 2026-12-21. Built module by module, Stage 3 left
  every call into the library object out of line: the proved column sum ran at 9.3 ns a
  slot. With patch 0011 (the library's scalars imported into each module) and ThinLTO
  across the program's modules (friction 22, `cinch-project`'s default at `--opt 2`), the
  sum runs at 0.4 ns a slot, as pyarrow's does, the view kernel at 0.9 and the narrow
  widths at 0.3. The paths that allocate per read stay slow (`slots` 185 ns, `values`
  57 to 65): about half their instructions free short-lived objects through the
  runtime's out-of-line release. cinch-flatbuffers' reader bench, against the Rust
  `flatbuffers` crate's 0.03 s: 0.17 s module by module, 0.06 s with ThinLTO at raised
  limits (the seed's patched build: 0.07). Every sum agrees. Reconnaissance: one machine;
  nothing is chosen on it yet.
- FlatBuffers stopped at `flatbuffers/read` with "bootstrap.object: source and provider
  symbols collide", naming nothing. Patch `upstream/stage3/0001` makes that refusal name
  the unit; it named `flatbuffers/build.abs-of`, which reduced to a library module whose
  proof mentions an imported function (README friction 12). Patch 0002 fixes the roots
  that caused it. With both, on Stage 3: FlatBuffers' suite passes, 51 of 51, built in
  16 s (11 modules); Stages 2 and 3 still build identically (13 minutes from the cache).

