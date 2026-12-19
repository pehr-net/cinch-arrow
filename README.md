# cinch-arrow

A small Apache Arrow implementation written in [Cinch](https://github.com/iand675/cinch):
in-memory arrays in Arrow's own layout, and the Arrow IPC **file** format, read without
copying (from memory or from a mapped file) and written. It exists to judge Cinch as a systems language on a real format, not to be
used.

**Status: written from Cinch's documentation and standard library source only. It has
never been compiled or run.** Expect compile errors on first contact: the language is
weeks old, changes daily, and its author's syntax rules were learnt from the tutorial,
not from running the compiler. Nothing here has been checked against another Arrow
implementation.

## What it covers

| Area | Covered | Refused or absent |
| --- | --- | --- |
| Types | Int 8/16/32/64 signed and unsigned, Float 32/64, Bool, Utf8 | Everything else, including LargeUtf8, Date, Timestamp, Decimal |
| Shape | Flat columns, several record batches | Nested types (List, Struct, Map), dictionaries |
| IPC | File format, V5 metadata, reads pre-0.15 unprefixed messages | Stream format, compressed bodies, big-endian data |
| Memory | Arrow layout; read arrays are views into the file, held in memory or mapped (Linux) | Lifetime tied to the views; the C data interface |

Anything refused comes back as `Err (Unsupported ...)`, never as wrong data.

## Files

| File | What it holds |
| --- | --- |
| `arrow/buf.cinch` | Error type and `Buf`: bounds-checked, read-only byte ranges over `Bytes` or mapped memory |
| `arrow/flatbuf.cinch` | A FlatBuffers reader over `Buf` and a back-to-front builder |
| `arrow/mapped.cinch` | `map-file` and `unmap`: a file mapped read-only and private, through Linux syscalls |
| `arrow/array.cinch` | Types, arrays, value accessors, builders from lists, a column sum |
| `arrow/ipc.cinch` | `ipc-read-buf: Buf -> Result ArrowError Table`, `ipc-read` for `Bytes`, and `ipc-write: Table -> Bytes` |
| `main.cinch` | Round trip: write, read, write again, compare bytes and values; then save `roundtrip.arrow`, map it and check it in place |

## Design choices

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
  trust assumption in the build manifest.
- **The mapping's lifetime is the caller's.** Views read from a mapping must not be used
  after `unmap`. Every `Buf` holding the mapping in a `Managed` handle, so the last view
  unmaps it as Arrow C++'s parent buffers do, is the next step.

## Checking it, once a toolchain is allowed

Nothing below has been run. Cinch ships prebuilt nightly binaries and needs `clang`.

```sh
cinch check main.cinch
cinch run main.cinch          # exit 0 means the round trip held
python3 -c "import pyarrow as pa; print(pa.ipc.open_file('roundtrip.arrow').read_all())"
```

The pyarrow read is the conformance test that matters. Two things only a compiler can
settle: that the three loads, declared pure, are never moved before their bounds check
or after `unmap` (the demo computes its result before unmapping for that reason), and
that `unsafe` prims are accepted outside the standard library. The reverse direction is the
next one: write a file from pyarrow with the same three columns and read it here.

## Licence

None chosen yet. Cinch itself has no licence, so nothing built on it can be shipped.
