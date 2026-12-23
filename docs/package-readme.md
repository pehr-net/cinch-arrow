# cinch-arrow

Apache Arrow IPC files read in place, from a library written in
[Cinch](https://github.com/iand675/cinch) and called from Python or Rust as an ordinary
package. The package carries the compiled library; nothing else is needed to call it, neither
the Cinch compiler nor an Arrow library.

It exists to judge Cinch as a systems language on a real format. Its one export today is a
workload: the sum of every integer column of an Arrow IPC file.

## Python

```bash
pip install cinch-arrow
```

```python
import cinch_arrow

total = cinch_arrow.sum("table.arrow")   # a str, bytes or path
```

## Rust

```toml
[dependencies]
cinch-arrow = "0.1"
```

```rust
let total: i64 = cinch_arrow::sum("table.arrow");
```

## What `sum` does

It maps the Arrow IPC file at the path, reads its table in place and returns the sum of
every integer column, null slots counting as zero, in wrapping 64-bit arithmetic. On any
failure it returns the most negative 64-bit integer. The call runs on the caller's thread
and may be made from several threads at once.

## Platforms

Linux on x86-64, glibc. The library is built for that target alone.

## Licence

cinch-arrow is Apache-2.0. The compiled library also carries Cinch's runtime and standard
library (Apache-2.0 WITH LLVM-exception) and Rust's standard library (MIT, among the licences
it offers); THIRD-PARTY-NOTICES.md in the package names each and its terms. Not affiliated
with or endorsed by the Apache Software Foundation, the Apache Arrow project or the Cinch
project. Apache Arrow and Arrow are trademarks of the Apache Software Foundation.
