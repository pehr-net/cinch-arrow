# Where Cinch is going

What Cinch's repository has done since our pin, and what it means for this repository's
patches and code. Read 2026-12-20 with `python3 infra/upstream.py --watch`, which fetches
every branch into `src/cinch-upstream` on the VM (beside the pinned checkout, which it does
not move) and prints the report this page summarises. Run it again before relying on
anything below: upstream moves by hundreds of commits a day.

## The pace

| | |
| --- | --- |
| Our pin | `19f6497a8`, 2026-12-19 |
| main | `f73e3d019`, 2026-12-20 |
| Commits on main since the pin | 268, in about a day |
| Files changed | 901, +38,743 / -17,856 lines |
| Branches | about 100, named `lane/*`, `claude/*`, `research-*`, `perf/*` |

Landings go through an "integration train" (`train: merge PR #287 (lane/ct009) ...`), and
most branches are AI-agent lanes with handoff notes (`AGENTS.md`, "Handoff notes for the
next agent"). Branches that are hundreds of commits behind main with a few commits ahead
are mostly finished or abandoned lanes, not a roadmap.

## Where the work is

Read from main's commit subjects and the branches active in the last week:

- **Self-hosting.** The largest share of change is the Cinch-written compiler
  (`compiler/cinch/`, Stage 3 and Stage 4) reaching parity with the Rust seed, then speed:
  shared pipelines, a resident daemon, sub-100 ms builds.
- **Closure-set (lambda-set) analysis across module boundaries.** Main's latest commits keep
  imported callback layouts paired, preserve parameter order in exported callback summaries,
  and resolve imported lambda-set summaries on demand. This is the code our patch 0004
  changes; whether main still has the bug is answered below.
- **Termination checking.** Several lanes and main commits ("keep unsigned termination
  bounds symbolic", "exercise the supplied wrapping subtraction on both sides of its
  guard"): the rules in our friction item 12 are moving.
- **Performance of the library.** SIMD byte equality, SIMD UTF-8 validation, a SIMD regex
  prefilter, shortest float printing, a per-architecture CPU feature registry and an
  endianness API in `Data.Machine`, and a lane flowing standard-library primitives through
  type classes (the problem our patch 0002 attacks from the linking side).
- **Surface syntax "Draft 0.3".** Binary and octal literals, heredocs, a `$` operator,
  unparenthesised nested `case`, tuple destructuring in `do` blocks. Our code uses none of
  the new forms; whether old forms are removed is the question to watch.
- **Linear and managed resources** (`lane/linear-managed`, `lane/linear-resources`): the
  area that would let a `Bytes` view foreign memory, gap g1 in
  [stdlib-for-arrow.md](stdlib-for-arrow.md).
- **Packages**: Postgres, Kafka, TLS and HTTP, a web framework.

## Our patches against main

`git apply --check` of each patch on main's tree:

| Patch | On main |
| --- | --- |
| compiler 0001, 0002, 0003 | Apply cleanly |
| compiler 0004 | Context moved (`f.id.0` is now `f.id.symbol()`, `gid.0` is `gid`); rebased as `upstream/main/0004-*` |
| docs 0001 | Reference 23's table changed (`#[diverges]` now reads "Function or `foreign` declaration"); needs a fresh look |
| docs 0002 to 0009 | Apply cleanly |

## Are the bugs still on main?

Main's compiler, built on the VM from `f73e3d019` beside the pinned one (`target/seed-main`),
with our reproducers:

| Reproducer | Main | Main with our patch |
| --- | --- | --- |
| `twice.cinch` (friction item 18) at `--opt-level 2` | exits 1: still miscompiled | exits 0 with 0003 |
| bench `sum` and `slots` with `--interface-optimisations` (item 21) | exit 71 ("reference count operation on a freed or corrupt block") and a segfault: still crashes | all modes exit 0 and agree, with the rebased 0004 |
| bench at `--opt-level 2`, no flag (item 20) | `sum` about 17 ns a value, `std` about 10: standard-library prims still not inlined | not rebuilt with 0001 and 0002, which apply cleanly |
| A type named `Task` (item 25) | `check.rs` still compares the bare name | not patched |

So the three compiler bugs we found are open on main a day later, despite main's own work
in the 0004 area. Main keeps the stored standard library in an instantiation cache
(`cache/cinch-bootstrap/instantiation/<hash>/build/package.cpk`) rather than
`cinch-store/.../interfaces.cpk`; the bench took the largest `package.cpk` there.

Patches meant for upstream are better offered against main than against a pin a day old:
`upstream/main/` holds the ones whose context moved, checked by the builds above.
