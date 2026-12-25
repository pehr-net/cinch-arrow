# cinch-arrow

Checks Apache Arrow IPC data that came from somewhere else, from a library written in
[Cinch](https://github.com/iand675/cinch) and called from Python or Rust as an ordinary
package. The package carries the compiled library, so calling it needs no Cinch compiler and
no Arrow library.

Use it beside pyarrow or arrow-rs: check the bytes here, then read them there.

## Python

```python
import cinch_arrow

if cinch_arrow.check(data) == 0:          # bytes of an Arrow stream; a file works too
    table = pyarrow.ipc.open_stream(data).read_all()

fixed = cinch_arrow.to_ipc_file(data)     # the same table as a little-endian file, bytes
total = cinch_arrow.sum(data)             # every integer column added up, dates and times included
```

## Rust

```rust
if cinch_arrow::check(&data) == 0 { /* read it with arrow-rs */ }
let fixed: Vec<u8> = cinch_arrow::to_ipc_file(&data)?;
let total: i64 = cinch_arrow::sum(&data);
```

## The calls

Each takes bytes, opens no file and keeps nothing between calls.

- **`check`** gives 0 when the bytes are an Arrow file or stream whose every value holds, and one
  of the codes below when they are not. It checks that every buffer is as long as its column needs,
  that every offset, view, union slot, run end and dictionary index points at something there, and
  the rules of Arrow C++'s full validation: each column's stated count of nulls is the true one,
  text is UTF-8, no map key is null, and dates, times and decimals are in range. It reads every
  value, so it takes time in proportion to the file. The other two calls check the same first.
- **`to_ipc_file`** reads a file or a stream, of either byte order and from metadata version 4
  on, and gives the same table as a little-endian file of version 5. Input it refuses raises
  `cinch_arrow.CinchError` in Python and gives `Err` in Rust, each with the same `code`.
- **`sum`** adds up every column stored as one integer a row, nulls as zero, in wrapping 64-bit
  arithmetic: integers, and also dates, times, timestamps, durations and year-month intervals,
  whose integers count units. On any failure it gives the most negative 64-bit integer, which a
  sum can also be: call `check` first to tell them apart.

## Codes

| code | why the input was refused |
| --- | --- |
| 1 | it ends early, or a place it states lies outside it |
| 2 | it opens as an Arrow file and does not end as one |
| 3 | it is malformed: what it states does not hold together, or a value breaks its type's rules |
| 4 | it uses something this library does not read, a compressed body among them |

## Limits

- A field declared without nulls that holds one is not refused.
- Compressed files and streams are refused, with code 4.
- Each call copies its input once from Rust, and once or twice from Python: twice when it is
  given anything but `bytes`. `to_ipc_file` holds the input and its output together.
  A file whose buffers overlap, or whose footer lists a message twice, is refused with code 3,
  so a small file cannot ask for a large copy.
- When memory runs out the process ends: there is no exception and no `Err`. The library's own
  heap stops at 8 GiB unless the environment says otherwise. Check the size you can afford.
- The built library is for Linux on x86-64, glibc.

## Licence

cinch-arrow is Apache-2.0. Not affiliated with or endorsed by the Apache Software Foundation,
the Apache Arrow project or the Cinch project. Apache Arrow and Arrow are trademarks of the
Apache Software Foundation.
