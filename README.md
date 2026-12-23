# cinch-arrow

A small Apache Arrow implementation written in [Cinch](https://github.com/iand675/cinch):
in-memory arrays in Arrow's own layout, and the Arrow IPC **file** format, read without
copying (from memory or from a mapped file) and written, and the IPC **stream** format, read. It exists to judge Cinch as a systems language on a real format, not to be
used.

**An independent work, owned by Pehr Anderson, in deference to the upstream authors.** It
is not affiliated with or endorsed by the Apache Software Foundation, the Apache Arrow
project or the Cinch project. Apache Arrow's specification is authoritative: where this
code disagrees with it, the bug is ours, and an unclear point in the specification is a
question for the Arrow project, not ours to settle in code. Cinch is its authors'; the
patches in `upstream/` are offered to them, theirs to take, change or refuse.

**Status: written from Cinch's documentation and standard library source, then compiled and
run on the VM [Where Cinch runs](#where-cinch-runs) describes, with Cinch at commit
`e5cec2255531` (2026-12-22) and Rust 1.100.1.** Both programs typecheck, the round trip in `main.cinch`
runs clean, mapped reads included, and the driver validates all 91 gold files and their 91
streams, built at the default level and at `--opt-level 2`. Every recursion is proved
to terminate; none is marked `#[diverges]`. Getting there
took a list of fixes the documentation did not prepare us for; [Friction log](#friction-log)
gives each, with the change to Cinch or its docs that would have saved it.

## Three projects

Our Cinch work is three projects (named by Pehr, 2026-12-23). Each has a page on the
`pehr/projects` branch of [pehr-net/cinch](https://github.com/pehr-net/cinch/tree/pehr/projects),
`docs/<project>/README.md`, saying where it stands, and the record its status is drawn from here.

| Project | What it is | Where it stands |
| --- | --- | --- |
| **Cinch Ports** | Libraries that exist on both crates.io and PyPI, ported to Cinch and benchmarked directly against both: Apache Arrow (this repository, against arrow-rs and pyarrow) and FlatBuffers ([cinch-flatbuffers](https://github.com/pehr-net/cinch-flatbuffers), against the `flatbuffers` crate and PyPI package) | [Conformance](#conformance) and [Speed](#speed) here; cinch-flatbuffers' README |
| **Cinch Bindings** | The build and compiler glue that lets Rust and Python call a Cinch library, lets Cinch call any crate or PyPI package, and lays a Cinch library out as a wheel and a crate (`--make-pypi`, `--make-cargo`); its mechanisms are the routes | [docs/cross-language.md](docs/cross-language.md), [docs/route-types.md](docs/route-types.md) |
| **Cinch Patch Series** | Patches to Cinch's Stage 3 compiler (and the seed where Stage 3 needs its half) for what the ports find slow and what the bindings find missing, as branches `pr/NNNN` of [pehr-net/cinch](https://github.com/pehr-net/cinch), each offered upstream only when Pehr decides | [upstream/README.md](upstream/README.md) |

## What it covers

| Area | Covered | Refused or absent |
| --- | --- | --- |
| Types | Every type in Schema.fbs: Null, Int, Float 16/32/64, Bool, Decimal 32/64/128/256, Date, Time, Timestamp (with or without a zone), Duration, Interval (year-month, day-time, month-day-nano), Utf8, Binary and their Large and View forms, FixedSizeBinary | None |
| Shape | List, LargeList, ListView, LargeListView, FixedSizeList, Struct, Map, sparse and dense Union, RunEndEncoded, to any depth; dictionary-encoded fields, nested dictionaries, shared dictionaries and delta dictionaries; field and schema metadata, so extension types round-trip; several record batches | Dictionary replacement, which the file format forbids and a stream may do after a batch; nesting more than 64 deep, Arrow C++'s limit |
| IPC | File and stream formats, told apart by the file's opening magic; V5 metadata, and V4 from before Arrow 1.0 (unions with a validity bitmap); reads pre-0.15 unprefixed messages; reads big-endian files, swapping to little-endian; reads LZ4 and Zstandard bodies through Rust codecs | Writing streams, writing big-endian, writing compressed bodies |
| Memory | Arrow layout; read arrays are views into the file, held in memory or mapped (Linux), the mapping living as long as any view | The C data interface |

Anything refused comes back as `Err (Unsupported ...)`, never as wrong data.

## Files

| File | What it holds |
| --- | --- |
| `arrow/buf.cinch` | Error type and `Buf`: bounds-checked, read-only byte ranges over `Bytes` or mapped memory |
| `arrow/flatbuf.cinch` | A FlatBuffers reader over `Buf` and a back-to-front builder |
| `arrow/mapped.cinch` | `map-file`: a file mapped read-only and private, through Linux syscalls, as a `Buf` that owns the mapping |
| `arrow/array.cinch` | Types, each type's buffer layout, arrays, value accessors, dictionaries, builders, a column sum through `buf-sum-ints`, a kernel in `arrow/buf` that checks each buffer once and reads validity a byte at a time |
| `arrow/endian.cinch` | `to-little`: an array read from a big-endian file rewritten little-endian, buffer by buffer according to its role |
| `arrow/ipc.cinch` | `ipc-read-buf: Buf -> Result ArrowError Table` (`ipc-scan-any`, a file's `ipc-scan` or a stream's `ipc-scan-stream`, then `ipc-assemble`), `ipc-read` for `Bytes`, and `ipc-write: Table -> Bytes` |
| `arrow/compress.cinch` | `ipc-read-buf-compressed`: a scan's LZ4 and Zstandard buffers decoded through the codecs library, the one module with foreign code |
| `codecs/` | The codecs library, Rust: one C-ABI function, `cinch_arrow_decompress`, over lz4_flex and ruzstd |
| `arrow/integration.cinch` | Arrow's JSON integration format read into a `Table`, and `table-diff`, the comparison Arrow's validators make |
| `main.cinch` | Round trip: write, read, write again, compare bytes and values; then save `roundtrip.arrow`, map it and check it in place |
| `json-integration-test.cinch` | The driver Arrow's integration runner calls: `--mode=JSON_TO_ARROW` and `--mode=VALIDATE` |
| `conformance/run-gold.py` | Runs the driver over every gold file and stream in an arrow-testing checkout and reports pass, not covered or fail |
| `bench.cinch`, `bench/run-bench.py` | A timing probe over a mapped file, and the run that times it against pyarrow ([Speed](#speed)) |
| `compare.cinch`, `competitors/`, `bench/compare.py` | A Cinch program timing cinch-arrow against arrow-rs and pyarrow, reached through the `crates` and `pypi` routes and through `competitors/`' hand-written C ABI ([Speed](#speed)) |
| `routes/crates/` | The crates manifest a program here builds its route bridge from: competitors, memchr, regex, and Python |
| `routes/calls.cinch`, `routes/default.cinch` | One call of each kind through the routes, checked, and their cost per call; the same with no manifest of the program's own |
| `cinch-arrow.cinch` | cinch-arrow as a library other languages call: `sum`, exported as `cmp_cinch_arrow_sum` |
| `Cargo.toml` | cinch-arrow as a Rust crate, the `rust` route: configuration only, naming the driver's build script and crate root |
| `package.toml`, `docs/package-readme.md` | cinch-arrow as a Cinch package (its version and licence) and what PyPI and crates.io show for it; `cinch-project --make-pypi --make-cargo` reads both ([project/README.md](project/README.md), "Publishing to PyPI and crates.io") |
| `bench/publish-consumer/` | A crates.io user of cinch-arrow, built by `infra/stage3.py package` against the packed `.crate` files without the Cinch compiler |
| `bench/embed-rust/`, `bench/embed-python.py`, `bench/embed.py` | Rust (`cinch_arrow::sum`) and Python (`cinch_arrow.sum`) calling that library through their routes, each timing it against its own Arrow library ([Speed](#speed)) |
| `project/` | `cinch-project`, the driver that builds a program, a library (`--lib`) or a route's package (`--route rust\|python`), on Stage 3, and lets a program call Rust crates and Python packages (`--route crates\|pypi`, `project/route/`), with each route's fixed files ([project/README.md](project/README.md)) |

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
  body. `arrow/compress` decodes a scan's buffers between them, so its `IO` effect,
  and the need to link native code, reach only programs that import it, and
  every check the reader makes runs on decoded data.
- **Codecs in Rust, through the C ABI, without C.** The pinned standard library carries
  pure-Cinch LZ4 frame and Zstandard (`text/lz4`, `text/zstd`), which the generated
  library docs do not list; until both decode Arrow's compressed gold files, `codecs/` wraps
  lz4_flex and ruzstd, both MIT and pure Rust (the usual `zstd` crate compiles the C
  library), in one `extern "C"` function that decodes into a buffer Cinch allocates at
  the length the buffer's prefix states, and fails on any other length. It is built
  with `panic = "abort"`, since an unwind cannot cross into Cinch.
- **The reclaimer issues its own syscall.** A `Managed` reclaimer has the empty effect
  row, so it cannot call the standard library's `[IO]` `sys-munmap`. `arrow/mapped`
  declares the munmap syscall as its own `unsafe` prim, as the standard library's
  `linux-munmap` and the `terminal-ui` package do. Freeing a mapping nothing can reach
  is invisible to the program, as freeing a heap block is.

### Views

`with-int-array`, `with-float-array`, `with-bool-array` and `with-str-array` hand their
continuation a view of one array's slots (`IntSlots s`, `FloatSlots s`, `BoolSlots s`,
`StrSlots s`), each mapping entered once. What the checker proves about a view:

- **It cannot leave the continuation.** `s` is the continuation's own region
  (`forall s. Option (IntSlots s) -> r`), so returning a view, or anything holding one,
  is refused ("the polymorphic type variable `s` would escape its `forall`"). Outside the
  continuation its addresses may be unmapped.
- **Every read is in range.** `int-slot-at`, `float-bits-at`, `bool-slot-at`,
  `str-start-at` and the rest take `(0 <= i, i < int-slots-len rd)` and so on as
  preconditions, discharged by an `if` at the call; a read without one is refused at
  compile time. Positions are `I64`, so the proof costs no `Nat` arithmetic. These reads
  stay in arrow/buf, with the loops that use them (`sum-int-view`): on Stage 3 a
  precondition over a view's length cannot cross a module boundary (friction 15). Other
  modules read a view through checked readers, `int-slot-of`, `float-slot-of`,
  `bool-slot-of`, `str-slot-of` and `str-byte-of`, each `None` out of range or null.
- **A read at a chosen width is proved to be at the view's width.** `int-slot-kind-at`
  takes `kd == int-slots-kind rd`, since a wider kind would read past the buffer the view
  checked; a loop that carries the kind takes the same precondition, and the branch that
  picks the literal discharges it. The int8 branch passing the int64 kind is refused.
- **A string's bytes are proved inside the data, not inside the string.** Offsets are
  the file's data, so `str-byte-at` takes `j < str-data-len rd`: a malformed offset
  reads the wrong bytes of the buffer, never outside it.

What is trusted, and checked by review and by gold: each `with-*-slots` constructor in
arrow/buf, which checks once that the buffers hold the slots the view claims, and each
accessor's one-line body, a load the precondition keeps inside them. Each kind has its
own view type, so a float cannot be read through an int8 view's narrower bounds. Gold's
SUMS mode reads every top-level array of every gold file through its view and through
the checked accessors and requires them to agree slot by slot; a view broken on purpose
(a float width, a bitmap, a string end, an offset width) fails 3 to 11 files.

## Where Cinch runs

Cinch is weeks old and builds from a crate graph and a JavaScript parser generator nobody
here has reviewed. So Cinch, its packages and everything they pull in exist on two VMs and
nowhere else, and on neither can Cinch reach anything of ours:

- **cincha** (stack `alpha`), a VM on the workstation that holds Cinch and nothing else; the
  rules below hold the whole machine.
- **chatg** (stack `girdwood`), a VM on the laptop girdwood, shared with LiftOff jobs and
  reached through girdwood. There Cinch runs as its own user: the firewall holds that user,
  every sandbox hides the other users' homes, and Cinch has priority there: every core and
  24 GB of the VM's 27 (`cinch.slice`, `conf.LIMITS`), three builds at once. Nothing runs on
  girdwood itself.

| | the workstation | the VM |
|---|---|---|
| this repository | a git checkout, as text | a copy of the files `infra/sandbox.py` ships, no history |
| Cinch, Rust, crates, clang, node | never | yes, at the pins in `infra/conf.py` |
| credentials | push rights, keys | none: no key, no token, no checkout of ours |
| can open | anything | the internet, and no private network |

- **The workstation reaches the VM only over ssh.** `infra/check.py` and `infra/lock.py`
  send text and read text back; nothing they run executes on the workstation.
- **cargo refuses here.** `.cargo/config.toml` points it at a package source that does not
  exist, so `cargo build` in this repository stops before downloading anything; the VM is sent
  the source without it. It works from inside the repository only: never run
  `cargo --manifest-path` from another directory.
- **Fetching and building are separate** (`infra/sandbox.py`). The fetch has the internet and
  runs none of what it downloads. The build runs Cinch, its build scripts, the codecs and our
  code, with no network at all, and writes only its build and work directories.
- **The VM cannot open our networks** (`infra/etc/nftables/`): not the workstation, the router
  or another VM, the resolver's port 53 excepted. Every deploy tries addresses that do answer
  other machines and stops if one answers it (`infra/etc/boundary/check.py`).

Each VM is a stack of the deploy project in `infra/`, built on the deploy library like honeybucket's,
with its state in a backend of its own (`~/.deploy-cinch-arrow`). A deploy allocates cincha
(chatg is made by its owner), shuts Cinch off from our networks, fetches the Rust toolchain,
Cinch and arrow-testing at their pins, and builds Cinch's Rust seed compiler, the `cinch`
command:

```bash
# the maintainers' deploy, stack alpha
```

```bash
# the maintainers' deploy, stack girdwood
```

Every tool below takes `--stack alpha|girdwood|any` (`infra/hosts.py`): `any` sends the job to
the first VM that answers with its build lock free. alpha is the default. girdwood sleeps and
travels with the laptop, so a job sent there may find it gone; `any` passes over it then.
A checkout in a workspace has its own lane on each VM
(`sandbox.LANE`): its tree, outputs and Stage 3 compilers are suffixed `-NAME`, so sessions
working side by side never replace each other's files, and a workspace builds its own
patched Stage 3 once (`infra/stage3.py build --patched`, about ten minutes with the cache).

Then each change is tried there, without a deploy:

```bash
python3 infra/check.py                        # codecs, check, run, driver, gold, in order
python3 infra/check.py check                  # one step
python3 infra/check.py --opt-level 2          # the same, the programs built optimised
python3 infra/check.py bench                  # the timing run, about two minutes
python3 infra/check.py -- check arrow/ipc.cinch   # any cinch command, in the shipped tree
python3 infra/lock.py                         # after changing codecs/Cargo.toml
```

Cinch as a Debian package, built on a VM from the fork's packaging branch with our fixes as
quilt patches (upstream/README.md, "The Debian package"), and tried there against the
compiler it installs:

```bash
python3 infra/deb.py all --stack girdwood     # branch, tools, orig tarballs, build, take
python3 infra/deb.py install --stack girdwood # apt install ./cinch_*.deb on the VM
python3 infra/stage3.py gold --installed --stack girdwood   # any program step, on /usr/lib/cinch
python3 infra/deb.py remove --stack girdwood  # the package and what its install added
```

What compiling and running settled:

- **Foreign code can write a fresh `Bytes`.** The codecs decode into memory Cinch
  allocated, and the decoded LZ4 and Zstandard buffers match the JSON, so the source and
  destination both stay held across the call.
- **Two Rust static libraries do not link together.** Cinch's runtime and the codecs both
  define Rust's allocator symbols (`__rust_alloc` and three more), so the driver links the
  codecs' shared library, `libcinch_arrow_codecs.so`, found at run time through
  `LD_LIBRARY_PATH`.
- **`Managed` works for a payload record.** `main.cinch` maps the file it wrote, reads a
  table through the mapping, and compares it; it exits 0, so the mapping stays alive
  while the views use it.
- **Every recursion is proved to terminate.** Walks over the type tree recurse on the
  `Fields` and `Arrays` spines, which the checker follows through record fields; walks
  that must take a field's children from a helper (`child-fields`) carry a nesting
  depth, `#[decreases(depth, fields)]`, and refuse past 64 levels, Arrow C++'s
  `kMaxNestingDepth`. That limit is also what stops a malformed file whose type refers
  to itself. Loops over a byte range count down a `Nat`. Friction item 12 gives the
  rules this took.
- **Optimised builds give wrong answers for top-level heap constants.** At
  `--opt-level` 1 or more, the second read of a top-level `String` or `Bytes` constant
  sees a different value (seed friction item 18, [docs/friction-rust-seed.md](docs/friction-rust-seed.md)). The library makes such values per use, by
  a function of `Unit`, and passes the gold suite at levels 0 and 2.
- **Node runs only on the VM.** Cinch's build generates its parser with tree-sitter's
  command-line tool, which needs Node, so the VM has Debian's `nodejs` package and nothing
  from npm. Nothing from the JavaScript ecosystem exists on the workstation.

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

```bash
python3 infra/check.py codecs driver gold
```

Those steps build the codecs and the driver on the VM, then run `run-gold.py` there
against arrow-testing at its pin. The VM has Ubuntu's `python3-pyarrow` (23.0.1, Arrow C++),
so every case also has Arrow C++ read the file our writer made and the gold file, and
requires the two tables to be equal. All 91 pass that too. pyarrow's `Table.equals`
leaves out schema and field metadata by default.

All 91 cases pass: every case in 0.14.1 (9), 0.17.1 (1),
1.0.0-littleendian (22), 1.0.0-bigendian (22), cpp-21.0.0 (32), 4.0.0-shareddict (1) and
2.0.0-compression (4). Every type, layout and codec in the gold files is among them.

A pass means something only if a wrong file fails. Validating a gold file against
another case's JSON fails, as it should: primitive against datetime, decimal against
decimal256, big-endian primitive against a zero-length one, dictionary against unsigned
dictionary. The LZ4 and Zstandard files pass against each other's JSON, which is right:
the two JSON files are identical. Changing one byte inside the first batch's body was
caught at six of eight offsets, each naming the column and slot. The other two landed
under null slots, whose values the comparison rightly skips: in
`cpp-21.0.0/generated_primitive`, whose first batch body starts at byte 2592, byte 2700
is slot 10 of column 4 (int16) and byte 3500 is slot 0 of column 16 (int64), both null.

The 2.0.0-compression files bear out the framing `arrow/compress` follows: of their 30
buffers, 4 are empty, 8 are stored as they are (length -1), and 18 are compressed, each
decoding to exactly its stated length, and their integer columns then match the JSON
(a Python check over the files, with the standard library's Zstandard and a small LZ4
frame decoder; it checks the rules, not the Cinch code).

Each case's stream file (`.stream`) is validated against its JSON as well, and all 91
pass. A stream holds the same messages as a file without the footer, each read in
order: dictionaries are taken as they come, a delta appends to its dictionary, and a
dictionary that replaces one after a record batch is refused rather than applied to
batches already read. A map's entry, key and value names are not compared:
Schema.fbs does not fix them, and the `map_non_canonical` streams store the canonical
names where their JSON and files have others.

The driver has one mode of ours besides archery's two. `--mode=SUMS` reads an Arrow file
and requires every top-level integer column's `column-sum`, the kernel, and
`column-sum-reader`, slot by slot through one entry into the mappings, to equal
`column-sum-slots`, read slot by slot through `arr-int`. `run-gold.py` runs it on each gold file and on
our own file of the same case. The gold files hold zero under every null slot, so on
them it checks widths, signs and the big-endian swap; our writer keeps the JSON's values
under nulls, so on our files it checks the masking too. A kernel with its mask removed
fails it in every case with nullable integers.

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

## Speed

**A port is measured against the libraries it competes with, Python's and Rust's, on Stage 3,
and each side calls the others directly** (Pehr, 2026-12-22). Stage 3 is the compiler
users install; the Python and Rust libraries are what a user would otherwise choose. The
Cinch bench calls the Rust and Python libraries by declaring them, through cinch-project's
`crates` and `pypi` routes ([project/README.md](project/README.md), "Calling Rust and
Python"), and also through one C-ABI function per workload written by hand (an `extern "C"`
function in a competitor crate, embedding CPython through pyo3 for Python), so the routes
are timed against the shims; a Rust bench and a Python bench call the Cinch one through the
`rust` and `python` routes, as a crate and as a wheel, with the caller
supplying `main`. Each times all
three in one process on one clock and requires the same answer, so the comparison is
also a differential test. Stage 3 emits a `foreign export` as a plain C symbol, and
`cinch-project --lib shared|static` links a program with exports and no `main` into a
library, and `--route rust|python` into a crate's static library or a wheel
([project/README.md](project/README.md), "Library mode" and "Routes", give what it does and
the rule a caller keeps).

### The newest run

Rendered from the newest record in `bench/results/` by `uv run portbench/render.py .` after
`python3 infra/stage3.py compare --patched --stack girdwood`; [portbench/README.md](portbench/README.md)
says what a record holds and how the intervals and tests are computed. The sections after
this one are earlier, dated runs.

<!-- portbench:begin -->
<!-- DO NOT CHANGE - Autogenerated by portbench/render.py. Edit the records in bench/results/ (by a bench run) instead. -->

**Preliminary.** These figures are the wall-clock time of one call on a shared VM (chatg, load 1.5, 2.4, 2.6 at the start of the run; clock: the Cinch runtime's monotonic clock (cinch_clock_monotonic_ns) around one call), and have not been reviewed for integrity.

2026-12-23 on chatg: chatg, 12 cores (Intel(R) Core(TM) Ultra X7 358H), kernel 7.0.0-56-generic, load 1.5, 2.4, 2.6 at the start; Cinch Stage 3 at upstream `e5cec2255` (2026-12-22), with 13 patches of ours (0001 to 0004, 0006 to 0009, 0011 to 0013, 0015, 0036); `--opt 2`, LTO thin. Median of 20 rounds after a warm-up, milliseconds (95% interval). Every implementation gave the same answer. The full report, with every run so far: [bench/report/](bench/report/README.md).

![cinch-arrow, 2026-12-23 on chatg](bench/report/2026-12-23T1325-chatg.svg)

| case | cinch-arrow | arrow-rs | pyarrow | arrow-rs-shim | pyarrow-shim |
|---|---|---|---|---|---|
| sum/int64 | 11.0 (11.0 to 11.1) | 17.3 (17.0 to 17.9) | 18.3 (18.2 to 18.3) | 16.9 (16.5 to 17.2) | 18.4 (18.2 to 18.6) |
| sum/int8 | 5.08 (5.00 to 5.29) | 16.1 (16.0 to 17.0) | 20.4 (20.3 to 20.6) | 16.1 (15.9 to 16.4) | 20.4 (20.3 to 20.5) |
| sum/uint16 | 5.77 (5.73 to 5.82) | 17.5 (17.4 to 17.6) | 13.8 (13.6 to 14.8) | 17.4 (17.2 to 17.6) | 13.5 (13.4 to 13.8) |
| sum/int32 | 7.96 (7.93 to 7.99) | 21.3 (21.1 to 21.6) | 16.5 (16.4 to 16.6) | 20.9 (20.5 to 21.1) | 16.5 (16.4 to 16.5) |

Cinch's time over each other implementation's, paired by round (95% interval); below 1, Cinch is faster:

| case | Cinch / arrow-rs | Cinch / pyarrow | Cinch / arrow-rs-shim | Cinch / pyarrow-shim |
|---|---|---|---|---|
| sum/int64 | 0.633 (0.614 to 0.648), faster, p < 0.001 | 0.604 (0.599 to 0.609), faster, p < 0.001 | 0.651 (0.638 to 0.672), faster, p < 0.001 | 0.600 (0.592 to 0.607), faster, p < 0.001 |
| sum/int8 | 0.312 (0.298 to 0.320), faster, p < 0.001 | 0.251 (0.242 to 0.256), faster, p < 0.001 | 0.314 (0.304 to 0.321), faster, p < 0.001 | 0.249 (0.244 to 0.259), faster, p < 0.001 |
| sum/uint16 | 0.329 (0.326 to 0.331), faster, p < 0.001 | 0.418 (0.386 to 0.424), faster, p < 0.001 | 0.330 (0.327 to 0.335), faster, p < 0.001 | 0.425 (0.419 to 0.430), faster, p < 0.001 |
| sum/int32 | 0.374 (0.369 to 0.380), faster, p < 0.001 | 0.484 (0.479 to 0.485), faster, p < 0.001 | 0.381 (0.376 to 0.388), faster, p < 0.001 | 0.483 (0.480 to 0.486), faster, p < 0.001 |
<!-- portbench:end -->

The Cinch side runs: `python3 infra/stage3.py compare --patched` builds `compare.cinch` on
patched Stage 3 at `--opt 2` with both routes and the crates manifest `routes/crates`, and
the program times each library around one sum that maps the file, reads its table and sums
every column, nulls as zero: arrow-rs through the `crates` route (competitors'
`arrow_rs_sum`, declared by its path) and through its shim, pyarrow through the `pypi`
route (`memory_map`, `ipc.open_file`, `read_all`, then `column`, `compute.sum` and `as_py`
per column, each a declaration) and through its shim, which runs the same Python inside one
call (main `e5cec2255`, branch `route-import/work` at `e4ef1c2`, 2026-12-22, cincha at 8
cores, load 1.2; median of 7 rounds after one warm-up, the libraries interleaved; 4 columns
of 8 million rows, a tenth null; ms):

| file | cinch-arrow | arrow-rs | arrow-rs shim | pyarrow | pyarrow shim |
|---|---|---|---|---|---|
| int64 | 11.7 | 10.2 | 10.4 | 13.0 | 13.1 |
| int8 | 9.4 | 15.0 | 15.0 | 20.9 | 20.6 |
| uint16 | 8.4 | 13.1 | 13.4 | 12.3 | 12.2 |
| int32 | 10.0 | 14.8 | 14.7 | 13.5 | 13.5 |

**The routes cost nothing measurable on a sum.** Route minus shim is -0.32 to +0.11 ms for
arrow-rs and -0.11 to +0.30 ms for pyarrow, both ways, on calls of 10 to 21 ms: noise, though
the pyarrow route makes 3 + 3 per column Python calls where its shim makes one. Per call,
`routes/calls.cinch` times a million calls of one Rust function (competitors' `cmp_now_ns`,
a clock read) through its shim and through the `crates` route: 25.8 ms and 27.9 to 28.6 ms,
so the route adds about 2 ns a call (its conversions and the record of what each call
lends). A `memchr::memchr` call lending a 5-byte string through `with-text` takes 50 to 52
ns in all, and a Python call (`time.monotonic_ns`, through the `pypi` route) 110 to 124 ns.
The figures before the routes (cinch-arrow 10.6, 9.3, 8.1, 9.6 ms; arrow-rs and pyarrow
through the shims alone) were 5 to 10% lower on every library alike, cinch-arrow's code
unchanged, so the difference is the machine's (other work held a load of 1.2 here).

The table above has cinch-arrow's kernel as main had it at `e5cec2255`. With the kernel
of branch `arrow-speed/work`, the same run on `arrow-speed/work` at `79ca255` (2026-12-22, cincha, load about 2 from
other sessions), alternating with runs of the earlier kernel in the same build, two each;
ms, routes for arrow-rs and pyarrow, cinch-arrow's earlier kernel in brackets:

| file | cinch-arrow | arrow-rs | pyarrow |
|---|---|---|---|
| int64 | 10.0 to 10.8 (12.0 to 12.1) | 10.2 to 11.1 | 13.1 to 14.2 |
| int8 | 4.6 to 4.9 (9.9 to 10.0) | 15.6 to 16.3 | 22.2 to 23.3 |
| uint16 | 6.4 to 6.7 (8.8 to 9.1) | 13.7 to 14.5 | 13.2 to 13.6 |
| int32 | 10.4 to 10.9 (10.5 to 11.0) | 14.6 to 16.1 | 13.9 to 15.1 |

On int64 cinch-arrow and arrow-rs now take the same time, within 3% either way, where
arrow-rs was 13% faster; with the mapping warm, cinch-arrow's kernel alone is 5% faster
(8.1 ms against 8.5), and both spend about 1.4 ms mapping and faulting in the file. On
the narrow types cinch-arrow is fastest, by 1.4 to 4.8 times: its kernel widens as it
adds and sums 8- and 16-bit slots as lanes of a word, while arrow-rs, which has no
widening sum, first casts to a new int64 array (`unary`, its own way), and pyarrow's sum
widens in its kernel too but pays Python's calls per column. All five agree on every sum.
Reconnaissance: one machine, one shape of data, nothing chosen on it. In one process the
int64 lead the kernel has alone does not show; run as separate processes on the same file
(a probe of ours and one of arrow-rs, scratch only), cinch-arrow maps, reads and sums it
in 9.9 ms against arrow-rs's 10.5. What decides that difference is not known.

The other direction runs too, through the `rust` and `python` routes
(docs/cross-language.md): `python3 infra/stage3.py embed --patched` builds `cinch-arrow.cinch`
at `--opt 2` as a wheel and installs it into a venv, and builds the Rust bench
(`bench/embed-rust`) with cargo against the cinch-arrow crate, whose build script builds the
static library; then it runs the Rust bench and the Python bench (`bench/embed-python.py`).
A Rust caller writes `cinch_arrow::sum(path)` and a Python one `cinch_arrow.sum(path)`, with
nothing typed by hand. Each times cinch-arrow against its own library in its own process, on
its monotonic clock, with the same files, rounds and warm-up as above, and every caller must
get the same sum (main `e5cec2255` patched, 2026-12-22, cincha shared with another session's
builds, load 3 to 4 on 8 cores; ms, the ratio to cinch-arrow in the same process in brackets):

| file | from Rust: cinch-arrow | arrow-rs | from Python: cinch-arrow | pyarrow |
|---|---|---|---|---|
| int64 | 11.7 | 10.3 (0.88) | 12.5 | 13.5 (1.08) |
| int8 | 9.6 | 14.7 (1.53) | 9.9 | 21.2 (2.15) |
| uint16 | 8.6 | 14.0 (1.64) | 8.7 | 12.5 (1.43) |
| int32 | 10.4 | 14.8 (1.42) | 10.6 | 13.7 (1.30) |

The absolute times are about 10% above the Cinch-side table's, as are arrow-rs's and
pyarrow's in the same runs, which is the shared VM; the ratios match it, and a Cinch-side
run straight after (`compare --patched`) gave arrow-rs 0.90, 1.57, 1.56 and 1.45 times
cinch-arrow. So the library boundary costs nothing measurable on a 10 ms call, and neither
does the copy of the standard library object a library links without tail-call twins
(project/README.md, "Library mode"). All agree on every sum.

With the kernel of `arrow-speed/work` (`79ca255`, cincha, load about 2; one run; ms, the
ratio to cinch-arrow in brackets):

| file | from Rust: cinch-arrow | arrow-rs | from Python: cinch-arrow | pyarrow |
|---|---|---|---|---|
| int64 | 10.5 | 12.4 (1.18) | 11.9 | 16.8 (1.42) |
| int8 | 5.0 | 16.9 (3.38) | 5.2 | 23.0 (4.43) |
| uint16 | 6.5 | 15.2 (2.32) | 7.0 | 14.0 (2.00) |
| int32 | 10.7 | 16.2 (1.52) | 10.8 | 14.5 (1.34) |

Called from Rust, cinch-arrow is now ahead of arrow-rs on int64 too; all agree on every sum.

Users install Stage 3, the compiler written in Cinch; the figures below are Stage 3's,
patched (`upstream/stage3/`, main `afc1a8f94`, built through `cinch-project` at `--opt 2`,
which imports the library's scalars and links the program's modules with ThinLTO), beside
the Rust seed's from 2026-12-20. Unpatched Stage 3 does not build Arrow (friction 9). Re-measured on main `e5cec2255`
(2026-12-22, `python3 infra/stage3.py program bench.cinch --patched --opt 2`): the same
within noise, the paths that allocate per read 5 to 10% slower. On that main the Rust seed's
own figures are 25 to 30% slower than on our earlier pin (`19f6497a`), pyarrow unchanged. The seed's speed
is not pursued: Stage 3 is the compiler users install.
[docs/stage3-evaluation.md](docs/stage3-evaluation.md) is the full evaluation.

Reconnaissance: nothing is chosen on these numbers. They say where a Cinch reader's time
goes on one machine (the VM, 4 cores) and one shape of data, against Arrow's own C++
through pyarrow. `python3 infra/check.py bench` runs it: pyarrow writes 4 int64 columns of
7,999,992 rows in 8 batches of 999,999 (each ending in a partial validity word), every
tenth slot null, 248 MiB uncompressed; each side maps it, reads it in place and adds up
every column, and the sums must agree. It then sums files of the same shape in int8,
uint16 and int32, the kernel's narrower paths. Times are medians of 7 runs after a
warm-up, page cache warm; ns per value:

| side | what it does | seed, pinned | seed, patched | Stage 3, patched |
| --- | --- | ---: | ---: | ---: |
| Cinch | sum, `column-sum`: the kernel, nulls masked | 7.9 | 0.3 | 0.4 |
| Cinch | the kernel on int8, uint16, int32 columns | 12.7, 12.1, 8.6 | 0.4, 0.4, 0.5 | 0.3, 0.3, 0.3 |
| pyarrow | the same three | 0.6, 0.4, 0.5 | 0.7, 0.4, 0.4 | 0.6, 0.4, 0.4 |
| Cinch | sum through `arr-int`, slot by slot (`column-sum-slots`) | 167 | 134 | 185 |
| Cinch | slot by slot through `with-int-array` (`column-sum-reader`) | 14.8 | 1.1 | 0.9 |
| Cinch | sum the values buffers, one `rd-i64` each | | 51 | 57 to 65 |
| Cinch | sum the values buffers, `buf-sum-i64` | | 0.4 | 0.5 |
| pyarrow | sum, `pyarrow.compute.sum` | 0.4 | 0.4 | 0.4 |

On Stage 3, the paths that allocate per read (`arr-int`, `rd-i64`) spend about half their
instructions freeing what they allocated, through the runtime's out-of-line release
(`rc::release_graph`, `rc::release`, `cinch_drop_slow`; callgrind, 2026-12-21); the seed's
patched build is faster there. The proved kernels allocate nothing per value and run at
pyarrow's speed on either compiler.

The seed's patched column is cinch-arrow's parked seed series, 0003, 0004, 0006 and 0007
([upstream/README.md](upstream/README.md)). Opening the file costs nothing on either side.
What they show:

- **The int64 kernel runs at memory bandwidth; the narrow ones are bound by
  instructions, and sum lanes of a word.** Over a mapping, `buf-sum-ints` sums each
  validity word's 64 slots as one straight-line block without a branch; the loop over
  words counts down a `Nat`, so it terminates by proof, and a partial last word goes slot
  by slot. Stage 3 compiles the loop once and picks the width's block through a jump
  table per word. An int64 or int32 slot costs about five instructions: a load, a mask
  spread from its validity bit by a shift pair, an and and an add, as arrow-rs's
  kernel compiles. LLVM (x86-64) does that only for a bit of the low 32 of a value; a
  bit above them became a test and a branch around the load, so the block reads the
  validity word as two 32-bit halves (int64 kernel 10.0 to 8.1 ms, 2.06 to 1.58 billion
  instructions for nine sums). An 8- or 16-bit block loads eight or four slots as one
  word, zeroes the null ones with a mask built from the validity bits by two multiplies
  and a carry-free add, and sums them in pairs into lanes that hold the whole block
  without carrying (`sum-lanes8`, `sum-lanes16`): int8 9.1 to 3.8 ms, uint16 8.5 to
  5.2 ms, half and two thirds the instructions. None of it is vectorised: the target is
  baseline x86-64, as arrow-rs's build is. The gold files' batches hold at most 20 rows,
  so `run-gold.py` adds a file of every integer type in batches of 1,000 and 333 rows,
  and SUMS must hold on it. docs/performance-path.md has the earlier ladder.
- **A slot read costs about a nanosecond through a view, and the view is proved.**
  `arr-int` enters the mapping on every read (an effect handler) and builds a closure, a
  copy of the mapping record, a `Result` and an `Option` for each answer: a profile of the
  seed's patched build puts 70% of its 134 ns in allocation and reference counting and 15%
  in the handler. A view
  enters an array's mappings once and reads plain values: 0.7 to 0.9 ns a slot, against
  pyarrow's 0.4 to 0.7. The width is chosen once per array, not per slot:
  `sum-int-view` branches on `int-slots-kind` and passes each branch's literal kind to
  the loop, the compiler makes one copy of the loop per width, and
  `int-slot-kind-at` requires the kind proved equal to the view's, which the branch
  supplies. Chosen per read it cost 1.2 ns. A width class instead is passed as a
  dictionary at run time (seed friction item 40, [docs/friction-rust-seed.md](docs/friction-rust-seed.md)). See "Views" under Design choices.
- **The pinned compiler links the standard library as an object LLVM cannot see into**,
  so every standard-library operation stays a call (seed friction item 20, [docs/friction-rust-seed.md](docs/friction-rust-seed.md)); patch 0006 lowers
  it with the program at `--opt-level 2`. Stage 3 has the same gap one module at a time:
  `upstream/stage3/0011` gives each module the library's scalar implementations, and
  ThinLTO joins the program's own modules (friction 21 and 22).
- **Memory is the mapping.** Cinch's peak resident set is 252 MiB, the file it touched;
  pyarrow's is 301 MiB, the file and its interpreter.

## Friction log

What made getting started with Cinch less predictable than its materials promised, each
with a specific change. This log is about the compiler users install, the self-hosted
Stage 3 (`compiler/`, built by upstream's bootstrap ladder; `infra/stage3.py`). The items
found with the Rust seed are parked in [docs/friction-rust-seed.md](docs/friction-rust-seed.md);
the documentation, website and standard-library ones are carried here, since they hold
whichever compiler runs, each with its seed-log number. The seed log's compiler items join
this one only once they reproduce on Stage 3.

1. **`process-args` documents a call shape its type refuses.** Its doc comment in
    `packages/stdlib/effect/process.cinch` and the generated library page say "call it
    as `process-args ()`", but its type is `[IO] Result ProcessError (List String)`, a
    value. `process-args ()` fails with ``cannot apply a value of type [IO] Result
    ProcessError (List String)``. *Change:* a one-line fix to the doc comment.
    (Seed log item 15.)
2. **`string-substring-index` does not say which argument is the needle.** Its type
    is `String -> String -> Option Nat`, with no doc comment. We passed the haystack first,
    and every gold case failed because the driver could not parse its own command line.
    *Change:* name the parameters in the signature, `(needle: String) -> (text: String)
    -> ...`, which Cinch's syntax allows, or add a doc comment; a check over the
    standard library could require one for every function whose parameters share a type.

**Linking Rust**
    (Seed log item 16.)
3. **How to bound an `I64` position for a multi-byte load is not written down, and the
    obvious forms fail.** `bytes-load-le32-at` demands `0 <= i, i + 4 <= bytes-len-i64 b`.
    Branch facts in `I64` (`i <= wrapping-sub-i64 (bytes-len-i64 b) 4`, three spellings
    tried) do not discharge it, and `case decide (i + 4 <= bytes-len-i64 b)` is refused:
    "runtime arithmetic needs an actual checked mathematical implementation before it can
    appear in a dependent type or refinement fact". The form that works is the standard
    library's own, found only by reading `data/bytes`: `if 0 <= i && 4 <= n then (if
    nat-from-i64 i <= n - 4 then ... bytes-load-le32-at b i ...)` with `n = bytes-len b`.
    The refusal and the forms that fail were seen on the seed and are to be rechecked on
    Stage 3; the missing page holds whichever compiler runs. *Change:* show that form in
    reference 06 beside the branch-fact rules, and have the refusal suggest it.
    (Seed log item 30.)
4. **The website's install gives a different compiler from the one the docs describe.**
    https://cinch.systems/downloads/ installs "the latest checked Stage 3 nightly" (the
    self-hosted compiler) with `curl ... install.sh | sh`. The documentation says its
    chapters track the Rust compiler in `seed/`, and reference 16
    (https://cinch.systems/reference/16-support-and-roadmap/) lists features that exist only
    there (`cinch cxx`, `build --shared`, the REPL, `cinch watch`, `cinch pkg`, the JIT), some
    of which the homepage advertises. Building from source is given two ways that differ:
    `tooling/bootstrap.sh check` on the downloads page, `cargo build --manifest-path
    seed/Cargo.toml` in tutorial 01, which also assumes a checkout that install.sh does not
    make. The install's SHA-256 is served from the same host as the binary, so it catches a
    bad download, not a bad host. The cost is real: following tutorial 01, this project
    built and measured the seed for its first weeks, and patched it, before finding that
    users get Stage 3 with an optimiser of its own. *Here:* we build Stage 3 from source
    with upstream's ladder on the VM (`infra/stage3.py`). *Change:* say on the downloads
    page and in tutorial 01 which compiler users get and which chapters do not apply to
    it; one build-from-source route; a signature from a key published elsewhere.
    (Seed log item 36.)
5. **Counts, versions and syntax disagree between pages.** The homepage says 22 tutorial
    and 29 reference chapters; the documentation index says 24 and 31, and its navigation
    lists 25 and 33. Clang is required at 20 (downloads), 19 or later (reference 19, for
    WebAssembly) and at no stated version (tutorial 01). The homepage writes a refinement as
    `refine (pct :: Int) with ...`, reference 06 as `{ x: T | P }`. The homepage says "no
    libc needed" on Linux and macOS; the downloads page says the macOS binaries use system
    libraries. *Change:* generate the counts and the clang version from one source; one
    refinement syntax on the homepage, the reference's.
    (Seed log item 37.)
6. **What the proof system can do is stated three ways.** Reference 06 lists "broader proof
    automation ... a tactic surface" as Coming soon; reference 16 and tutorial 25 document a
    tactic surface as current. Tutorial 25 shows `&&` in proof statements, which our pin
    refuses over machine-integer prims (item 32). `bv_decide`'s 64-bit multiplication limit
    (item 31) is stated nowhere. *Change:* one status per feature, and the limits of each
    tactic beside its description.
    (Seed log item 38.)
7. **No page says what type a position should have.** Reference 05
    (https://cinch.systems/reference/05-numbers-and-primitives/) lists `Usize` for "sizes,
    indices, pointer offsets", while `bytes-get` takes `Nat` and tutorial 13 uses `Fin n` or a
    refined `Nat`. Reference 05 says `Nat` is a tagged immediate, but no page prices it
    against `I64` (item 29: 0.16 against 0.07 s on our reader) or shows how to bound an
    `I64` position for a multi-byte load (item 30). *Change:* a short section in reference
    05 on choosing a position type, with the cost and the bound idiom for each.
    (Seed log item 39.)
8. **No page says what a machine needs to build Stage 3.** `tooling/README.md` gives
    `CINCH_HEAP_LIMIT=2G tooling/bootstrap.sh check -j 2` as an example and nothing else:
    no minimum memory, cores or time. On our VM (4 cores, 7.9 GB, `-j 3`) a cold build of
    main `d7a1b47e4` took 36 minutes, and its peak was 6.9 GB, in stage 0, the cargo
    build of the Rust seed, within 1 GB of the machine; the self-hosted stages peaked at
    3.2, 2.0 and 1.9 GB. *Change:* state a minimum (8 GB is the floor these figures
    suggest, 12 GB comfortable) and the time to expect, beside the build command.
9. **A precondition that calls a region-polymorphic function is refused as ill-sorted.**
    Five lines reproduce it:

    ```
    data Box (s: Region) = { count: I64 }
    len: forall {s: Region}. Box s -> I64
    len b = b.count
    get: forall {s: Region}. (0 <= i, i < len b) => (b: Box s) -> (i: I64) -> I64
    get b i = i
    ```

    Stage 3 reports "type mismatch: expected Int, found I64" at `len b`, then "ill-sorted
    proof predicate"; the seed accepts it. With `Box` not indexed by a region, or with the
    bound a plain `I64` argument, Stage 3 accepts it too, so the region instantiation
    inside a proof predicate is what goes wrong: the call's result seems to be read at the
    default `Int` sort. Every proved view in `arrow/buf.cinch` has this shape (the bound is
    `int-slots-len rd` on an `IntSlots s`), so none of them checks on Stage 3.
    It is six gaps in a row, found one at a time on main `f62aebdfa`:
    a. A call's `I64` result is converted at the predicate's `Int` sort and refused (this
       message), because the signature reader declines an arrow under `forall`.
    b. Converted some other way, the call meets solver arithmetic with no reading for an
       applied function, and
    c. the scheme closure check, which admits a global inside an index only for `Bisim`.
       The plain arrow avoids both by becoming an opaque application, `fn:len b`.
       *Patch:* `upstream/stage3/0003` gives the quantified signature the same form, which
       settles a to c: the declaration checks.
    d. Independent of regions: `if 2 < len b then get b 2` is refused whenever `len`
       returns `I64`, though the seed accepts it. The guard's reader admits a call only
       through a strictness check that needs the function's retained source, which type
       inference does not have, and whose scheme must equal the use's, which a region
       instantiation never does. *Patch:* `upstream/stage3/0009` reads a pure call to a
       defined value as the precondition's `fn:` application (a branch runs only after
       the call returned, and the reading is identity, never the body).
    e. A module exporting such a function is refused at export ("missing defining
       nominal contract: fn:lib/box.len"), on stock Stage 3 too, region or not: the
       exporter takes the `fn:` head for a type. `upstream/held/0010` skips it.
    f. With e passed, every module that imports the signature is refused: "resolved
       predicate needs checked mathematical operands", at a column of the imported
       signature, pinned to line 1 of the importer's file. A predicate may call only a
       *measure*, which an interface exports with its body for the client to unfold;
       an opaque `I64` call has no such body. Accepting it needs an interface entry for
       a function referenced by identity alone, through export, the loader's validation
       and the predicate qualifier: a format decision for upstream, not a small patch.
       Not done. Arrow no longer meets it: its proved reads stay in `arrow/buf`, and
       other modules read through checked readers (friction 15).
    The unproven-precondition message names the obligation and the call's position, but
    not whose precondition it is or where it is declared.
    *Change:* instantiate the region before sorting the predicate; until then the
    reduction above is the report.
10. **The documented project layout cannot be built by the compiler users install.**
    Reference 01 and learn 08 say an import resolves to a file beside the entry, then
    `vendor/`, then the standard library, and upstream's own packages are laid out that
    way under a `package.toml`. Stage 3, which install.sh gives, resolves an import only
    from the one `--interfaces` package on its command line: a sibling module is "missing
    source module or checked interface", with or without `package.toml`, which it reads
    only for compile-time rules. A module's interfaces can be emitted on their own, but
    not joined with the standard library's into one package; upstream does that join in
    its Rust bootstrap tool, for the compiler's modules only, and `cinch pkg` is
    seed-only. So a user of the nightly can build single-file programs only. Stage 3's
    `test` and `bench` runners, which the site never shows, have the same limit.
    Upstream's own tests do run multi-module programs on Stage 3, through the Rust
    `cinch-bootstrap` crate (`module_build` with `pack_interfaces`), which ships no
    command for it. *Change:* say so on the downloads page; give Stage 3 the lookup the
    docs describe, or expose that crate's project build as a command.
11. **A module's object refusal names no symbol.** Stage 3 refused a FlatBuffers module
    with "bootstrap.object: source and provider symbols collide", for any of three
    different causes, with no symbol, definition or line. *Patch:* `upstream/stage3/0001`,
    which names the cause, the symbol and the definition it came from.
12. **A library module whose proof mentions an imported function cannot be built.**
    The proof brings the imported body into the module so it can be unfolded, and Stage 3
    then publishes that function as the module's own, which the object pass refuses
    ("unit lib/a.sub-of is already provided by the library object", with 0001). The seed
    builds the same program. This stopped every cinch-flatbuffers program, whose reader
    proves facts about the builder's `abs-of`. *Patch:* `upstream/stage3/0002`, with an
    eight-line reproducer.
13. **A reserved word used as a name is never called reserved.** `own`, `proof` and the
    rest of the reference's keyword table (`reference/02-lexical-structure.md`, "Identifiers
    and keywords") cannot name a binding or a signature method, which is a reasonable rule;
    the trouble is that no message says so. As a top-level name, Stage 3 gives the line and
    the declaration ("the parser cannot model this declaration: own: Int -> Int"); as a
    method, only the line, with a message about elaboration ("source signature member needs
    checked default or declaration elaboration"). The seed gives line, column and token
    ("expected a name, found Own"), and for `proof` blames a modifier ("modifiers on
    signature methods are not supported"). Neither names the word as reserved, so the
    reader goes looking for a syntax error that is not there. A record field named `own`
    is accepted, as are contextual keywords (`table`) as method names, so the rule is not
    uniform either. The table itself is easy to find; the error does not point to it.
    Our own patch 0003 hit it: a binder named `own` stopped stage 1 at 1632:6.
    *Alternatives:* a parser diagnostic "`own` is a reserved keyword and cannot name a
    binding (reference/02, Identifiers and keywords)" at the token's line and column, in
    both the seed's and Stage 3's parsers; until then, the reference's keyword section
    could quote the messages each compiler gives, so a search for the message finds it.
    The table also disagrees with the lexer both compilers share: the lexer reserves `try`
    and `catch`, which the table omits, and reads `to` and `target` as names, which it
    lists. And the retired forms make more words unusable at a declaration's start
    (`record`, `when`, `using`, `contract` and others), with `target` alone refused as
    the retired `target rewrite`. *Patch:* `upstream/stage3/0004` names the word at its
    line and column, with the reference's anchor; `0006` makes `target` alone a name;
    docs `0003` sets the table to what the lexer reads and lists the retired words, and
    docs `0010` explains early, in learn 03, why keywords are reserved.
14. **A Stage 3 diagnostic gives the phase where the file name goes.** The seed writes
    `cinch: main.cinch: 3:3: ...`; Stage 3 writes `bootstrap.check:6:14: type mismatch ...`.
    In a multi-module build, upstream's build crate prefixes a library module's errors
    with the module (`lib/bump:`) and an entry's with "the entry did not compile", so
    the position can always be found, but no line reads `lib/bump.cinch:6:14`, the form
    editors and terminals make into a link. Two later phases lose the position: the
    object pass's refusal (friction 11) has none, and the closure refusal is pinned at
    `1:1`. An exact `path:line:col` matters most to an AI agent working the code: with it,
    the agent opens one line; without it, it searches a large tree for a short string,
    which costs time and can land on the wrong match (a module name such as `lib/bump`
    can be a file or a directory, and `bootstrap.check` is not a place at all). The same
    holds for a message that refers to documentation: patch 0004 names the reference
    file and its anchor, not a section to look for. *Alternative:* put the source path
    in the diagnostic's first field, as the seed does, and carry the declaration's span
    into the closure and object refusals. *Patch:* `upstream/stage3/0007` (a single file)
    and `0008` (modules, through the crate): every positioned line ends with
    `(in file:line:col)`, and our driver names the real entry file.

15. **A precondition crosses a module boundary only over a built-in measure.** Upstream's
    packages state 878 preconditions and none calls a function of their own: the bounds are
    `bytes-len`, `bytes-len-i64`, `string-length` and arguments. On Stage 3 at `f62aebdfa`
    every other form we tried stops somewhere: an `I64` length is opaque, refused at export
    and then at import (friction 9, e and f); a `Nat` measure that projects a field, or
    matches on one, is refused at export ("source nominal projection requires a local
    proof context"); a region-quantified measure is refused at its own declaration
    ("function precondition has no checked argument scope"). The `I64` twin upstream pairs
    with a measure (`bytes-len-i64: (b: Bytes) -> { r: I64 | 0 <= r && r == bytes-len b }`)
    is a trusted foreign import; written in Cinch, neither compiler proves the equality,
    as neither unfolds a measure's body, and the seed does not carry a field's refinement
    through a projection. The seed accepts the measure forms across modules. Nothing in
    the docs says any of this. *Here:* `arrow/buf` keeps its proved reads (`int-slot-at`
    and the rest) to itself and exports checked readers (`int-slot-of` and the rest, `None`
    out of range or null) and the kernel (`sum-int-view`), which proves its reads where
    they are defined. *Alternatives:* a reference paragraph on what an exported contract
    may mention; an interface entry for a function by identity (friction 9, f).
16. **A `let`-bound lambda that converts its result does not compile on Stage 3.**
    `let g = \k -> u8-to-i64 (h8 k) in g at` is refused with "typed core contains an
    unresolved scheme or error term: ... a clause body is not scoped", at `1:1`; the same
    lambda returning the `U8`, converted at its use, compiles, as do lambdas passed as
    arguments. The seed accepts it; `--check` accepts it too, and only a full build
    refuses it. *Here:* `be32` in `arrow/endian` converts at each use.
17. **The `Foreign` effect has three forms, and none works across modules on Stage 3.**
    Learn chapter 20 names a boundary, `[Foreign Clock, IO]`, and says a foreign import
    needs one of `IO`, `Global`, `Blocking`, `Fail`, `Reentrant` or `ThreadAffine`;
    upstream's packages write a bare `[Foreign, IO]` (119 of 800 imports) and never a
    name. On Stage 3 the bare form is refused in a single file, upstream's own OpenGL line
    included ("global declaration environment is not closed: a global scheme is
    ill-formed", at `1:1`); a named boundary compiles but cannot be imported ("resolved
    effect label has an unknown identity or region"); and a boundary named like a type,
    as ours was (`Foreign Codec`), is read as that type and refused as "a region identity
    cannot be used as a value type". The seed accepted our named form. *Here:*
    `arrow/compress` declares `[IO]`, the standard library's form for a foreign import that
    names no boundary (`effect/clock`). `[IO r]`, which both compilers also accept, upstream
    calls legacy, and it left upstream's compiler on 2026-12-21 (`df9366bb9`); Arrow and
    FlatBuffers write `[IO]` throughout.
18. **A comparison passed as a value once failed in lowering.** `opt-eq eq-i64 ...` in
    `arrow/integration` was refused by Stage 3's runtime lowering ("foreign call must
    supply every checked ABI argument: ... eq-i64"); wrapped as `(\x y -> eq-i64 x y)` it
    compiles. The same call in a small library module compiles either way, so this is
    recorded, not reduced.
19. **A branch fact on a field is not evidence** (seed log 11), on Stage 3 too: under
    `if b.count < 0 then ... else`, the obligation `0 <= b.count` stays open. Binding the
    field to a local first works.
20. **`+` on `I64` reports a missing instance** (seed log 23), on Stage 3 too: "dictionary
    instance resolution failed: no instance for Add I64". `wrapping-add-i64` is the form
    that compiles.

21. **A program built of modules calls the standard library's primitives out of line.**
    Stage 3 compiles one module at a time, and each call into the prebuilt library object,
    `wrapping-add-i64` included, stays an external call: Arrow's proved column sum ran at
    9.3 ns a slot against pyarrow's 0.4, with 344 calls into `prim/machine` in the
    executable. Upstream gives its own optimised build the library's scalar implementations
    as bitcode at each call site (`CINCH_SCALAR_IMPORTS=1`, since `1f5110689`), but only
    through a constructor a program's build cannot reach. *Patch:* `upstream/stage3/0011`,
    `Base::import_scalars`; `cinch-project` uses it at `--opt` 1 or more. With it the same
    sum runs at 0.5 ns a slot. Calls between a program's own modules are friction 22.
22. **Calls between a program's own modules stay out of line, and plain ThinLTO keeps most
    of them.** Upstream builds nothing with link-time optimisation, and its program build
    (the `cinch-bootstrap` crate) takes clang and link flags but chooses none, so a reader
    split across modules pays a call for every accessor: cinch-flatbuffers' reader bench,
    whose loads are in `flatbuffers/build` and whose accessors are in `flatbuffers/read`,
    ran in 0.17 s against the Rust `flatbuffers` crate's 0.03. ThinLTO at LLVM's default
    limits took it to 0.13 s: a module exports a small wrapper (`load-scalar.lent`) that
    forwards to a private body with its cold paths, and the body is over the default
    import limit (100 instructions), so each load stayed a call with seven saved
    registers. With the import limit and inline threshold at 2000 it runs in 0.06 s, the
    same build time (3.5 s) and a binary 0.5% larger; the import limit alone gives 0.08.
    *Here:* `cinch-project` links with ThinLTO at `--opt` 2 or more, those limits, lld and
    `-no-pie` (the library object is not position-independent); `--no-lto` measures
    without. Every result is the same: Arrow's gold files 91/91, FlatBuffers 51/51.
    *Change:* the crate could offer the same as its program build's default at `-O2`.
23. **An `I64` bound written with a wrapping step is not read as arithmetic.** A word load
    states its precondition in `I64` (`i + 4 <= bytes-len-i64 b`), but `+` and `-` on
    `I64` have no instance (friction 20) and the checker does not read the
    `wrapping-add-i64` and `wrapping-sub-i64` that compile, so the plain guard
    `if 0 <= i && i <= wrapping-sub-i64 n 4` is refused. The standard library's own form
    goes through `Nat` (`nat-from-i64 i <= n - 4`), and pays a tag, a conversion and a
    `Nat` compare on every load. *Patch:* `upstream/stage3/0013` reads a wrapping step as
    exact where the facts prove its value stays in range, and nowhere else.
    `upstream/compiler/0013` is its seed half, with the same answers, so the bound
    compiles on both compilers. cinch-flatbuffers' `u32` load takes the `I64` bound with
    them: 24% fewer instructions in its Stage 3 reader bench, 0.06 s to 0.05 s (Rust 0.03).

24. **A foreign import is not a value.** Passing one to a function
    (`foreign-sum raw-arrow-rs-sum path`, with `foreign-sum` applying it) stops Stage 3 with
    "foreign call must supply every checked ABI argument ... actual []": a foreign import is
    called only where it is named, with every argument. The message names the import and
    the arguments it expected, but not the rule, and the language guide does not say a
    foreign import is not first-class. *Workaround:* one wrapper per import
    (`compare.cinch`). *Alternative:* the guide's foreign-import section states it, and the
    message says "a foreign import cannot be passed as a value; wrap it in a function".

25. **`cinch_` is reserved for foreign export symbols, and nothing says so.** Exporting
    `cinch_arrow_sum` stops Stage 3 with "reserved foreign export symbol", naming no rule;
    `compiler/cinch/foreign.cinch` reserves `llvm.`, `cinch.` and `cinch_`, all but
    `cinch_export_`. Neither reference/15's foreign-export section nor learn/20 mentions
    it. *Workaround:* `cmp_cinch_arrow_sum`. *Alternative:* the reference lists the
    reserved prefixes, and the message names them and the `cinch_export_` escape.
26. **CONFORMANCE.md D65 says an export program "may be linked as a library", and nothing
    links one.** Stage 3's CLI and the bootstrap crate's pass link executables only, no
    document says what a C caller must set up, and the runtime's `cinch_reclaim_enable`
    says "the code generator's global constructor calls it" while Stage 3 calls it from
    the generated `main`, which a library lacks. Nor can the output be a shared library
    by ordinary means: symbol names carry `@`, which ELF linkers read as versions, and
    the standard library object's apply stubs hold absolute pointers in `.text` (item 28).
    *Workaround:* `cinch-project --lib` ([project/README.md](project/README.md)).
    *Alternative:* a library output in the build, its caller's rule in reference/15, and
    the four changes docs/cross-language.md ("Library mode on Stage 3") proposes.
27. **`cinch build --shared` is documented as the way to build a library, and the compiler
    users install has no such option.** reference/01's command table and reference/15
    ("produces a shared library without requiring `main`") state it without a qualifier,
    as does examples/cxx/exports/README.md; only reference/16's support table says "Rust
    seed only ... the self-hosted driver does not implement these yet". *Workaround:*
    `cinch-project --lib` and `--route`. *Alternative:* the same qualifier beside the
    option in reference/01 and reference/15, until Stage 3 has it.
28. **The standard library object makes every library carry text relocations, and no
    option builds it without them.** The object Stage 3 links is the pinned
    library-provider seed's (`compiler/pins/library-provider.lock.json`); each of its
    10,415 apply stubs has prefix data in code holding the absolute address of its
    tail-call twin, an `R_X86_64_64` in `.text`. A shared library then needs `-z notext`,
    loads only where text relocations are allowed, and a static one cannot link into a
    position-independent executable (Rust's default) without the same flag. The seed's
    codegen drops the prefix for `--shared` (`tail_apply`), but `emit-object`, which
    builds the provider's object, refuses `--shared`. *Workaround:* cinch-project links a
    copy compiled from the object's own `library.ll` with the prefix words zero, which
    every reader treats as "no twin" (project/README.md, "Library mode"). *Alternative:*
    the provider also emits a position-independent object without the prefix (or with a
    stub-relative offset), for a library build to link.
29. **reference/15 admits `Bytes` and `#[repr(transparent)]` records at the foreign boundary,
    and Stage 3 refuses both.** Its table of admitted types lists `Bytes` and the three
    layout attributes; `foreign import ccall "f" f: Bytes -> [IO] I64` stops with "Bytes has
    no C representation at the foreign boundary", a `String` the same, and a
    `#[repr(transparent)]` record of one `I64` "has no C representation" too.
    `compiler/cinch/foreign.cinch` (`parameter-for`) admits machine scalars, `Unit`,
    recorded aggregates, `opaque type`s and the pointer types, and refuses `Bytes`, `String`
    and `Int` by name. *Here:* the routes pass text as an `opaque type` view made from
    `bytes-data` and `bytes-len-i64` (project/README.md, "Calling Rust and Python"). *Alternative:* the table
    says what Stage 3 admits, or Stage 3 admits `Bytes` as a pointer and a length, kept alive
    for the call (docs/cross-language.md).
30. **An `opaque type` handle must not be null, and that is found only at run time.** A
    foreign import returning an `opaque type` that returns NULL stops the process with
    "cinchruntime: a foreign boundary contract was violated: null pointer where the binding
    requires non-null", naming neither the import nor the type. reference/04 and 15 describe
    opaque types as values from across the boundary and do not say they are non-null.
    *Here:* a failed route call returns an empty handle, never null. *Alternative:* the
    reference states it, the message names the import, and a nullable opaque handle has a
    form (`MaybeNull`, as `RawPtr` has).
31. **`with-alive` and `keep-alive` cannot be imported on Stage 3.** `foreign/managed` exports
    both, and its comment gives `with-alive buf (c-call (bytes-data buf))` as the way to keep
    bytes alive across a foreign call; a Stage 3 program importing them gets "`foreign/managed`
    has no member `keep-alive`" and "unknown name with-alive". Not reduced further. *Here:*
    the bytes are used again after the call (`release-alive` in `route/held` takes their
    length), as compare.cinch already did.

32. **A linear (`%1`) value is freed while its caller still holds it.** Stage 3 takes a
    `%1` type as proof that a value's count is one, updates it in place and frees it with no
    count test; but a caller retains what it passes and releases it when its let chain ends,
    so the count is two. reference/10 presents `%1` as the strongest ownership guarantee and
    the in-place update as safe. Found building cinch-flatbuffers' builder as a `%1` record,
    which segfaulted in `alloc.ctor`; `CINCH_RC_DEBUG=1` names it ("reference count
    operation on a freed or corrupt block"). *Change:* upstream/stage3/0015, which keeps the
    run-time count test unless uniqueness was proved; its message carries a 30-line
    reproducer. *Here:* the builder is a record of mutable buffers rather than a `%1` value.
33. **A dead binding is released at the end of its let chain, not where reference/10 says.**
    reference/10 (Automatic reference-counted reclamation) says "a dead binding releases at
    the start of its path"; on Stage 3 a caller retains an argument before each call and
    releases its own reference after the last `let`, so a value threaded through a chain of
    calls (`let b1 = f b0 in let b2 = g b1 in ...`) is retained and released once per call and
    is never unique inside the callee. In cinch-flatbuffers' builder those calls, which are
    out of line, are 41% of the instructions. *Change:* move a binding's last use into the
    call that consumes it, as the reference describes, or say in the reference what is done.
34. **`copyOut` cannot read a `Bytes` field through a borrow.** reference/10 gives `copyOut`
    as the way to read out of a `Ref`, for a `Copy` value; a `Bytes` field of a borrowed record
    is refused ("requires structural Copy evidence for Bytes"), and the reference names no
    other way to pass that field on borrowed. *Change:* a borrowed read of a field that is
    itself a heap value, or a line in the reference saying to match the record instead.
35. **A record nested in a `%1` record is re-allocated when it is bound.** Stage 3 stores a
    nested record's fields flat inside its owner, so `case b of B { cold = c, .. }` builds a
    new record for `c`, an allocation the source does not show. *Change:* say so in the
    reference, beside the in-place update it promises, or bind the nested record by reference.
36. **A `RawPtr` parameter of a recursive function can reach LLVM as an `i64`.** In
    `sum-from p k i acc = ... sum-from p (k - 1) (wrapping-add-i64 i 1) (wrapping-add-i64 acc
    (u8-to-i64 (lent-u8 p i)))`, Stage 3 at `--opt 2` builds a closure for the call's
    arguments and stores `p`, a `ptr`, with `store i64`, which clang refuses ("'%arg0' defined
    with type 'ptr' but expected 'i64'"); binding the accumulated argument with `let` first
    compiles (routes/exports/route-exports.cinch). The same shape with a `BytesBuilder` in
    place of `acc` (cinch-arrow.cinch's `push-lent`) compiles. *Change:* store a pointer
    argument as a pointer, or widen it with `ptrtoint`, wherever a closure captures it.

### To recheck on Stage 3

What the seed's parser and checker accepted or reported, which Stage 3 decides with its
own. Each joins the log above when it reproduces there, and is dropped when it does not:

- Seed log 9: A user type named `Array` gives an error about exports.
- Seed log 10: An `else` at its `if`'s column inside a `do` or `case` block starts a new statement.
- Seed log 12: The termination rules are learnt by compiling.
- Seed log 13: `#[diverges]` is refused on a foreign import, though the docs use it there.
- Seed log 14: `main` with two effects needs the form one tutorial page shows.
- Seed log 19: A second definition of a name is reported as an arity error.
- Seed log 22: A keyword used as a parameter name is reported as a missing `=`.
- Seed log 24: A `case` as a `let` binding's value must indent its alternatives past the binding.
- Seed log 25: A type of your own named `Task` is linear.
- Seed log 26: `%` is refused inside a proof over naturals.
- Seed log 27: `bv_decide` refuses an equation whose sides come from different widths.
- Seed log 28: Whether an imported module's `bv_decide` proof checks depends on the rest of the program.
- Seed log 31: No law over an index times a stride can be proved on `I64`.
- Seed log 32: `&&` is refused in a proof's statement, with a carrier message.
- Seed log 33: A proof named like `x-in-range-1` is a parse error far from its cause.
- Seed log 34: A proof cannot see through an instance operator, so proved code is written with prims.
- Seed log 41: Two parse errors that name the wrong thing.

Not carried, as they concern the seed's own build, command line, code generation or
speed: seed log items 1, 2, 3, 4, 5, 17, 18, 20, 21, 29, 35 and 40.


## Licence

Copyright 2026 Pehr Anderson. Apache-2.0 ([LICENSE](LICENSE)), for the whole repository. Cinch is licensed Apache-2.0 WITH
LLVM-exception since main `65ea4eeaa` (2026-12-21), which covers the compiler, its standard
library and the `cinch-bootstrap` crate `project/` builds on; revisions before it carry no
licence. The patches in `upstream/` change Cinch's files and would go to it under Cinch's
own licence.

## Where it lives

`origin` is the maintainers' private copy, on their own
Forgejo that is the backup. Nothing is public; a public copy waits on the copyright holder
and a cut of this README for outside readers.
