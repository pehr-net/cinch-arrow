# cinch-arrow

A small Apache Arrow implementation written in [Cinch](https://github.com/iand675/cinch):
in-memory arrays in Arrow's own layout, and the Arrow IPC **file** format, read without
copying (from memory or from a mapped file) and written. It exists to judge Cinch as a systems language on a real format, not to be
used.

**Status: written from Cinch's documentation and standard library source only. It has
never been compiled or run.** Expect compile errors on first contact: the language is
weeks old, changes daily, and its author's syntax rules were learnt from the tutorial,
not from running the compiler. Nothing here has been checked against another Arrow
implementation; [Conformance](#conformance) says how it will be.

## What it covers

| Area | Covered | Refused or absent |
| --- | --- | --- |
| Types | Every type in Schema.fbs: Null, Int, Float 16/32/64, Bool, Decimal 32/64/128/256, Date, Time, Timestamp (with or without a zone), Duration, Interval (year-month, day-time, month-day-nano), Utf8, Binary and their Large and View forms, FixedSizeBinary | None |
| Shape | List, LargeList, ListView, LargeListView, FixedSizeList, Struct, Map, sparse and dense Union, RunEndEncoded, to any depth; dictionary-encoded fields, nested dictionaries, shared dictionaries and delta dictionaries; field and schema metadata, so extension types round-trip; several record batches | Dictionary replacement, which the file format forbids |
| IPC | File format; V5 metadata, and V4 from before Arrow 1.0 (unions with a validity bitmap); reads pre-0.15 unprefixed messages; reads big-endian files, swapping to little-endian; reads LZ4 and Zstandard bodies through Rust codecs | Stream format, writing big-endian, writing compressed bodies |
| Memory | Arrow layout; read arrays are views into the file, held in memory or mapped (Linux), the mapping living as long as any view | The C data interface |

Anything refused comes back as `Err (Unsupported ...)`, never as wrong data.

## Files

| File | What it holds |
| --- | --- |
| `arrow/buf.cinch` | Error type and `Buf`: bounds-checked, read-only byte ranges over `Bytes` or mapped memory |
| `arrow/flatbuf.cinch` | A FlatBuffers reader over `Buf` and a back-to-front builder |
| `arrow/mapped.cinch` | `map-file`: a file mapped read-only and private, through Linux syscalls, as a `Buf` that owns the mapping |
| `arrow/array.cinch` | Types, each type's buffer layout, arrays, value accessors, dictionaries, builders, a column sum |
| `arrow/endian.cinch` | `to-little`: an array read from a big-endian file rewritten little-endian, buffer by buffer according to its role |
| `arrow/ipc.cinch` | `ipc-read-buf: Buf -> Result ArrowError Table` (`ipc-scan` then `ipc-assemble`), `ipc-read` for `Bytes`, and `ipc-write: Table -> Bytes` |
| `arrow/compress.cinch` | `ipc-read-buf-compressed`: a scan's LZ4 and Zstandard buffers decoded through the codecs library, the one module with foreign code |
| `codecs/` | The codecs library, Rust: one C-ABI function, `cinch_arrow_decompress`, over lz4_flex and ruzstd |
| `arrow/integration.cinch` | Arrow's JSON integration format read into a `Table`, and `table-diff`, the comparison Arrow's validators make |
| `main.cinch` | Round trip: write, read, write again, compare bytes and values; then save `roundtrip.arrow`, map it and check it in place |
| `json-integration-test.cinch` | The driver Arrow's integration runner calls: `--mode=JSON_TO_ARROW` and `--mode=VALIDATE` |
| `conformance/run-gold.py` | Runs the driver over every gold file in an arrow-testing checkout and reports pass, not covered or fail |

## Design choices

- **Each type names its buffers once.** `layout` gives the buffers IPC carries for a
  type, in order (validity, offsets, values, sizes), and the reader and writer place
  buffers by that list rather than by a case per type. A view type's data buffers
  follow its own, their number given per array by the batch's `variadicBufferCounts`.
- **A dictionary-encoded array is its indices plus its dictionary.** The field's type
  is the type of its values; its arrays have its index type's layout and carry the
  dictionary as the chunks it arrived in, a first batch and then its deltas, so a delta
  appends rather than copies. Dictionaries are read in footer order and a dictionary of
  dictionaries takes the inner one as it stands when it is read. The writer writes each
  dictionary once, inner ones first, as a first batch and deltas.
- **One byte order in memory.** A big-endian file's arrays are rewritten little-endian
  as they are read, by buffer role: offsets, sizes and fixed-width values reversed per
  value (a decimal whole, an interval per field, a view's length, index and offset),
  bitmaps, bytes and one-byte type ids kept. Everything past the reader sees one layout,
  at the cost of copying those buffers, which is what Arrow C++ does when asked to swap
  on read. The FlatBuffers metadata is little-endian in every file.
- **Accessors follow the indirection.** `arr-union` gives a union slot's child and the
  slot within it, `arr-run` a run-end-encoded slot's run (by binary search on the run
  ends), `arr-dict-slot` a dictionary-encoded slot's entry, `arr-range` a list or list
  view's run of child slots. Decimals and intervals are read as their bytes
  (`arr-fixed`); dates, times, timestamps, durations and year-month intervals as
  integers in their unit (`arr-int`); half floats as doubles, exactly.
- **Nested arrays hold their children.** A list holds offsets and one child array, a
  struct one child per field, a fixed-size list one child `size` times as long, and a
  map is a list of key-value structs, as in Arrow's own layout. IPC flattens them depth
  first, a field node and its buffers then its children's, and the reader rebuilds the
  tree the same way. Child fields and arrays sit in spine types (`Fields`, `Arrays`)
  rather than `List`, the form Cinch's checker accepts in every recursive data type;
  the std lib's JSON and gob types are built the same way.
- **The in-memory form is the IPC form.** An `Array` holds its validity bitmap, offsets
  and values exactly as Arrow lays them out, so writing is serialising buffers, not
  converting. An empty validity buffer means no nulls, as the format allows.
- **Every read is checked.** Each byte access proves its bounds or returns `Err`. A
  reader also refuses any buffer too short for its array's length, offsets that fall
  or overrun, a view outside its data buffer, a list view or union slot outside its
  child, run ends that do not rise or do not cover the array, and a dictionary index
  outside its dictionary, so a malformed file fails at read time rather than showing up
  later as nulls.
- **FlatBuffers by hand, for Arrow's tables only.** Cinch has no FlatBuffers package.
  The builder works back to front as the reference builders do, and gives each table
  field its own 8-byte slot. That costs a few padding bytes per table and keeps every
  scalar naturally aligned, which strict readers check.
- **Views, not copies.** A `Buf` is a slice of `Bytes` or of mapped memory, and slicing
  shares storage, so each array's buffers point into the file. Only a `String` copies
  (`arr-utf8`); `arr-utf8-raw` returns the bytes as a view.
- **Mapped memory through three trusted loads.** Cinch's mmap call returns an address
  that no `Bytes` can wrap, so `arrow/buf` reads mapped memory with three `unsafe` inline
  LLVM prims (a byte, a 32-bit and a 64-bit little-endian load). They check nothing;
  every caller has already checked the slice's bounds. The compiler records each as a
  trust assumption in the build manifest, and `cinch verify-prims --audit-unsafe` audits
  them. The standard library's own `raw-load-*` prims do the same loads but carry the
  `[MVar]` effect, because they serve shared memory that changes; a private read-only
  mapping does not change while it is mapped, so these are pure and the reader stays
  free of effects.
- **The mapping lives as long as its views.** A mapped `Buf` holds the mapping in a
  `Managed` handle (Cinch's reference-counted finalizer), and every slice, array and
  table read from it shares the handle, as Arrow C++'s buffers hold their parent. The
  last one dropped unmaps the file. A slice keeps an offset, not an address: the address
  exists only inside `with-managed`, which keeps the handle alive across each load.
- **Foreign code stays in one module.** Reading is a pure scan, which slices each
  message's buffers as stored, and a pure assembly, which builds the table from a scan
  whose buffers are plain. `ipc-read-buf` is the two together and refuses a compressed
  body. `arrow/compress` decodes a scan's buffers between them, so the `Foreign Codec`
  effect, and the need to link native code, reach only programs that import it, and
  every check the reader makes runs on decoded data.
- **Codecs in Rust, through the C ABI, without C.** Cinch has no LZ4 or Zstandard, and
  writing one is the hand-written general-purpose code we avoid. `codecs/` wraps
  lz4_flex and ruzstd, both MIT and pure Rust (the usual `zstd` crate compiles the C
  library), in one `extern "C"` function that decodes into a buffer Cinch allocates at
  the length the buffer's prefix states, and fails on any other length. It is built
  with `panic = "abort"`, since an unwind cannot cross into Cinch.
- **The reclaimer issues its own syscall.** A `Managed` reclaimer has the empty effect
  row, so it cannot call the standard library's `[IO]` `sys-munmap`. `arrow/mapped`
  declares the munmap syscall as its own `unsafe` prim, as the standard library's
  `linux-munmap` and the `terminal-ui` package do. Freeing a mapping nothing can reach
  is invisible to the program, as freeing a heap block is.

## Checking it, once a toolchain is allowed

Nothing below has been run. Cinch ships prebuilt nightly binaries and needs `clang`.

```sh
cargo build --release --manifest-path codecs/Cargo.toml
cargo test --manifest-path codecs/Cargo.toml
cinch check main.cinch
cinch run main.cinch          # exit 0 means the round trip held
python3 -c "import pyarrow as pa; print(pa.ipc.open_file('roundtrip.arrow').read_all())"
```

Things only a compiler can settle: that Cinch accepts a fresh `Bytes` written by
foreign code (its docs show C reading one, never writing one; if it does not, the codecs
must return memory of their own for Cinch to copy); that the decoder's source stays held
across the call, which it reads after the call for that reason; that a second Rust static
library links beside Cinch's runtime, itself a Rust static library carrying the standard
library (if the linker reports duplicate symbols, link `libcinch_arrow_codecs.so`
instead); that a pure load is never moved out of the
`with-managed` call that keeps its mapping alive; that the reclaimer's munmap, whose
result only feeds a `()`, is not removed as dead code (`asm sideeffect` stops LLVM, but
Cinch's own optimiser runs first); and that `Managed`, which the reference still marks
"coming soon" though the module and its tests are in the tree, works for a payload
record. The `terminal-ui` package shows `unsafe` prims are accepted outside the
standard library.

## Conformance

Arrow implementations prove conformance against each other, not against a written test
list: Arrow's runner, `archery integration` (in apache/arrow, `dev/archery`), describes
every case in a JSON format that every implementation reads. Each implementation ships a
driver with two modes. `JSON_TO_ARROW` writes an IPC file from the JSON; `VALIDATE`
reads an IPC file and requires it to hold the same data as the JSON. The runner crosses
every producer with every consumer (C++, Java, Rust, Go, JavaScript, C#, nanoarrow), and
also validates each consumer against **gold files**: IPC files with their JSON, written by
past Arrow releases and kept in apache/arrow-testing under
`data/arrow-ipc-stream/integration/`. arrow-rs's driver is `arrow-json-integration-test`
in its `arrow-integration-testing` crate; `json-integration-test.cinch` takes the same
command line.

`conformance/run-gold.py` replays the gold half without archery, which has no Cinch
tester. For each case it validates the gold file, round-trips the JSON through our own
writer and reader, and, where pyarrow is installed, has Arrow C++ compare our file with
the gold one, the one step in which another implementation judges what we wrote.

```sh
cargo build --release --manifest-path codecs/Cargo.toml
cinch build json-integration-test.cinch --native-object codecs/target/release/libcinch_arrow_codecs.a -o build/json-integration-test
python3 conformance/run-gold.py ../arrow-testing build/json-integration-test
```

The cases this package can pass, all 91: every case in 0.14.1 (9), 0.17.1 (1),
1.0.0-littleendian (22), 1.0.0-bigendian (22), cpp-21.0.0 (32), 4.0.0-shareddict (1) and
2.0.0-compression (4). Every type, layout and codec in the gold files is among them.

The 2.0.0-compression files bear out the framing `arrow/compress` follows: of their 30
buffers, 4 are empty, 8 are stored as they are (length -1), and 18 are compressed, each
decoding to exactly its stated length, and their integer columns then match the JSON
(a Python check over the files, with the standard library's Zstandard and a small LZ4
frame decoder; it checks the rules, not the Cinch code). The
stream files (`.stream`) are not read; archery turns them into files with each
implementation's own converter, which this package does not have.

The 0.17.1 union case is the one file with V4 metadata and a union; its unions carry
the validity bitmap V5 dropped, which the reader skips. The file bears this out: its
batch lists 28 buffers for a schema whose V5 layout has 24, one more per union.

Two comparison choices follow arrow-rs: values under a null slot are not compared, and
floats compare by their bits. Dictionary-encoded slots compare by the entry they
name, not by index, and dictionary ids are not compared, since a writer may renumber
them. A float32 is parsed as a double, then rounded to single;
a decimal that lands on a single-precision tie after the first rounding would round
differently from a direct parse. The gold values have three decimals and stay below
10,000, so that should not happen; if a float32 slot fails, that is the first suspect.

## Licence

None chosen yet. Cinch itself has no licence, so nothing built on it can be shipped.
