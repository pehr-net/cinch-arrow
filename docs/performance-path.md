# Can Cinch be fast at Arrow work?

The question behind this page: is there a path for Cinch to be performant at Arrow work, or
is it a dead end? The answer from what is below: **there is a path, and the language is
not what stands in it.** Cinch source written as tail recursion compiles to the same
vectorised loops arrow-rs gets. What blocked it is how the compiler links the standard
library: built at `--opt-level 2` without the prebuilt standard-library object
(`CINCH_BASE_ARTIFACT=0` today; `upstream/compiler/0006-*` makes that the default there),
a loop written entirely with standard-library operations runs as fast as Arrow C++, and so
does the library's own kernel, `column-sum`, at 0.3 ns a value against pyarrow's 0.4, and
at pyarrow's speed on 8, 16 and 32-bit columns too. The
kernel got there by its shape, not by SIMD primitives: for int64 over a mapping it sums
each validity word's 64 slots as one straight-line block of direct loads, which LLVM
vectorises, and counts words down a `Nat`, so it still terminates by proof. At that speed
the sum reads memory as fast as the machine delivers it, about 22 GB/s, so wider vectors
(`--target-cpu=native`, AVX-512 on the VM) change nothing.

This is reconnaissance in the sense of the maintainers' rule: it generalises from one kernel (an
int64 column sum over a mapped file) on one machine (the VM, 4 cores, x86-64 baseline
target). The decision it informs is whether to keep investing in Cinch for columnar work;
what would validate it further is the same result on a second kernel (a filter or a
dictionary decode) with a patched compiler.

## What arrow-rs does

Read at arrow-rs 60.2.0 (commit 5d46410e4), its newest stable release. arrow-rs has no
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

The kernel is the sum of 4 int64 columns of 7,999,992 rows (8 batches of 999,999, so every
batch ends in a partial validity word), every tenth slot null, from a
248 MiB mapped file; pyarrow (Arrow C++) sums it at 0.5 to 0.6 ns a value, which is
memory bandwidth. Cinch at `--opt-level 2`:

| Cinch loop | ns per value |
| --- | ---: |
| `column-sum`, the library kernel, calling standard-library primitives | 15.3 |
| The same masked sum, every operation a primitive declared in the module (`lab-mask`) | 0.7 |
| The masked sum reading validity a 64-bit word at a time (`lab-word`) | 0.7 |
| The unmasked sum, local primitives (`lab-plain`) | 0.3 |
| `lab-word` written with standard-library operations (`std`), pinned compiler | 12.6 |
| `std`, pinned compiler, `CINCH_BASE_ARTIFACT=0` | 0.5 |
| `std`, with patches 0003, 0004 and 0006 | 0.4 (pyarrow 0.4 in the same run) |
| `column-sum`, loaders passed as closures, with patches 0003, 0004 and 0006 | 3.2 |
| `column-sum`, int64 word kernel (`sum-i64-words`), pinned compiler | 7.9 |
| `column-sum`, int64 word kernel, with patches 0003, 0004, 0006 and 0007 | 0.3 (pyarrow 0.4) |
| The same, built `--target-cpu=native` (AVX-512 host) | 0.3 |
| `column-sum` on int8, uint16, int32, the same loop per width, patched | 0.4, 0.4, 0.5 (pyarrow 0.7, 0.4, 0.4) |
| Slot by slot through `arr-int` (`column-sum-slots`), patched | 134 |
| Slot by slot through `with-int-array`, a proved view, width chosen per array (`column-sum-reader`), patched | 0.7 to 0.9 |
| The same, width chosen per read | 1.2 |

The lab loops are not in the library, whose kernels hold what they showed; their source is
`arrow/buf.cinch` at commit `e54baa8`. They are ordinary Cinch tail recursion. Compiled, `lab-word`'s inner loop
is SSE2 `paddq`, `pand` and `pandn` on two lanes with two accumulators: LLVM vectorised it,
masking included, with no hint. So against the table above:

| arrow-rs needs | Cinch | Evidence |
| --- | --- | --- |
| A non-trapping integer add | Yes: `wrapping-add-i64` is LLVM `add` | `prim/machine.cinch` |
| No per-element bounds check | Yes, by design of the kernel: one range check per buffer, then unchecked `prim` loads | `arrow/buf.cinch` `buf-sum-ints` |
| The step inlined into the loop | Yes, once an optimised build lowers the standard-library units it reaches (0006); linked from the prebuilt object, only primitives the module declares itself inline | the `.ll` beside each build |
| 64-bit word masks, select without a branch | Yes: `bit-and-i64`, shifts, `0 - bit` as a mask | `lab-word` |
| Fixed trip counts, several accumulators | LLVM supplies them from a counted tail loop | `lab-word`'s disassembly |
| Target CPU features | `--target-cpu=native` and `#[multiversion]` exist; at memory bandwidth they buy nothing on this kernel | `--target-cpu=native` timed against the baseline build |
| Mapped memory without a copy | Yes: `Managed Mapping`, views into it | `arrow/mapped.cinch` |
| Monomorphised generic kernels | Yes, by constant arguments: one loop takes the load kind as a value, each width calls it with a constant, and the compiler specialises a copy per width | `sum-words` and its `.sp` copies in the disassembly |

## What blocks it

Three things, each found and patched:

An executable built at `--opt-level 2` links the standard library as a prebuilt base
artifact, an object LLVM cannot see into. Everything the program uses from it is a call: a
`prim` such as `wrapping-add-i64`, a function wrapping one prim such as
`wrapping-u8-to-u16`, an instance method such as `Ord_I64.<=`, and a function that returns a
value, such as `nat/checked-from-i64`'s `Option`, boxes it on the heap. The compiler can
instead lower the standard-library units a program reaches along with it (the closed build
prunes to those), which `CINCH_BASE_ARTIFACT=0` already does; `upstream/compiler/0006-*`
does it by default at `--opt-level 2` and above. That build is also quicker: the column
bench builds in 13.5 s at 291 MB rather than 21.3 s at 385 MB. Two earlier patches copied
the standard library's prims into the program instead, and a third lowered the whole program
so instance methods inline; 0006 does the work of all three, and they are kept in
`upstream/superseded/` as the record.

A second compiler bug matters for performance work, because it appears only when
optimising: a function defined in another module is treated as touching no memory when its
caller's attributes are inferred, so a top-level heap constant is marked `memory(none)` and
LLVM merges two reads of it into one, freeing the value twice. `upstream/compiler/0003-*`
treats an unknown callee as the worst case.

With the first patch, the remaining calls in the loop are instance methods such as
`data/machine.Ord_I64.<` (`(<) x y = lt-i64 x y`), which are functions, not prims. The
compiler already carries such wrappers as *unfoldings* beside a package
(`seed/src/ifaceopt.rs`), and reads them when `--interface-optimisations <package.cpk>`
is given; nothing passes the stored standard library's `interfaces.cpk` by default.
Passed by hand, the loop has no calls left. Upstream's choice whether a base-artifact
build at `--opt-level 2` should read them by default.

`--interface-optimisations` also broke programs that pass a function as a value: the
bench's `sum` and `slots` modes stopped with `cinchruntime: compiler bug: reference count
operation on a freed or corrupt block` (exit 71) or a segfault, with the pinned compiler as
with the patched one. The cause is in closure-set lowering (`seed/src/lambda_set.rs`,
`specialize_webs`). A clone of an imported unfolding, here `data/list.foldr@OR.sp37.sp128`,
keeps its origin's module prefix, so the analyzer counts it as external and the scan that
decides which closures may become plain tags skips its body; the rewrite then visits that
body anyway, and turned the `array-sum` closure it passes to itself into the tag `0` while
its own call `f x` still expected a closure. `upstream/compiler/0004-*` excludes from
lowering every closure such an unscanned body creates; the bench's modes then all run and
agree, and the 91 gold cases pass.

## Not yet known

- Whether a generic kernel over element types can be written once and specialised, as
  arrow-rs's generics are, or needs one copy per width.
- Whether a kernel that is not memory-bound (a filter writing a selection, a dictionary
  decode, a hash) gains from `#[multiversion]` where this sum does not.
