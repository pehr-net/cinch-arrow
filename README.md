# cinch-arrow

A small Apache Arrow implementation written in [Cinch](https://github.com/iand675/cinch):
in-memory arrays in Arrow's own layout, and the Arrow IPC **file** format, read and
written. It exists to judge Cinch as a systems language on a real format, not to be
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
| Memory | Arrow layout in owned `Bytes` | Zero-copy views of a mapped file; the C data interface |

Anything refused comes back as `Err (Unsupported ...)`, never as wrong data.

## Files

| File | What it holds |
| --- | --- |
| `arrow/flatbuf.cinch` | Error type, bounds-checked reads, a FlatBuffers reader and back-to-front builder |
| `arrow/array.cinch` | Types, arrays, value accessors, builders from lists, a column sum |
| `arrow/ipc.cinch` | `ipc-read: Bytes -> Result ArrowError Table` and `ipc-write: Table -> Bytes` |
| `main.cinch` | Round trip: write, read, write again, compare bytes and values; saves `roundtrip.arrow` |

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
- **Copies, not views.** Reading copies each buffer out of the file. Sharing live memory
  needs a mapped file wrapped as `Bytes`, which Cinch's public byte API does not offer:
  its mmap call returns a raw address.

## Checking it, once a toolchain is allowed

Nothing below has been run. Cinch ships prebuilt nightly binaries and needs `clang`.

```sh
cinch check main.cinch
cinch run main.cinch          # exit 0 means the round trip held
python3 -c "import pyarrow as pa; print(pa.ipc.open_file('roundtrip.arrow').read_all())"
```

The pyarrow read is the conformance test that matters. The reverse direction is the
next one: write a file from pyarrow with the same three columns and read it here.

## Licence

None chosen yet. Cinch itself has no licence, so nothing built on it can be shipped.
