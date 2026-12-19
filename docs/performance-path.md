# Can Cinch be fast at Arrow work?

The question behind this page: is there a path for Cinch to be performant at Arrow work, or
is it a dead end? The answer from what is below: **there is a path, and the language is
not what stands in it.** Cinch source written as tail recursion compiles to the same
vectorised loops arrow-rs gets. What blocks it is how the compiler links the standard
library: with our first compiler patch (`upstream/compiler/0001-*`) and the compiler's
existing `--interface-optimisations` naming the stored standard library, a loop written
entirely with standard-library operations runs as fast as Arrow C++. One more compiler bug,
in that unfolding path, stands between this and our library kernel.

This is reconnaissance in the sense of the maintainers' rule: it generalises from one kernel (an
int64 column sum over a mapped file) on one machine (the VM, 4 cores, x86-64 baseline
target). The decision it informs is whether to keep investing in Cinch for columnar work;
what would validate it further is the same result on a second kernel (a filter or a
dictionary decode) with a patched compiler.

## What arrow-rs does

Read at arrow-rs 60.2.0 (commit 5d46410e), its newest stable release. arrow-rs has no
hand-written SIMD: no `simd` feature, no `std::simd`, no intrinsics in `sum`. Its README
says it "relies heavily on LLVM auto-vectorisation". Every technique is code shaped so
that LLVM's loop vectoriser can do the work:

| Technique | Where (arrow-rs 60.2.0) | What it needs from the language |
| --- | --- | --- |
| Integer sum with a wrapping add, so the reduction can be reordered | `arrow-arith/src/aggregate.rs` 49-51 | A non-trapping integer add |
| Null-free fast path, a plain fold over a slice | `aggregate.rs` 208-217, chosen from the cached null count at 300-350 | A loop with no per-element bounds check; the step inlined |
| Nullable path: 64 values per validity word, a select rather than a branch | `aggregate.rs` 196-206, 239-282 | 64-bit shifts and masks; a select LLVM lowers to a blend; fixed trip counts |
| Lane count fixed at compile time from target features | `aggregate.rs` 286-320 | Monomorphisation; compile-time target features |
| Validity read 64 bits at a time from any bit offset | `arrow-buffer/src/util/bit_chunk_iterator.rs` 424-467 | Unaligned 64-bit loads; inlined iterators |
| A typed slice over a buffer costs nothing; alignment checked once | `arrow-buffer/src/buffer/scalar.rs` 147-190 | Checking an invariant once and trusting it after |
| Mapped memory wrapped without a copy; misaligned buffers copied only when found | `arrow-buffer/src/alloc/mod.rs` 22-30; `arrow-ipc/src/reader.rs` 54, 509; `arrow-data/src/data.rs` 958-971 | An owner-tied pointer and length view |
| `target-cpu=native` recommended | `arrow/README.md` 135-166 | Passing CPU features to LLVM |

## What Cinch has, measured

The kernel is the sum of 4 int64 columns of 8,000,000 rows, every tenth slot null, from a
248 MiB mapped file; pyarrow (Arrow C++) sums it at 0.5 to 0.6 ns a value, which is
memory bandwidth. Cinch at `--opt-level 2`:

| Cinch loop | ns per value |
| --- | ---: |
| `column-sum`, the library kernel, calling standard-library primitives | 15.3 |
| The same masked sum, every operation a primitive declared in the module (`lab-mask`) | 0.7 |
| The masked sum reading validity a 64-bit word at a time (`lab-word`) | 0.7 |
| The unmasked sum, local primitives (`lab-plain`) | 0.3 |
| `lab-word` written with standard-library operations (`std`), pinned compiler | 12.6 |
| `std`, with patches 0001 and 0002 | 3.0 |
| `std`, with the patches and `--interface-optimisations` | under 1 (30 ms for 32M values, process start included; `lab-word` the same) |
| `column-sum`, with the patches | 5.7 |
| `column-sum`, with the patches and `--interface-optimisations` | crashes (below) |

The three lab loops are ordinary Cinch tail recursion. Compiled, `lab-word`'s inner loop
is SSE2 `paddq`, `pand` and `pandn` on two lanes with two accumulators: LLVM vectorised it,
masking included, with no hint. So against the table above:

| arrow-rs needs | Cinch | Evidence |
| --- | --- | --- |
| A non-trapping integer add | Yes: `wrapping-add-i64` is LLVM `add` | `prim/machine.cinch` |
| No per-element bounds check | Yes, by design of the kernel: one range check per buffer, then unchecked `prim` loads | `arrow/buf.cinch` `buf-sum-ints` |
| The step inlined into the loop | **Only for primitives the module declares itself**; standard-library primitives arrive as `declare` | the `.ll` beside each build |
| 64-bit word masks, select without a branch | Yes: `bit-and-i64`, shifts, `0 - bit` as a mask | `lab-word` |
| Fixed trip counts, several accumulators | LLVM supplies them from a counted tail loop | `lab-word`'s disassembly |
| Target CPU features | Not tried here: the build used the x86-64 baseline (SSE2) | |
| Mapped memory without a copy | Yes: `Managed Mapping`, views into it | `arrow/mapped.cinch` |
| Monomorphised generic kernels | Not tried: our kernel takes the width as a value and picks a loader once | |

## What blocks it

Three things, each found and two patched:

An executable built at `--opt-level 2` links the standard library as a prebuilt base
artifact. A standard-library `prim` (`wrapping-add-i64`, `Ord_I64.<=`) reaches the program as
a `declare`, its body compiled elsewhere, so LLVM cannot inline it and every arithmetic step
in a loop is a call. The compiler already copies such bodies into an **object** build
(`linkonce_odr`); an executable against a base artifact does not take that branch.
`upstream/compiler/0001-*` makes it do so.

A second compiler bug matters for performance work, because it appears only when
optimising: a function defined in another module is treated as touching no memory when its
caller's attributes are inferred, so a top-level heap constant is marked `memory(none)` and
LLVM merges two reads of it into one, freeing the value twice. `upstream/compiler/0002-*`
treats an unknown callee as the worst case.

With the first patch, the remaining calls in the loop are instance methods such as
`data/machine.Ord_I64.<` (`(<) x y = lt-i64 x y`), which are functions, not prims. The
compiler already carries such wrappers as *unfoldings* beside a package
(`seed/src/ifaceopt.rs`), and reads them when `--interface-optimisations <package.cpk>`
is given; nothing passes the stored standard library's `interfaces.cpk` by default.
Passed by hand, the loop has no calls left. Upstream's choice whether a base-artifact
build at `--opt-level 2` should read them by default.

But `--interface-optimisations` breaks programs that pass a function as a value: the
bench's `sum` and `slots` modes, which call `sum-columns column-sum ...`, stop with
`cinchruntime: compiler bug: reference count operation on a freed or corrupt block`
(exit 71) or a segfault, with the pinned compiler as with the patched one; the other
modes run and agree. Not reduced to a small reproducer yet; reproduce with
`cinch build bench.cinch --opt-level 2 --interface-optimisations <store>/interfaces.cpk`
then `bench sum bench.arrow`.

## Not yet known

- Whether the closure-taking kernel (`buf-sum-ints`, loaders passed as functions) also
  vectorises once the unfolding bug is fixed; meanwhile a kernel in the `std` form, one
  per width with no closures, would get the speed with patches 0001 and 0002 alone plus
  the flag.
- Whether a generic kernel over element types can be written once and specialised, as
  arrow-rs's generics are, or needs one copy per width.
- What `-march` support Cinch's driver has; the lab ran at the baseline target.
