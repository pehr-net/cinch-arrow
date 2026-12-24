# Does Cinch's standard library have enough for Arrow?

The question: arrow-rs leans on Rust's standard library and a dozen crates for everything
around its kernels. Does Cinch's standard library have each of those facilities, so that a
Cinch Arrow could grow to arrow-rs's breadth, and what would it need added?
[performance-path.md](performance-path.md) answers the speed question; this page answers
the breadth question beside it.

Sources, read 2026-12-19. Standard-library names are written as at the pin `078988572`, after
upstream's qualified library names (`bytes/load-le32-at`, once `bytes-load-le32-at`); the
`stdlib/...:LINE` references are to the library as read then, at `e5cec2255`:

- arrow-rs 60.2.0 (commit 5d46410e4) at `~/src/github.com/arrow-rs`: arrow-buffer,
  arrow-data, arrow-array, arrow-ipc, arrow-arith, arrow-select, arrow-cast, arrow-string,
  arrow-ord. Parquet, flight, pyarrow and object_store are out of scope.
- Cinch at commit `19f6497a8f86`, the commit this repository pins, on the VM. Paths below
  starting `stdlib/` are under `/var/lib/cinch-arrow/src/cinch/packages/stdlib/`; `reference/`
  and `seed/` are under `/var/lib/cinch-arrow/src/cinch/`. Read as text, nothing run. The
  VM's checkout is shallow, so when a module arrived is not known.

This is reconnaissance over source text. "Has" means the function exists with the shape
Arrow needs; nothing here was compiled or timed. The decision it informs is what to add to
Cinch, or to this repository, before widening cinch-arrow past IPC into compute kernels.

## arrow-rs's third-party crates

| Crate | Used by | What for |
| --- | --- | --- |
| `half` | buffer, data, array, cast | `f16`, the Float16 type |
| `num-bigint`, `num-traits`, `num-integer`, `num-complex` | buffer, data, array, arith, cast | `i256`'s slow paths, generic numeric traits, floor division |
| `chrono`, `chrono-tz` (optional) | array, arith, cast | Dates, times, timestamps, fixed offsets and IANA zones |
| `hashbrown`, `ahash` | array, select | Dictionary builders and dictionary merging |
| `flatbuffers` | ipc | IPC metadata: reading with a verifier, building |
| `lz4_flex`, `zstd` (optional) | ipc | Compressed IPC bodies |
| `lexical-core`, `atoi`, `ryu` | cast | Number formatting and parsing |
| `base64` | cast | Binary to and from base64 text |
| `regex`, `regex-syntax`, `memchr` | string | `LIKE`, `regexp_*`, substring search |
| `bytes` | buffer | Zero-copy buffers from `bytes::Bytes` |

## Facility areas

Verdicts: **Has**, **Partial**, **Missing**, or **Prim**: achievable in user code through a
`prim` with an LLVM body, as `arrow/buf.cinch` already does for its loads.

| Area | arrow-rs | Cinch standard library | Verdict |
| --- | --- | --- | --- |
| Aligned allocation | 64-byte `ALIGNMENT` (`arrow-buffer/src/alloc/alignment.rs:16`), `Layout::from_size_align` (`buffer/mutable.rs:151`) | `Bytes` payloads are 8-byte aligned (`reference/31-memory-layout.md:445`). `alloc-raw` takes an alignment but returns an address, not `Bytes` (`stdlib/effect/allocator.cinch:118`); `bump-arena-alloc` likewise (`stdlib/engine/mem/arena.cinch:131`) | Partial |
| Foreign and mapped memory as a buffer | `Buffer::from_custom_allocation` (`buffer/immutable.rs:157`), `Allocation` (`alloc/mod.rs:18`) | `linux/mmap` (`stdlib/prim/sys/io/linux.cinch:1106`), `managed/new`, `with-managed` (`stdlib/foreign/managed.cinch:31,43`), `raw-load-*` under `[MVar]` (`stdlib/prim/atomic.cinch:30-34`). No function makes a `Bytes` over memory Cinch did not allocate | Partial |
| Typed slices over bytes, unchecked access | `ScalarBuffer<T>` (`buffer/scalar.rs:147-190`), `align_to::<u64>` (`buffer/boolean.rs:235`), `get_unchecked` (`arrow-array/src/array/primitive_array.rs:777`) | Refinement-checked loads `bytes/load-le32-at`, `-le64-at`, `-u128-at` (`stdlib/data/bytes.cinch:55-66`), lowered as compiler-known ops (`seed/src/core.rs:2568`). No typed view (an `I64` slice over `Bytes`); `Array a` is an opaque runtime container built from lists (`stdlib/data/array/packed.cinch`) | Partial |
| Bit manipulation | `count_ones` (`util/bit_mask.rs:92`), `trailing_zeros` (`util/bit_iterator.rs:211`), `pext` with a portable fallback (`util/bit_util.rs:54`) | `count-ones-*`, `leading-zeros-*`, `trailing-zeros-*`, `rotate-*`, `reverse-bits-*`, `swap-bytes-*` for every width (`stdlib/prim/machine.cinch:320-1614`); `BitSet` with `bitset-count`, `bitset-next-set` (`stdlib/data/mutable/bit-set.cinch`). No `pext`/`pdep`; the `Bmi2` target signature exists (`stdlib/prim/wide.cinch`) | Has; `pext` Prim |
| Bit-chunk iteration | `BitChunks`, `UnalignedBitChunk` (`util/bit_chunk_iterator.rs:20,247`): 64 validity bits at any bit offset | Nothing over a buffer at a bit offset; the shifts and loads to write it are all present | Achievable in user code |
| Unaligned and endian loads | `read_unaligned` (`util/bit_mask.rs:80`), `from_le_bytes` (`arrow-ipc/src/reader.rs:1045`), `i256::from_be_bytes` (`bigint/mod.rs:225`) | Unaligned little-endian 32, 64 and 128-bit loads and stores (`stdlib/data/bytes.cinch:55-66`, `stdlib/data/bytes/word.cinch`), `swap-bytes-u16/u32/u64`, `target-big-endian` (`stdlib/prim/machine.cinch:46`). No 16-bit load or store | Has; 16-bit Partial |
| Integer families to 128 bits | `i8` to `i128`, `u8` to `u64` | All machine widths (`reference/05-numbers-and-primitives.md`); `I128`, `U128` with checked, wrapping and saturating families (`stdlib/data/wide.cinch:1-60`) | Has |
| `i256` (Decimal256) | `arrow-buffer/src/bigint/mod.rs:49`, falling back to `num_bigint::BigInt` for division (`mod.rs:7`) | No 256-bit type; grep finds none. Carry arithmetic on `U128` exists (`stdlib/data/word.cinch:107-143`), and `Int` converts to and from `I128` (`seed/src/core.rs`, `intFromI128`) | Missing; achievable in user code |
| `f16` (Float16) | `half::f16` (`arrow-array/src/arithmetic.rs:7`, `arrow-ord/src/comparison.rs:114`) | No `F16` type (`reference/05`, table of builtin types). This repository converts in user code (`arrow/array.cinch:356`, `half-to-f64`) | Missing; Prim on `U16` (LLVM `half`) |
| Checked, wrapping, saturating arithmetic | `add_checked`, `add_wrapping` (`arrow-array/src/arithmetic.rs:47-50`), `mul_checked` (`arrow-arith/src/numeric.rs:445`) | `wrapping-*`, `saturating-*`, `ov-*` per width (`stdlib/prim/machine.cinch:195-1655`), checked forms in `stdlib/data/machine.cinch`, the `I128` families in `stdlib/data/wide.cinch` | Has |
| Fast division by a runtime divisor | `DivisorU32` (`arrow-buffer/src/divisor.rs`): high multiply and shifts | `mul-wide-u64`, `mul-wide-u32` (`stdlib/data/word.cinch:128-134`) | Has |
| Float ordering and NaN | `total_cmp` (`arrow-array/src/arithmetic.rs:447`), sorting by totalOrder (`arrow-ord/src/sort.rs:262`) | `total-order-f32`, `total-order-f64`, `is-na-nf64`, `minimum-f64`, `f64-bits` (`reference/05`, Floating-point numbers; `stdlib/data/machine.cinch:545-756`). Floats have no `Ord` instance by design, so kernels take a comparator | Has |
| Hashing and hash maps | `hashbrown::HashTable<usize>` probed with a caller's hash and equality (`arrow-array/src/builder/generic_bytes_dictionary_builder.rs:12,29`), `ahash::RandomState` (`arrow-select/src/dictionary.rs:11,104`) | SwissTable `HashTable` keyed through the `Hash` and `Eq` classes (`stdlib/data/mutable/hash-table.cinch:384,467`), `IndexMap` (`stdlib/data/mutable/index-map.cinch`), seeded `maphash-bytes` (`stdlib/data/map-hash.cinch:386`), `xxh3-u64` (`stdlib/text/xx-hash.cinch:850`), MurmurHash3. Every hash takes a whole `Bytes`; `Hash` yields a `Nat` (`stdlib/data/hash.cinch`) | Partial |
| Sorting | `sort_unstable_by` (`arrow-ord/src/sort.rs:99`), `partial_sort` through `select_nth_unstable_by` (`sort.rs:1136-1141`), `lexsort_to_indices` (`sort.rs:962`), `partition` (`arrow-ord/src/partition.rs:113`) | Introsort `vec/sort-by` on a `Vec`, unstable (`stdlib/data/mutable/vec.cinch:420-431`); stable merge `sort` on `List` (`stdlib/data/list.cinch:556`); `radix-sort-u32` (`stdlib/data/array/compute.cinch:370`); `search/binary-search` (`stdlib/data/array/search.cinch`). No select-nth or partial sort, no stable sort on a mutable sequence | Partial |
| UTF-8 validation | `validate_utf8` over the offsets' range (`arrow-data/src/data.rs:1634`, `:306`), `char_indices` (`arrow-string/src/substring.rs:223`) | `utf8/valid: Bytes -> Bool`, `utf8/first-invalid` (`stdlib/data/bytes/utf8.cinch:361,382`), `utf8/count-between` over a range (`:453`), `utf8/decode-at`. Validation takes a whole `Bytes`; whether `utf8/count-between` rejects invalid input is unconfirmed | Partial |
| Substring and byte search | `memchr::memmem::find` (`arrow-string/src/like.rs:532`, `binary_like.rs:163`) | `bytes/find-byte-from` (16 bytes at a time), `bytes/find-substring-from` (`stdlib/data/bytes.cinch:401,468`); `view/byte-index`, prefix, suffix and compare over a `view/View` range (`stdlib/data/bytes/view.cinch:832,849`) | Has, over `Bytes` |
| Regular expressions and case | `RegexBuilder`, case-insensitive matching for `ILIKE`, Unicode classes (`arrow-string/src/predicate.rs:10,281`) | Pike VM over the RE2 subset, `parse-regex: String -> ...` (`stdlib/text/regex.cinch:948`), refusing inline flags, `\p{...}` and multiline mode (header, lines 1-87). Case mapping and folding: `kernel/to-lower`, `kernel/simple-fold` (`stdlib/data/unicode.cinch:18-20`) | Partial |
| Number formatting and parsing | `lexical_core::write` (`arrow-cast/src/display.rs:689`), `ryu` (`:705`), `atoi` (`arrow-cast/src/parse.rs:513`) | `parse-int`, `parse-float64` from a `String` (`stdlib/text/strconv.cinch:489,2143`); `append-int`, `append-float64` into `Bytes` (`:584,1130`); shortest output through `dragonbox-f64` (`:916`); `f64-from-decimal: Bytes -> F64` (`stdlib/data/machine.cinch`). Parsing needs a `String`, so each value is copied out first | Has; slices Partial |
| Decimal text | Decimal128/256 to and from text (`arrow-cast/src/cast/decimal.rs`) | `BigDecimal` with rounding modes, `from-string`, `to-string` (`stdlib/data/big-decimal.cinch:80-84`) | Has (slow path) |
| Dates, times, zones | `chrono` (`arrow-array/src/temporal_conversions.rs:10`), fixed offsets (`arrow-array/src/timezone.rs:12-32`), named zones in strings (`arrow-cast/src/parse.rs:174`), month arithmetic (`arrow-array/src/types.rs:406`) | Jiff-style library: `to-epoch-days`, `add-months-constrain` (`stdlib/data/time/date.cinch:108-110`), `I128` nanosecond `Timestamp` (`stdlib/data/time/timestamp.cinch`), `zone/fixed`, `zone/offset-at` (`stdlib/data/time/zone.cinch`), `tzdb-lookup` as an effect (`stdlib/effect/time/zone.cinch:65`), RFC 3339 and `strptime` (`stdlib/text/time/iso.cinch`, `strtime.cinch`). A `Date` spans years -9999 to 9999 | Has |
| Compression codecs | `lz4_flex` frame and `zstd` (`arrow-ipc/src/compression.rs:27-58`) | Pure Cinch LZ4 frame and block, `lz4/frame-decompress` (`stdlib/text/lz4.cinch:862`); RFC 8878 Zstandard, `zstd/decompress`, `zstd/compress` (`stdlib/text/zstd.cinch:1539,2636`); tests `seed/tests/lib_zstd.rs`, `lib_snappy_lz4.rs`; also Snappy, DEFLATE, gzip, zlib, bzip2. Neither has a page in the generated `library/` docs | Has; unconfirmed on Arrow's gold files |
| FlatBuffers | `flatbuffers` 25.2.10, reading with `VerifierOptions` (`arrow-ipc/src/reader.rs:19`), building (`arrow-ipc/src/convert.rs:10`) | None in the standard library. The cinch-flatbuffers package, a port of the Rust runtime with its verifier, which this repository depends on (`arrow/metadata.cinch`) | Has, as a package |
| Base64 | `arrow-cast/src/base64.rs:12` | `stdlib/text/base64.cinch` | Has |
| Growable buffers | `MutableBuffer`, `BufferBuilder` (`buffer/mutable.rs`) | `stdlib/data/bytes-builder.cinch`, `stdlib/data/bytes/build.cinch`, `MutBytes` (`stdlib/data/mutable/bytes.cinch`), `Vec` | Has |
| Shared ownership, threads, atomics | `Arc<Bytes>` (`buffer/immutable.rs:72`), `Send + Sync` bounds (`arrow-buffer/src/native.rs:41`), `MemoryPool` (`arrow-buffer/src/pool.rs:24`) | Reference counting throughout; `Managed` with `Share` (`stdlib/foreign/managed.cinch`); `par-map-scope`, `par-for-each` (`stdlib/effect/concurrent.cinch:20`); atomics (`stdlib/effect/concurrent/atomic.cinch`, `stdlib/prim/atomic.cinch`); usage counters `alloc-used-bytes`, `with-budget-allocator` (`stdlib/effect/allocator.cinch`) | Has; pool accounting Partial |
| SIMD-friendly iteration | `chunks_exact` (`buffer/boolean.rs:378,624`), `zip` in `arity::binary` (`arrow-arith/src/arity.rs:91-117`), `cfg(target_feature)` (`util/bit_util.rs:54`, `divisor.rs:13`) | No iterators: counted tail recursion vectorises once prims inline ([performance-path.md](performance-path.md)). Explicit 128-bit lanes (`simd-u8x16-*` to `simd-u64x2-*`, `stdlib/prim/wide.cinch`); typed kernels over `Array` (`compute/reduce-i64`, `compute/filter-i32`, `compute/gather-i32`, `stdlib/data/array/compute.cinch:24-44`), not over `Bytes`. No documented `-march` or target-cpu flag in `reference/01` | Partial |
| Generic kernels over native types | `ArrowNativeType`, `ArrowPrimitiveType` monomorphised (`arrow-buffer/src/native.rs:41`) | Type classes exist; whether class-generic code is specialised per type is unconfirmed | Unconfirmed |
| C Data Interface | `FFI_ArrowArray` with a C `release` callback (`arrow-data/src/ffi.rs:46`) | `#[repr(C)]` aggregates, `foreign export ccall` (`reference/15-ffi-layout-and-attributes.md:169-215`). Calling a function pointer received from C is not documented | Partial; a Prim call through a pointer, unconfirmed |

## What one gap does to the rest

Most rows above are fine on their own. One fact cuts across them: **every byte facility in
the standard library takes a `Bytes`, and a `Bytes` cannot wrap memory Cinch did not
allocate.** A zero-copy read keeps its arrays in mapped memory (`arrow/mapped.cinch`), so on
those arrays none of UTF-8 validation, substring search, hashing, number parsing, regular
expressions or decompression applies without first copying the value out. arrow-rs has no
such split: its `Buffer` over a mapping is the same `&[u8]` every crate takes. The same holds
at a smaller scale inside `Bytes`: most functions take the whole buffer, where Arrow wants a
value's range between two offsets.

## Gaps, ranked by how much Arrow work each blocks

g1. **Byte functions over borrowed memory and ranges.** Blocks string kernels (`LIKE`,
    `contains`, `starts_with`, `length`), Utf8 validation on read, dictionary building,
    casts from strings and hashing, on any mapped or sliced array. Smallest addition: a
    borrowed, read-only byte view the standard library accepts wherever it takes `Bytes`
    to read, constructible from a `Bytes` range or from a `Managed` mapping. `view/View`
    (`stdlib/data/bytes/view.cinch`) is the start of it: let it carry a foreign base, and add
    `-view` forms of `utf8/valid`, `maphash-bytes`, `xxh3-u64`, `parse-int`,
    `parse-float64` and `zstd/decompress`. Until then, cinch-arrow keeps its own `Buf` and
    copies each value it hands to the library.

g2. **A hash table probed by caller-supplied hash and equality.** Blocks dictionary
    encoding, `distinct`, hash joins and group-by, all of which key on a position in a
    values buffer rather than on a value. Smallest addition: in
    `stdlib/data/mutable/hash-table.cinch`, `hash-table-find-by: HashTable r k v -> U64 ->
    (k -> Bool) -> Option v` and `hash-table-insert-hashed`, the shape of hashbrown's
    `HashTable::find` and `insert_unique`. The SwissTable underneath already stores tags of
    a 64-bit digest.

g3. **FlatBuffers.** Met by a package rather than the standard library: cinch-flatbuffers,
    a port of the Rust runtime (builder, reader and verifier over a schema given as data),
    which this repository declares under `[[dependencies]]` and reads and writes Arrow's
    metadata through. Flight and any other FlatBuffers format can take it the same way.
    Vectors of unions, nested flatbuffers and fixed-size arrays are not yet verified;
    Arrow's schema uses none of them.

g4. **Typed views and bit-chunk iteration over buffers.** Every compute kernel (arithmetic,
    comparison, filter, take, aggregates, null-count) wants "the `I32`s at this offset" and
    "the validity bits from bit offset k, 64 at a time". Smallest addition: `bytes-load-le16`
    and its store and `-at` forms in `stdlib/data/bytes.cinch` (the only width missing), then
    a bit-chunk walker in this repository's `arrow/buf.cinch`. A library version can wait
    until a second user appears.

g5. **Sorting beyond introsort.** Blocks `sort_to_indices` with a limit (top-k),
    `lexsort` stability guarantees, `rank` and `partition`. Smallest addition: `vec-select-nth-by`
    (introselect, beside the existing introsort) and a stable `vec-sort-stable-by` (a merge
    sort on the slot array) in `stdlib/data/mutable/vec.cinch`.

g6. **`i256` arithmetic.** Blocks Decimal256 arithmetic and casts; reading and writing
    already work as bytes. Smallest addition: an `I256` record of two `U128` halves in this
    repository, with add, subtract and compare by carry, multiply by four 128-bit products,
    and division through `Int`, which is arrow-rs's own fallback. A standard-library `I256`
    would follow the `Data.Wide` design note's next phase.

g7. **Regex flags and Unicode classes.** Blocks `ILIKE`, `regexp_like(s, p, 'i')` and patterns
    using `\p{L}`. Smallest addition: a case-insensitive compile option in
    `stdlib/text/regex.cinch` built on `kernel/simple-fold`, then `(?i)` and `(?m)`. Unicode
    property classes need the character tables `data/unicode` already ships.

g8. **`f16` as a type.** Blocks Float16 arithmetic kernels; reading and casting through
    `F64` already work in user code. Smallest addition: two prims, `f16-bits-to-f32` and
    `f32-to-f16-bits`, over `U16` in `stdlib/data/machine.cinch` (LLVM `fpext half` and
    `fptrunc`), which also replace `half-to-f64` here.

g9. **Aligned `Bytes`.** Nothing breaks at 8 bytes, the IPC minimum, but a 64-byte-aligned
    buffer is what lets a vector loop start without a peel, and what Arrow writers
    recommend. Smallest addition: `bytes-new-aligned: Nat -> Nat -> Bytes` in the runtime.

g10. **Target features and generic specialisation.** Not library work, listed so it is not
    lost: a documented `--target-cpu`, and confirmation that class-generic kernels are
    specialised. Both are open in [performance-path.md](performance-path.md).

Not gaps: integer families to 128 bits and every overflow policy, bit counting, float total
order, number formatting, date and time arithmetic with zones, LZ4 and Zstandard, byte
search, base64, growable buffers, reference-counted sharing, parallel scopes and atomics.
Cinch's standard library is broader than Rust's here; arrow-rs needs crates for half of
what Cinch ships.

## Verdict

The standard library has enough of the **scalar** facilities: numeric types, overflow
policy, bit operations, float ordering, formatting, time zones and codecs all exist, and
for several of them (zones, Zstandard, LZ4, number formatting) Cinch ships what arrow-rs
takes from crates. It is not yet enough for **buffer** work, because its byte functions
assume a whole, Cinch-allocated `Bytes`, and Arrow's data is slices of buffers that are often
mapped. So the critical path is g1, then g2: a borrowed byte view the standard library
accepts, and a hash table probed by hash and equality. With those two, string kernels,
dictionaries and casts can be written in cinch-arrow on top of the standard library; g3 to
g8 are each a module or a few prims, and none of them blocks reading or writing IPC, which
already works. Separately, the `codecs/` Rust library may now be replaceable by
`text/lz4` and `text/zstd`, which removes this repository's only foreign code once both are
run against Arrow's compressed gold files.
