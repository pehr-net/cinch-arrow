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
total = cinch_arrow.sum("table.arrow")    # every integer column added up, read in place
```

## Rust

```rust
if cinch_arrow::check(&data) == 0 { /* read it with arrow-rs */ }
let fixed: Vec<u8> = cinch_arrow::to_ipc_file(&data)?;
let total: i64 = cinch_arrow::sum("table.arrow");
```

## The calls

- **`check`** gives 0 when the bytes are an Arrow file or stream that reads, and one of the
  codes below when they are not. It checks that every buffer is as long as its column needs,
  and that every offset, view, union slot, run end and dictionary index points at something
  there. It opens no file and keeps nothing between calls.
- **`to_ipc_file`** reads a file or a stream, of either byte order and from metadata version 4
  on, and gives the same table as a little-endian file of version 5. Input it refuses raises
  `cinch_arrow.CinchError` in Python and gives `Err` in Rust, each with the same `code`.
- **`sum`** maps the file at a path, reads it without copying and adds up every integer column,
  nulls as zero, in wrapping 64-bit arithmetic. On any failure it gives the most negative
  64-bit integer. It is there to compare speed with other libraries.

## Codes

| code | why the input was refused |
| --- | --- |
| 1 | it ends early, or a place it states lies outside it |
| 2 | it opens as an Arrow file and does not end as one |
| 3 | it is malformed: what it states does not hold together |
| 4 | it uses something this library does not read, a compressed body among them |

## Limits

- Text is not checked to be UTF-8, and a column's stated count of nulls is not compared with
  its validity bits.
- Compressed files and streams are refused, with code 4.
- `check` and `to_ipc_file` copy the input once. `to_ipc_file` sets no limit on its output,
  which can be much larger than the input when columns share one buffer: check the size you
  can afford before giving it input you do not trust.
- The built library is for Linux on x86-64, glibc.

## Licence

cinch-arrow is Apache-2.0. Not affiliated with or endorsed by the Apache Software Foundation,
the Apache Arrow project or the Cinch project. Apache Arrow and Arrow are trademarks of the
Apache Software Foundation.
