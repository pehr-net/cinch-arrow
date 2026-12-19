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
| Types | Int 8/16/32/64 signed and unsigned, Float 32/64, Bool, Utf8, Binary, FixedSizeBinary, LargeUtf8, LargeBinary | Everything else, including Null, Date, Timestamp, Decimal, the view types |
| Shape | Nested List, LargeList, FixedSizeList, Struct and Map, to any depth; several record batches | Union, run-end encoded, dictionaries |
| IPC | File format, V5 metadata, reads pre-0.15 unprefixed messages | Stream format, compressed bodies, big-endian data |
| Memory | Arrow layout; read arrays are views into the file, held in memory or mapped (Linux), the mapping living as long as any view | The C data interface |

Anything refused comes back as `Err (Unsupported ...)`, never as wrong data.

## Files

| File | What it holds |
| --- | --- |
| `arrow/buf.cinch` | Error type and `Buf`: bounds-checked, read-only byte ranges over `Bytes` or mapped memory |
| `arrow/flatbuf.cinch` | A FlatBuffers reader over `Buf` and a back-to-front builder |
| `arrow/mapped.cinch` | `map-file`: a file mapped read-only and private, through Linux syscalls, as a `Buf` that owns the mapping |
| `arrow/array.cinch` | Types, arrays, value accessors, builders from lists, a column sum |
| `arrow/ipc.cinch` | `ipc-read-buf: Buf -> Result ArrowError Table`, `ipc-read` for `Bytes`, and `ipc-write: Table -> Bytes` |
| `arrow/integration.cinch` | Arrow's JSON integration format read into a `Table`, and `table-diff`, the comparison Arrow's validators make |
| `main.cinch` | Round trip: write, read, write again, compare bytes and values; then save `roundtrip.arrow`, map it and check it in place |
| `json-integration-test.cinch` | The driver Arrow's integration runner calls: `--mode=JSON_TO_ARROW` and `--mode=VALIDATE` |
| `conformance/run-gold.py` | Runs the driver over every gold file in an arrow-testing checkout and reports pass, not covered or fail |

## Design choices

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
  reader also refuses any buffer too short for its array's length, so a malformed file
  fails at read time rather than showing up later as nulls.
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
- **The reclaimer issues its own syscall.** A `Managed` reclaimer has the empty effect
  row, so it cannot call the standard library's `[IO]` `sys-munmap`. `arrow/mapped`
  declares the munmap syscall as its own `unsafe` prim, as the standard library's
  `linux-munmap` and the `terminal-ui` package do. Freeing a mapping nothing can reach
  is invisible to the program, as freeing a heap block is.

## Checking it, once a toolchain is allowed

Nothing below has been run. Cinch ships prebuilt nightly binaries and needs `clang`.

```sh
cinch check main.cinch
cinch run main.cinch          # exit 0 means the round trip held
python3 -c "import pyarrow as pa; print(pa.ipc.open_file('roundtrip.arrow').read_all())"
```

Things only a compiler can settle: that a pure load is never moved out of the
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
cinch build json-integration-test.cinch -o build/json-integration-test
python3 conformance/run-gold.py ../arrow-testing build/json-integration-test
```

The cases this package can pass, 26 of the 91:

| Directory | Cases |
| --- | --- |
| 0.14.1 | primitive, primitive_no_batches, primitive_zerolength, nested, map |
| 1.0.0-littleendian | the three primitive cases, primitive_large_offsets, nested, recursive_nested, map, map_non_canonical, nested_large_offsets |
| cpp-21.0.0 | the three primitive and three binary cases, large_binary, nested, recursive_nested, map, map_non_canonical, nested_large_offsets |

The rest need types or features this package refuses, and report "not covered"
(driver status 3) rather than failing. The big-endian directory is refused whole, as the
reader requires little-endian data. The stream files (`.stream`) are not read; archery
turns them into files with each implementation's own converter, which this package does
not have.

Two comparison choices follow arrow-rs: values under a null slot are not compared, and
floats compare by their bits. A float32 is parsed as a double, then rounded to single;
a decimal that lands on a single-precision tie after the first rounding would round
differently from a direct parse. The gold values have three decimals and stay below
10,000, so that should not happen; if a float32 slot fails, that is the first suspect.

## Licence

None chosen yet. Cinch itself has no licence, so nothing built on it can be shipped.
