# cinch-arrow

Checks Apache Arrow IPC data that came from somewhere else, from a library written in
[Cinch](https://github.com/iand675/cinch) and called from Python or Rust as an ordinary
package. The package carries the compiled library, so calling it needs no Cinch compiler and
no Arrow library.

Use it beside pyarrow or arrow-rs: check the bytes here, then read them there.

**Don't give it data from people you don't trust yet**: a small file made for the purpose can take
gigabytes of memory, and running out ends your process ([Limits](#limits)).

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
  value, so an ordinary file takes time in proportion to its size; one made to be slow can take
  far longer (see [Limits](#limits)). The other two calls check the same first.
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

**Don't open Arrow files or streams from people you don't trust yet.** A small file made for the purpose can
make every reader here, `ipc-read` and the Rust and Python functions, take far more memory or time than its
size suggests. Found on 2026-12-26 by reading the source; the figures are calculated, not measured, and the
repairs are still to come:

- **A footer that names one message many times.** Only the bodies' lengths are added up against the file's
  size, so a message with an empty body may be named any number of times, and one with a small body as often as
  the sum allows. Its metadata is copied, checked and kept each time. A file of about 0.5 MB that names a
  message of 300 KB 10,000 times keeps about 3 GB.
- **A schema whose fields share names or metadata.** Shared text is copied each time a field refers to it. Tens
  of KB can keep up to about 2 GB, in files and in streams.
- **Many views of one long text.** The check that text is UTF-8 copies the text of each view, one at a time. A
  file of 1 MB can make it copy about 16 GB in all, which takes time rather than memory.

- A field declared without nulls that holds one is not refused.
- Compressed files and streams are refused, with code 4.
- Each call copies its input once from Rust, and once or twice from Python: twice when it is
  given anything but `bytes`. `to_ipc_file` holds the input and its output together.
  A file is refused with code 3 when the buffers of one message hold more than its body, or when
  the bodies its footer lists hold more than the file.
- When memory runs out the process ends: there is no exception and no `Err`. The library's own
  heap stops at 8 GiB unless the environment says otherwise. Check the size you can afford.
- The built library is for Linux on x86-64, glibc.

## Licence

cinch-arrow is Apache-2.0. Not affiliated with or endorsed by the Apache Software Foundation,
the Apache Arrow project or the Cinch project. Apache Arrow and Arrow are trademarks of the
Apache Software Foundation.
