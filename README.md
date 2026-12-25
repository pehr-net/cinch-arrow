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
patches in the Cinch Patch Series are offered to them, theirs to take, change or refuse.

**Status: written from Cinch's documentation and standard library source, then compiled and
run on the VM [Where Cinch runs](#where-cinch-runs) describes, with Cinch at commit
`e5cec2255531` (2026-12-22) and Rust 1.100.1.** Both programs typecheck, the round trip in `main.cinch`
runs clean, mapped reads included, and the driver validates all 91 gold files and their 91
streams, built at the default level and at `--opt-level 2`. At Cinch `dd48b4847`,
on Stage 3 with no patches and built with cinch-flatbuffers' main branch at `e0f5814`, the
round trip, the malformed files and the 91 gold files pass, and every claim of
[proofs/result.json](proofs/result.json) was checked. The cinch-flatbuffers release pinned
here needs two patches ([Where Cinch runs](#where-cinch-runs)). Every recursion is proved
to terminate but one, a sum loop marked `#[diverges]` that only the timing programs call, to
price the counter a termination proof needs. Getting there
took a list of fixes the documentation did not prepare us for; the friction log
gives each, with the change to Cinch or its docs that would have saved it.

## Known faults

Found on 2026-12-25 and not repaired yet. The first three give wrong data without an error, so do
not use this library on files you did not make.

- **A bad value reads as a null.** Opening a file checks its lengths, offsets and indexes, but
  not that its text is UTF-8. `arr-utf8` returns `None` for a string that is not UTF-8, exactly as
  it does for a null. The other accessors (`arr-int`, `arr-range` and the rest) turn every failed
  read into `None` too: they meet one on an array you built yourself, or on a mapped file that
  changed after it was opened. `None` is also the answer for a slot past the end and for a column
  of another type.
- **A null can read as a value.** A column's stated count of nulls is not compared with its
  validity bits. When a file states 0, the bits are never looked at, and a slot they mark as null
  comes back as whatever its bytes hold.
- **A sum of 0 can mean there was no sum.** `column-sum` counts a column that is not of integers,
  or cannot be read, as 0. Test the column's type first.
- **A small file can use up the memory.** Buffers that all name the same bytes, or a footer that
  lists one batch many times, are each copied where the file is byte-swapped or written again.
  The process ends when memory runs out.
- **A caller cannot limit the memory a compressed file takes.** A buffer's stated length is held only
  to what its codec can reach, 65,536 times the stored bytes for Zstandard and 256 times for LZ4,
  and each buffer is allocated at that length. A 1 MB file can ask for 64 GB.
- **A file with very many columns, buffers or batches overflows the stack**, when read as well as
  when written, and the process ends without an error. On a thread with a stack of 2 MiB, as Rust
  gives one, files with 300,000 columns, 400,000 buffers in one column (6.4 MB in all) and 100,000
  batches each did it on 2026-12-25; the smallest that does is not known.

## Part of the Cinch projects

cinch-arrow is one of the Cinch Ports, one of our three Cinch projects. Each project has a page
on the fork's [`pehr/projects` branch](https://github.com/pehr-net/cinch/tree/pehr/projects), its public face; the maintainers' README holds the
table of all three. This repository holds the port alone: its build and test steps are its own (`port.json`,
`steps/`), run by a porting driver, `run.py`, through the maintainers' tooling; the driver and routes that let Rust and Python call it are
cinch-bindings, and the compiler patches its findings led to are the
Cinch Patch Series.

## What it covers

| Area | Covered | Refused or absent |
| --- | --- | --- |
| Types | Every type in Schema.fbs: Null, Int, Float 16/32/64, Bool, Decimal 32/64/128/256, Date, Time, Timestamp (with or without a zone), Duration, Interval (year-month, day-time, month-day-nano), Utf8, Binary and their Large and View forms, FixedSizeBinary | None |
| Shape | List, LargeList, ListView, LargeListView, FixedSizeList, Struct, Map, sparse and dense Union, RunEndEncoded, to any depth; dictionary-encoded fields, nested dictionaries, shared dictionaries and delta dictionaries; field and schema metadata, so extension types round-trip; several record batches | Dictionary replacement, which the file format forbids and a stream may do after a batch; nesting more than 64 deep, Arrow C++'s limit |
| IPC | File and stream formats, told apart by the file's opening magic; V5 metadata, and V4 from before Arrow 1.0 (unions with a validity bitmap); reads pre-0.15 unprefixed messages; reads big-endian files, swapping to little-endian; reads LZ4 and Zstandard bodies through Rust codecs | Writing streams, writing big-endian, writing compressed bodies |
| Memory | Arrow layout; read arrays are views into the file, held in memory or mapped (Linux), the mapping living as long as any view | The C data interface |

A type or feature this table lists as refused comes back as `Err (Unsupported ...)`. A bad value inside a
file can still come back as a null: see [Known faults](#known-faults).

## Files

| File | What it holds |
| --- | --- |
| `arrow/buf.cinch` | Error type and `Buf`: bounds-checked, read-only byte ranges over `Bytes` or mapped memory |
| `arrow/view.cinch` | `View`, a slice of mapped memory: an abstract type only this module can make or cut, and its bounded loads |
| `arrow/metadata.cinch` | Arrow's FlatBuffers tables (Schema.fbs, Message.fbs, File.fbs) as cinch-flatbuffers schema values; `footer-open` and `message-open` verify a private copy of a footer or message before anything reads it |
| `arrow/mapped.cinch` | `map-file`: a file mapped read-only and private, through Linux syscalls, as a `Buf` that owns the mapping |
| `arrow/array.cinch` | Types, each type's buffer layout, arrays, value accessors, dictionaries, builders, a column sum through `buf-sum-ints`, a kernel in `arrow/buf` that checks each buffer once and reads validity a byte at a time |
| `arrow/endian.cinch` | `to-little`: an array read from a big-endian file rewritten little-endian, buffer by buffer according to its role |
| `arrow/ipc.cinch` | `ipc-read-buf: Buf -> Result ArrowError Table` (`ipc-scan-any`, a file's `ipc-scan` or a stream's `ipc-scan-stream`, then `ipc-assemble`), `ipc-read` for `Bytes`, and `ipc-write: Table -> Bytes` |
| `arrow/compress.cinch` | `ipc-read-buf-compressed`: a scan's LZ4 and Zstandard buffers decoded through the codecs library, the one module with foreign code |
| `codecs/` | The codecs library, Rust: one C-ABI function, `cinch_arrow_decompress`, over lz4_flex and ruzstd |
| `arrow/integration.cinch` | Arrow's JSON integration format read into a `Table`, and `table-diff`, the comparison Arrow's validators make |
| `malformed.cinch` | Malformed files, each refused when read for its own reason, one of them mapped |
| `read-file.cinch`, `conformance/malformed.py` | One file read by path, and such files given to cinch-arrow, arrow-rs and pyarrow side by side |
| `main.cinch` | Round trip: write, read, write again, compare bytes and values; then save `roundtrip.arrow`, map it and check it in place |
| `json-integration-test.cinch` | The driver Arrow's integration runner calls: `--mode=JSON_TO_ARROW` and `--mode=VALIDATE` |
| `conformance/run-gold.py` | Runs the driver over every gold file and stream in an arrow-testing checkout and reports pass, not covered or fail |
| `bench.cinch`, `bench/run-bench.py` | A timing probe over a mapped file, and the run that times it against pyarrow ([Speed](#speed)) |
| `compare.cinch`, `competitors/`, `bench/compare.py` | A Cinch program timing cinch-arrow against arrow-rs and pyarrow, reached through the `crates` and `pypi` routes and through `competitors/`' hand-written C ABI ([Speed](#speed)) |
| `cinch-arrow.cinch` | cinch-arrow as a library other languages call: `sum`, exported as `cmp_cinch_arrow_sum` |
| `Cargo.toml` | cinch-arrow as a Rust crate, the `rust` route: configuration only, naming the driver's build script and crate root |
| `package.toml`, `docs/package-readme.md` | cinch-arrow as a Cinch package (its version, licence and its one dependency, cinch-flatbuffers, pinned to a release's commit) and what PyPI and crates.io show for it; `cinch-project --make-pypi --make-cargo` reads both (cinch-bindings' project/README.md, "Publishing to PyPI and crates.io") |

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
- **Every read is checked for its place, not its value.** Each byte the reader loads carries a proved bound, and a read
  outside its buffer returns `Err` (`proofs` in `port.json` states what is proved and what
  is trusted; the column kernels below load by address after one check). A length from the
  file is multiplied exactly, so one whose size passes 2^63 is too long rather than small. A
  reader also refuses any buffer too short for its array's length, offsets that fall
  or overrun, a view outside its data buffer, a list view or union slot outside its
  child, run ends that do not rise or do not cover the array, and a dictionary index
  outside its dictionary, so a file malformed in one of these ways fails at read time. Two things
  are not checked: that text is UTF-8, and that a stated null count agrees with the validity
  bits ([Known faults](#known-faults)). A batch's row count must be each of its columns' length, and a compressed
  buffer's stated length at most what its codec can expand to. `malformed.cinch` holds a file
  for each, and `conformance/malformed.py` changes one stated size at a time in others. Accessors test an index or range
  again where they use it, since a mapped file can change after it was read.
- **FlatBuffers through cinch-flatbuffers, verified before use.** IPC metadata is read
  and written with [cinch-flatbuffers](https://github.com/pehr-net/cinch-flatbuffers),
  a general FlatBuffers runtime and the one dependency, declared in `package.toml` under
  `[dependencies]` at a release's commit, which the maintainers' tooling ships (its README, "Depending on
  another port"). Arrow's tables are
  schema values in `arrow/metadata`, so no code is generated from Arrow's `.fbs` files.
  Every footer, schema and message header is verified against its schema before a field
  is read, at the Rust verifier's limits, as arrow-rs does with its `VerifierOptions`; a
  refusal is `Err (Malformed ...)` naming the piece and the verifier's reason. The builder
  writes the layout the reference builders write (each field its own width, defaults left
  out, identical vtables shared), adding fields in arrow-rs's order.
- **Metadata is verified on a private copy.** Each footer and message header is copied
  into a `Bytes` of its own, verified there and read from there. A mapped file can be
  changed by whatever else holds it open, so bytes verified in place could differ by the
  time they are read; a copy cannot. Metadata is a few hundred bytes a message, and the
  bodies, which hold the data, stay views into the file.
- **Written bytes changed once, when the metadata moved to cinch-flatbuffers.** Until
  then the builder gave every field an 8-byte slot, wrote each vtable at full width and
  shared none, a layout cinch-flatbuffers does not reproduce. Files now carry the layout
  every reference builder writes; the data in them is the same. Files written before
  still read: `run-gold.py --writer` has the earlier driver write each case and this one
  read it back.
- **Views, not copies.** A `Buf` is a slice of `Bytes` or of mapped memory, and slicing
  shares storage, so each array's buffers point into the file. Only a `String` copies
  (`arr-utf8`); `arr-utf8-raw` returns the bytes as a view.
- **Mapped memory through three trusted loads.** Cinch's mmap call returns an address
  that no `Bytes` can wrap, so `arrow/view` reads mapped memory with three `unsafe` inline
  LLVM prims (a byte, a 32-bit and a 64-bit little-endian load). They check nothing;
  the reader reaches them through `mapped-*`, which take the slice's bound as a
  precondition, and the column kernels check the whole range first. The compiler records each as a
  trust assumption in the build manifest, and `cinch verify-prims --audit-unsafe` audits
  them. The standard library's own `raw-load-*` prims do the same loads but carry the
  `[MVar]` effect, because they serve shared memory that changes; a private read-only
  mapping does not change while it is mapped, so these are pure and the reader stays
  free of effects.
- **A mapped slice cannot be made up.** `arrow/view` exports the type `View` without its
  constructor, so every slice's address and length come from what the kernel mapped or from
  a cut proved inside another slice, and a read tests only its own position. The programs in
  `proofs/hidden` try to forge one from outside: each is refused, and builds once the one rule it breaks is
  lifted (`run.py hidden`).
- **The mapping lives as long as its views.** A `View` holds the mapping in a
  `Managed` handle (Cinch's reference-counted finalizer), and every slice, array and
  table read from it shares the handle, as Arrow C++'s buffers hold their parent. The
  last one dropped unmaps the file. A slice's address is used only inside
  `with-managed`, which keeps the handle alive across each load.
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
  row, so it cannot call the standard library's `[IO]` `linux/munmap`. `arrow/mapped`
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
- **Every read is below the count it is given.** `int-slot-at`, `float-bits-at`,
  `bool-slot-at`, `str-start-at` and the rest take the view's count as `n` and
  `(0 <= i, i < n)` as preconditions, discharged by an `if` at the call; a read without one
  is refused at compile time. Positions are `I64`, so the proof costs no `Nat` arithmetic.
  That `n`, the kind and the width are the same view's as the address is by reading, not
  proved: upstream Cinch does not take a precondition over the view itself. So these reads
  stay in arrow/buf, with the loops that use them (`sum-int-view`). Other
  modules read a view through checked readers, `int-slot-of`, `float-slot-of`,
  `bool-slot-of`, `str-slot-of` and `str-byte-of`, each `None` out of range or null.
- **A read at a chosen width is proved to be at the view's width.** `int-slot-kind-at`
  takes `kd == kind`, `kind` being the view's, since a wider kind would read past the buffer the view
  checked; a loop that carries the kind takes the same precondition, and the branch that
  picks the literal discharges it. The int8 branch passing the int64 kind is refused.
- **A string's bytes are proved inside the data, not inside the string.** Offsets are
  the file's data, so `str-byte-at` takes `j < n`, `n` being the data's length: a malformed offset
  reads the wrong bytes of the buffer, never outside it.

What is trusted, and checked by review and by gold: each `with-*-slots` constructor in
arrow/buf, which checks once that the buffers hold the slots the view claims, and each
accessor's one-line body, a load the precondition keeps inside them. Each kind has its
own view type, so a float cannot be read through an int8 view's narrower bounds. Gold's
SUMS mode reads every top-level array of every gold file through its view and through
the checked accessors and requires them to agree slot by slot; a view broken on purpose
(a float width, a bitmap, a string end, an offset width) fails 3 to 11 files.

## Where Cinch runs

Cinch runs only on the two VMs that the maintainers' tooling builds, cincha and chatg, never on the
workstation; the maintainers' README, "Where Cinch runs", gives the rules and the deploy.
`port.json` names the files that go there, with cinch-bindings' `project/`, `routes/` and its
embed and publish benches laid over them, and the steps, each a script in `steps/` that the
porting driver, `run.py`, runs in a sandbox there:

```bash
run.py --list            # the steps
run.py fetch             # arrow-testing at its pin and every lockfile's crates, once, for offline builds
run.py codecs            # codecs/' tests and release build
run.py check             # cinch check on every module, on the Rust seed: a second opinion
run.py malformed         # malformed files, each refused for its reason
run.py hidden            # programs that forge a slice of mapped memory, each refused
run.py malformed-compare # those and more, beside arrow-rs and pyarrow
run.py prove             # the claims in port.json: checks built, false programs refused
run.py test              # the round trip
run.py gold              # the gold files through the integration driver
run.py gold -- --arrow-rs --writer PATH   # the same, judged by arrow-rs too,
                         # and the files an earlier driver at PATH writes read back
run.py bench             # the timing run against pyarrow (a timing step)
run.py compare           # Speed: the record into bench/results/ (a timing step)
run.py embed             # Rust and Python calling cinch-arrow (a timing step)
run.py package           # the PyPI project and the crate, installed and called
run.py --sh '"$CINCH" check arrow/ipc.cinch'   # any command, in the shipped tree
```

Every step but `check` builds with Stage 3, Cinch's own compiler. cinch-arrow's own modules
build on it at Cinch `dd48b4847` with no patches. `check` asks the Rust seed for a second
opinion; today it refuses `buf-slice`'s and `view-cut`'s proofs (friction item 119), which Stage 3 accepts.
cinch-flatbuffers 0.1.1, the release pinned here, needs two of the series' patches:
- 0013, so a wrapping step reads as exact in range: the bound of its `u32` load;
- 0002, for its reader, whose proof names the builder's `abs-of`, a unit the library object
  already provides.

A timing step's record is directional (Preliminary) unless it runs inside a timing window,
when it may be reviewed. The compiler table in "Speed" is made by the maintainers' tooling,
which builds `bench.cinch` with each compiler and reads `bench/compilers.py`, as is the
lockfile of `codecs/Cargo.toml` after it changes.

- **cargo refuses here.** `.cargo/config.toml` points it at a package source that does not
  exist, so `cargo build` in this repository stops before downloading anything; the VM is sent
  the source without it. It works from inside the repository only: never run
  `cargo --manifest-path` from another directory.
- **A file reaches the VM only when `port.json` names it**, so a new file stays on the
  workstation until it is listed there.


## What compiling and running settled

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
  to itself. Loops over a byte range count down a `Nat`. Friction item 12 (the series' friction.md) gives the
  rules this took.
- **Optimised builds give wrong answers for top-level heap constants.** At
  `--opt-level` 1 or more, the second read of a top-level `String` or `Bytes` constant
  sees a different value (seed friction item 18, friction-rust-seed.md). The library makes such values per use, by
  a function of `Unit`, and passes the gold suite at levels 0 and 2.

What holds for Cinch on the VMs in general, Node included, is in the maintainers' README,
"Where Cinch runs".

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
the gold one. With `--arrow-rs` arrow-rs reads our file too, verifying its FlatBuffers,
and must find it equal to the gold file; it then writes the same data itself, and each
piece of metadata is compared byte for byte with ours (`conformance/arrow-rs`). With
`--writer` another build of the driver writes each case as well and this one reads it.

```bash
run.py gold
```

That step builds the codecs and the driver on the VM, then run `run-gold.py` there
against arrow-testing at its pin. The VM has Ubuntu's `python3-pyarrow` (23.0.1, Arrow C++),
so every case also has Arrow C++ read the file our writer made and the gold file, and
requires the two tables to be equal. All 91 pass that too. pyarrow's `Table.equals`
leaves out schema and field metadata by default.

arrow-rs (60.2.0, `conformance/arrow-rs`, built on the VM) reads all 91 of our files,
verifying their FlatBuffers, and finds each equal to its gold file wherever it can read
that gold file (this build reads neither big-endian nor compressed ones, so there pyarrow's
judgement stands alone). Written by arrow-rs at our alignment, 8, the same data's metadata
is byte-identical to ours in 77 of 91 cases, 475 of 513 pieces (2026-12-23, cincha). The
rest differ for four reasons, each a writer's free choice: arrow-rs writes an empty timezone
string for a timestamp without a zone (datetime), orders metadata keys by a hash map
(custom_metadata, extension), and numbers and emits dictionaries its own way
(nested_dictionary, shared_dict). arrow-rs's default alignment, 64, pads every message and
buffer further. Each case written by the driver before the move to cinch-flatbuffers (main
at 3857c9a) is read back equal by today's.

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
`crates` and `pypi` routes (cinch-bindings' project/README.md, "Calling Rust and
Python"), and also through one C-ABI function per workload written by hand (an `extern "C"`
function in a competitor crate, embedding CPython through pyo3 for Python), so the routes
are timed against the shims; a Rust bench and a Python bench call the Cinch one through the
`rust` and `python` routes, as a crate and as a wheel, with the caller
supplying `main`. Each times all
three in one process on one clock and requires the same answer, so the comparison is
also a differential test. Stage 3 emits a `foreign export` as a plain C symbol, and
`cinch-project --lib shared|static` links a program with exports and no `main` into a
library, and `--route rust|python` into a crate's static library or a wheel
(cinch-bindings' project/README.md, "Library mode" and "Routes", give what it does and
the rule a caller keeps).

**The times below come from a Cinch with patches of ours that Cinch does not have yet**, unless a
column says unpatched or pinned. A program you build with Cinch's own `cinch build` may be slower:
without patch 0011 the column sums took 11 to 23 times as long. That patch reaches a program only
through our driver, `cinch-project`, never through `cinch build`, whichever compiler has it.

### The newest run

Rendered from the newest record in `bench/results/` by `uv run ../cinch-ports/portbench/render.py .` after
`run.py compare`; portbench/README.md
says what a record holds and how the intervals and tests are computed. The sections after
this one are earlier, dated runs.

<!-- portbench:begin -->
<!-- DO NOT CHANGE - Autogenerated by portbench render.py. Edit the records in bench/results/ (by a bench run) instead. -->

2026-12-23 on chatg: chatg, 12 cores (Intel(R) Core(TM) Ultra X7 358H, microcode 0x11a), a KVM guest on girdwood, kernel 7.0.0-56-generic, load 0.1, 0.2, 1.0 at the start; Cinch Stage 3 at upstream `e5cec2255` (2026-12-22), with 13 patches of ours (0001 to 0004, 0006 to 0009, 0011 to 0013, 0015, 0036); `--opt 2`, LTO thin. Milliseconds, the median of 10 launches' medians, each over 20 rounds after a warm-up; the chart shows every round and each median's 95% interval. Every implementation gave the same answer. The full report, with every run so far: [bench/report/](bench/report/README.md).

![cinch-arrow against arrow-rs: from 3.3x faster (sum/uint16) to 1.6x faster (sum/int64) (time per call, lower is faster): read and sum an Arrow IPC file, 4 columns of 7,999,992 rows, a tenth null · arrow/compare/2026-12-23T1640-chatg](bench/report/2026-12-23T1640-chatg.svg)

Each round is a faint dot and each median a large one with its 95% interval; the axis is logarithmic.

**read and sum an Arrow IPC file, 4 columns of 7,999,992 rows, a tenth null, `arrow/compare/2026-12-23T1640-chatg`: time per call in milliseconds, and Cinch's time over each other's.** Cinch is faster than arrow-rs in 4 of 4 cases; faster than pyarrow in 4 of 4 cases; faster than arrow-rs-shim in 4 of 4 cases; faster than pyarrow-shim in 4 of 4 cases. A time is the median of 10 launches' medians, each over 20 rounds; a ratio is each launch's median of its rounds paired, then the median over launches, and below 1 Cinch is faster.

| case: what it times | cinch-arrow, ms per call | arrow-rs, ms per call | Cinch / arrow-rs, time ratio, below 1 = Cinch faster | pyarrow, ms per call | Cinch / pyarrow, time ratio, below 1 = Cinch faster | arrow-rs-shim, ms per call | Cinch / arrow-rs-shim, time ratio, below 1 = Cinch faster | pyarrow-shim, ms per call | Cinch / pyarrow-shim, time ratio, below 1 = Cinch faster |
|---|---|---|---|---|---|---|---|---|---|
| sum every int64 column of the file, read in place (sum/int64) | 10.9 | 17.3 | 0.638 | 18.1 | 0.605 | 17.0 | 0.644 | 18.0 | 0.608 |
| sum every int8 column of the file, read in place (sum/int8) | 5.17 | 16.1 | 0.321 | 19.0 | 0.268 | 16.0 | 0.321 | 18.8 | 0.272 |
| sum every uint16 column of the file, read in place (sum/uint16) | 5.28 | 17.2 | 0.306 | 12.3 | 0.429 | 16.8 | 0.312 | 12.3 | 0.430 |
| sum every int32 column of the file, read in place (sum/int32) | 7.74 | 20.4 | 0.378 | 15.7 | 0.493 | 19.8 | 0.387 | 15.6 | 0.493 |

Every difference is significant at p < 0.05 (Wilcoxon's signed-rank test on the paired ratios, and the 95% interval lies beyond 1 by more than 5%, the spread between separate runs).
<!-- portbench:end -->

The Cinch side runs: the `compare` step builds `compare.cinch` on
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
other sessions), alternating with runs of the earlier kernel in the same build, two each,
arrow-rs and pyarrow through the routes:

**Sum of every column of a file, cinch-arrow's kernel against its earlier one, `arrow-speed/work`
at `79ca255`, 2026-12-22 on cincha: ms per call, the lowest and highest of the runs.**

| file | cinch-arrow, low ms | cinch-arrow, high ms | earlier kernel, low ms | earlier kernel, high ms | arrow-rs, low ms | arrow-rs, high ms | pyarrow, low ms | pyarrow, high ms |
|---|---|---|---|---|---|---|---|---|
| int64 | 10.0 | 10.8 | 12.0 | 12.1 | 10.2 | 11.1 | 13.1 | 14.2 |
| int8 | 4.6 | 4.9 | 9.9 | 10.0 | 15.6 | 16.3 | 22.2 | 23.3 |
| uint16 | 6.4 | 6.7 | 8.8 | 9.1 | 13.7 | 14.5 | 13.2 | 13.6 |
| int32 | 10.4 | 10.9 | 10.5 | 11.0 | 14.6 | 16.1 | 13.9 | 15.1 |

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
(cinch-bindings' docs/cross-language.md): the `embed` step builds `cinch-arrow.cinch`
at `--opt 2` as a wheel and installs it into a venv, and builds the Rust bench
(`bench/embed-rust`) with cargo against the cinch-arrow crate, whose build script builds the
static library; then it runs the Rust bench and the Python bench (`bench/embed-python.py`).
A Rust caller writes `cinch_arrow::sum(path)` and a Python one `cinch_arrow.sum(path)`, with
nothing typed by hand. Each times cinch-arrow against its own library in its own process, on
its monotonic clock, with the same files, rounds and warm-up as above, and every caller must
get the same sum (main `e5cec2255` patched, 2026-12-22, cincha shared with another session's
builds, load 3 to 4 on 8 cores):

**Sum of every column of a file, called from Rust and from Python, main `e5cec2255` patched,
2026-12-22 on cincha: ms per call, and cinch-arrow's time over the library's in the same
process.**

| file | from Rust: cinch-arrow, ms per call | from Rust: arrow-rs, ms per call | Cinch / arrow-rs, time ratio, below 1 = Cinch faster | from Python: cinch-arrow, ms per call | from Python: pyarrow, ms per call | Cinch / pyarrow, time ratio, below 1 = Cinch faster |
|---|---|---|---|---|---|---|
| int64 | 11.7 | 10.3 | 1.14 | 12.5 | 13.5 | 0.93 |
| int8 | 9.6 | 14.7 | 0.65 | 9.9 | 21.2 | 0.47 |
| uint16 | 8.6 | 14.0 | 0.61 | 8.7 | 12.5 | 0.70 |
| int32 | 10.4 | 14.8 | 0.70 | 10.6 | 13.7 | 0.77 |

The absolute times are about 10% above the Cinch-side table's, as are arrow-rs's and
pyarrow's in the same runs, which is the shared VM; the ratios match it, and a Cinch-side
run straight after (`compare --patched`) gave arrow-rs 0.90, 1.57, 1.56 and 1.45 times
cinch-arrow. So the library boundary costs nothing measurable on a 10 ms call, and neither
does the copy of the standard library object a library links without tail-call twins
(cinch-bindings' project/README.md, "Library mode"). All agree on every sum.

With the kernel of `arrow-speed/work` (cincha, load about 2; one run):

**Sum of every column of a file, called from Rust and from Python, `arrow-speed/work` at
`79ca255`, 2026-12-22 on cincha: ms per call, and cinch-arrow's time over the library's in the
same process.**

| file | from Rust: cinch-arrow, ms per call | from Rust: arrow-rs, ms per call | Cinch / arrow-rs, time ratio, below 1 = Cinch faster | from Python: cinch-arrow, ms per call | from Python: pyarrow, ms per call | Cinch / pyarrow, time ratio, below 1 = Cinch faster |
|---|---|---|---|---|---|---|
| int64 | 10.5 | 12.4 | 0.85 | 11.9 | 16.8 | 0.70 |
| int8 | 5.0 | 16.9 | 0.30 | 5.2 | 23.0 | 0.23 |
| uint16 | 6.5 | 15.2 | 0.43 | 7.0 | 14.0 | 0.50 |
| int32 | 10.7 | 16.2 | 0.66 | 10.8 | 14.5 | 0.75 |

Called from Rust, cinch-arrow is now ahead of arrow-rs on int64 too; all agree on every sum.

Users install Stage 3, the compiler written in Cinch. The tables below build the same
`bench.cinch` with five compilers at upstream `e5cec2255` (2026-12-22) and time each beside
pyarrow in one run on chatg, the implementations interleaved round by round:

- the Rust seed, unpatched (seed, pinned);
- the Rust seed with cinch-arrow's parked seed series, 0003, 0004, 0006 and 0007 (seed, patched);
- Stage 3, unpatched (Stage 3, pinned);
- Stage 3 with only the two patches Arrow needs to build and pass its gold files, 0003 and
  0009 (Stage 3, needed only; the series' README, "The least of the series
  that runs Arrow");
- Stage 3 with the whole series (Stage 3, patched).

Stage 3 builds through `cinch-project` at `--opt 2`, which imports the library's scalars and
links the program's modules with ThinLTO; the seed builds with `cinch build --opt-level 2`.
In the maintainers' tooling, `python3 infra/stage3.py compilers --variant needed='Stage 3, needed only'
--stage3-lane main --stack girdwood` makes the first table, and `compilers --speed --variant
no0011='Stage 3, without 0011' --variant no0012='Stage 3, without 0012'` the second.
[docs/stage3-evaluation.md](docs/stage3-evaluation.md) is the full evaluation.

Reconnaissance: nothing is chosen on these numbers. They say where a Cinch reader's time
goes on one machine (chatg, a VM) and one shape of data, against Arrow's own C++ through
pyarrow. pyarrow writes 4 int64 columns of 7,999,992 rows in 8 batches of 999,999 (each
ending in a partial validity word), every tenth slot null, 248 MiB uncompressed; each side
maps it, reads it in place and adds up every column, and the sums must agree. The same sum
then runs over files of the same shape in int8, uint16 and int32, the kernel's narrower
paths. Each sample is a fresh process with the page cache warm. A Cinch time is the
process's wall time less that compiler's median start-up; pyarrow's is timed inside its
process, after its imports. Both runs passed the quiet check (other work at 0.04 CPU or
less, no steal), but each sample is one launch and carries no per-call CPU time, so the
figures stay Preliminary, and no difference under 5% is called. The cases:

- `sum`: `column-sum`, the kernel, nulls masked;
- `slots`: `column-sum-slots`, slot by slot through `arr-int`;
- `reader`: `column-sum-reader`, slot by slot through `with-int-array`;
- `values`: the values buffers, one `rd-i64` each;
- `bulk`: the values buffers, `buf-sum-i64`;
- `start-up`: the program starting and exiting without opening the file, taken off the others.

<!-- portbench:begin compilers -->
<!-- DO NOT CHANGE - Autogenerated by portbench render.py. Edit the records in bench/results/ (by a bench run) instead. -->

**Preliminary.** These figures are the wall-clock time of one call on a shared VM (chatg, load 1.5, 2.1, 1.6 at the start of the run; clock: time.perf_counter_ns around each process (Cinch, less its start-up); pyarrow inside its process), and have not been reviewed for integrity.

2026-12-23 on chatg: chatg, 12 cores (Intel(R) Core(TM) Ultra X7 358H, microcode 0x11a), a KVM guest on girdwood, kernel 7.0.0-56-generic, load 1.5, 2.1, 1.6 at the start; each Cinch implementation's own compiler, listed below; `--opt 2`. Median of 20 rounds after a warm-up, milliseconds; the chart shows every round and each median's 95% interval. Every implementation gave the same answer. The full report, with every run so far: [bench/report/](bench/report/README.md).

![cinch-arrow against pyarrow: from 3.3x faster (sum/int8) to 1.5x faster (sum/int64) (time per call, lower is faster): read and sum an Arrow IPC file of 4 columns, 7,999,992 rows, built by each compiler · arrow/compilers/2026-12-23T1718-chatg · Preliminary: not reviewed for integrity](bench/report/2026-12-23T1718-chatg.svg)

Each round is a faint dot and each median a large one with its 95% interval; the axis is logarithmic.

**read and sum an Arrow IPC file of 4 columns, 7,999,992 rows, built by each compiler, `arrow/compilers/2026-12-23T1718-chatg`: time per call in milliseconds, and "Stage 3, patched"'s time over each other's.** "Stage 3, patched" is faster than "seed, pinned" in 6 of 9 cases and slower in 2; faster than "seed, patched" in 3 of 9 cases and slower in 3; faster than "Stage 3, needed only" in 6 of 9 cases; faster than pyarrow in 4 of 4 cases. A time is the median of the rounds; a ratio is the median of the rounds paired, and below 1 "Stage 3, patched" is faster.

| case: what it times | "seed, pinned", ms per call | "Stage 3, patched" / "seed, pinned", time ratio, below 1 = "Stage 3, patched" faster | "seed, patched", ms per call | "Stage 3, patched" / "seed, patched", time ratio, below 1 = "Stage 3, patched" faster | "Stage 3, pinned", ms per call | "Stage 3, needed only", ms per call | "Stage 3, patched" / "Stage 3, needed only", time ratio, below 1 = "Stage 3, patched" faster | "Stage 3, patched", ms per call | pyarrow, ms per call | "Stage 3, patched" / pyarrow, time ratio, below 1 = "Stage 3, patched" faster |
|---|---|---|---|---|---|---|---|---|---|---|
| start the program and return at once, the start-up every case also pays (start-up/int64) | 1.40 | ≈ 0.774 | 1.30 | ≈ 0.899 | does not build | 1.09 | ≈ 1.03 | 1.15 |  |  |
| sum every int64 column with the bulk kernel, nulls as zero (sum/int64) | 221 | 0.0516 | 10.9 | ≈ 1.04 | does not build | 189 | 0.0592 | 11.3 | 17.3 | 0.653 |
| sum every int64 column slot by slot (slots/int64) | 3176 | 1.54 | 2349 | 2.08 | does not build | 4992 | ≈ 0.981 | 4898 |  |  |
| sum every int64 column slot by slot, through a reader entered once per array (reader/int64) | 287 | 0.0935 | 23.7 | ≈ 1.14 | does not build | 139 | 0.193 | 26.8 |  |  |
| sum every int64 values buffer, one checked read per value (values/int64) | 1275 | 1.23 | 870 | 1.82 | does not build | 1614 | ≈ 0.974 | 1570 |  |  |
| sum every int64 values buffer, one check per buffer (bulk/int64) | 123 | 0.140 | 13.7 | 1.27 | does not build | 58.0 | 0.295 | 17.4 |  |  |
| sum every int8 column with the bulk kernel, nulls as zero (sum/int8) | 70.2 | 0.0762 | 6.66 | 0.802 | does not build | 59.1 | 0.0911 | 5.44 | 18.5 | 0.300 |
| sum every uint16 column with the bulk kernel, nulls as zero (sum/uint16) | 139 | 0.0421 | 11.0 | 0.538 | does not build | 118 | 0.0502 | 5.92 | 12.3 | 0.486 |
| sum every int32 column with the bulk kernel, nulls as zero (sum/int32) | 220 | 0.0369 | 10.7 | 0.754 | does not build | 189 | 0.0437 | 8.25 | 15.4 | 0.532 |

Every difference is significant at p < 0.001 (Wilcoxon's signed-rank test on the paired ratios, and the 95% interval lies beyond 1 by more than 5%, the spread between separate runs) except those marked ≈.

- seed, pinned: Cinch Rust seed at upstream `e5cec2255` (2026-12-22), unpatched; opt level 2
- seed, patched: Cinch Rust seed at upstream `e5cec2255` (2026-12-22), with 4 patches of ours (0003 to 0004, 0006 to 0007); opt level 2
- Stage 3, pinned: Cinch Stage 3 at upstream `e5cec2255` (2026-12-22), unpatched; opt level 2, lto thin
- Stage 3, needed only: Cinch Stage 3 at upstream `e5cec2255` (2026-12-22), with 2 patches of ours (0003, 0009); opt level 2, lto thin
- Stage 3, patched: Cinch Stage 3 at upstream `e5cec2255` (2026-12-22), with 13 patches of ours (0001 to 0004, 0006 to 0009, 0011 to 0013, 0015, 0036); opt level 2, lto thin

- Stage 3, pinned does not build: bootstrap.check:480:47: type mismatch: expected Int, found I64 bootstrap.check:480:43: ill-sorted proof predicate bootstrap.check:480:100: ill-formed function proof contract bootstrap.check:480:88: ill-formed contracted dependent function bootstrap.check:480:68: ill-formed contracted dependent function

Appendix: the patches each column was built with.

**seed, patched**: Cinch Rust seed at upstream `e5cec2255531d9e3b21e5fb053213d3e2272aa79` (2026-12-22), 4 patches:

- 0003: 0003-codegen-an-unknown-callee-is-the-worst-case.patch
- 0004: 0004-lambda-set-a-closure-created-where-the-web-scan-cannot-see-is-not-lowered.patch
- 0006: 0006-driver-an-optimised-build-lowers-the-base-units-it-reaches.patch
- 0007: 0007-simplify-a-decision-on-an-if-s-constructor-becomes-the-if.patch

**Stage 3, needed only**: Cinch Stage 3 at upstream `e5cec2255531d9e3b21e5fb053213d3e2272aa79` (2026-12-22), 2 patches:

- 0003: 0003-precondition-calls-a-quantified-function.patch
- 0009: 0009-guard-reads-a-call-as-the-precondition-does.patch

**Stage 3, patched**: Cinch Stage 3 at upstream `e5cec2255531d9e3b21e5fb053213d3e2272aa79` (2026-12-22), 13 patches:

- 0001: 0001-name-the-colliding-unit.patch
- 0002: 0002-roots-are-own-definitions.patch
- 0003: 0003-precondition-calls-a-quantified-function.patch
- 0004: 0004-name-reserved-keywords.patch
- 0006: 0006-target-alone-is-a-name.patch
- 0007: 0007-refusal-names-its-file.patch
- 0008: 0008-crate-diagnostics-name-the-module-file.patch
- 0009: 0009-guard-reads-a-call-as-the-precondition-does.patch
- 0011: 0011-a-program-can-import-the-provider-scalars.patch
- 0012: 0012-nat-from-i64-word-takes-the-fast-path.patch
- 0013: 0013-wrapping-step-reads-as-exact-in-range.patch
- 0015: 0015-a-linear-value-is-unique-only-when-proved.patch
- 0036: 0036-a-library-enables-reclamation-when-loaded.patch
<!-- portbench:end compilers -->

Each patch of the speed set, timed by leaving it out of the whole series:

<!-- portbench:begin speed-patches -->
<!-- DO NOT CHANGE - Autogenerated by portbench render.py. Edit the records in bench/results/ (by a bench run) instead. -->

**Preliminary.** These figures are the wall-clock time of one call on a shared VM (chatg, load 0.8, 1.2, 1.3 at the start of the run; clock: time.perf_counter_ns around each process (Cinch, less its start-up); pyarrow inside its process), and have not been reviewed for integrity.

2026-12-23 on chatg: chatg, 12 cores (Intel(R) Core(TM) Ultra X7 358H, microcode 0x11a), a KVM guest on girdwood, kernel 7.0.0-56-generic, load 0.8, 1.2, 1.3 at the start; each Cinch implementation's own compiler, listed below; `--opt 2`. Median of 20 rounds after a warm-up, milliseconds; the chart shows every round and each median's 95% interval. Every implementation gave the same answer. The full report, with every run so far: [bench/report/](bench/report/README.md).

![cinch-arrow against pyarrow: from 3.7x faster (sum/int8) to 1.5x faster (sum/int64) (time per call, lower is faster): read and sum an Arrow IPC file of 4 columns, 7,999,992 rows, built by Stage 3 with and without single patches · arrow/speed-patches/2026-12-23T1726-chatg · Preliminary: not reviewed for integrity](bench/report/2026-12-23T1726-chatg.svg)

Each round is a faint dot and each median a large one with its 95% interval; the axis is logarithmic.

**read and sum an Arrow IPC file of 4 columns, 7,999,992 rows, built by Stage 3 with and without single patches, `arrow/speed-patches/2026-12-23T1726-chatg`: time per call in milliseconds, and "Stage 3, patched"'s time over each other's.** "Stage 3, patched" is faster than "Stage 3, without 0011" in 6 of 9 cases; faster than "Stage 3, without 0012" in 3 of 9 cases; faster than pyarrow in 3 of 4 cases. A time is the median of the rounds; a ratio is the median of the rounds paired, and below 1 "Stage 3, patched" is faster.

| case: what it times | "Stage 3, without 0011", ms per call | "Stage 3, patched" / "Stage 3, without 0011", time ratio, below 1 = "Stage 3, patched" faster | "Stage 3, without 0012", ms per call | "Stage 3, patched" / "Stage 3, without 0012", time ratio, below 1 = "Stage 3, patched" faster | "Stage 3, patched", ms per call | pyarrow, ms per call | "Stage 3, patched" / pyarrow, time ratio, below 1 = "Stage 3, patched" faster |
|---|---|---|---|---|---|---|---|
| start the program and return at once, the start-up every case also pays (start-up/int64) | 1.16 | ≈ 1.05 | 1.16 | ≈ 0.996 | 1.23 |  |  |
| sum every int64 column with the bulk kernel, nulls as zero (sum/int64) | 187 | 0.0611 | 11.7 | ≈ 0.973 | 11.4 | 17.6 | ≈ 0.649 |
| sum every int64 column slot by slot (slots/int64) | 4971 | ≈ 0.981 | 4902 | ≈ 0.998 | 4907 |  |  |
| sum every int64 column slot by slot, through a reader entered once per array (reader/int64) | 135 | 0.201 | 27.1 | ≈ 0.992 | 26.9 |  |  |
| sum every int64 values buffer, one checked read per value (values/int64) | 1638 | ≈ 0.960 | 1589 | ≈ 0.989 | 1572 |  |  |
| sum every int64 values buffer, one check per buffer (bulk/int64) | 61.6 | 0.286 | 16.8 | ≈ 1.03 | 17.5 |  |  |
| sum every int8 column with the bulk kernel, nulls as zero (sum/int8) | 57.8 | 0.0849 | 5.76 | 0.848 | 4.86 | 18.4 | 0.268 |
| sum every uint16 column with the bulk kernel, nulls as zero (sum/uint16) | 119 | 0.0452 | 6.92 | 0.792 | 5.46 | 12.4 | 0.443 |
| sum every int32 column with the bulk kernel, nulls as zero (sum/int32) | 191 | 0.0403 | 8.78 | 0.882 | 7.75 | 15.5 | 0.501 |

Every difference is significant at p < 0.05 (Wilcoxon's signed-rank test on the paired ratios, and the 95% interval lies beyond 1 by more than 5%, the spread between separate runs) except those marked ≈.

- Stage 3, without 0011: Cinch Stage 3 at upstream `e5cec2255` (2026-12-22), with 12 patches of ours (0001 to 0004, 0006 to 0009, 0012 to 0013, 0015, 0036); opt level 2, lto thin
- Stage 3, without 0012: Cinch Stage 3 at upstream `e5cec2255` (2026-12-22), with 12 patches of ours (0001 to 0004, 0006 to 0009, 0011, 0013, 0015, 0036); opt level 2, lto thin
- Stage 3, patched: Cinch Stage 3 at upstream `e5cec2255` (2026-12-22), with 13 patches of ours (0001 to 0004, 0006 to 0009, 0011 to 0013, 0015, 0036); opt level 2, lto thin

Appendix: the patches each column was built with.

**Stage 3, without 0011**: Cinch Stage 3 at upstream `e5cec2255531d9e3b21e5fb053213d3e2272aa79` (2026-12-22), 12 patches:

- 0001: 0001-name-the-colliding-unit.patch
- 0002: 0002-roots-are-own-definitions.patch
- 0003: 0003-precondition-calls-a-quantified-function.patch
- 0004: 0004-name-reserved-keywords.patch
- 0006: 0006-target-alone-is-a-name.patch
- 0007: 0007-refusal-names-its-file.patch
- 0008: 0008-crate-diagnostics-name-the-module-file.patch
- 0009: 0009-guard-reads-a-call-as-the-precondition-does.patch
- 0012: 0012-nat-from-i64-word-takes-the-fast-path.patch
- 0013: 0013-wrapping-step-reads-as-exact-in-range.patch
- 0015: 0015-a-linear-value-is-unique-only-when-proved.patch
- 0036: 0036-a-library-enables-reclamation-when-loaded.patch

**Stage 3, without 0012**: Cinch Stage 3 at upstream `e5cec2255531d9e3b21e5fb053213d3e2272aa79` (2026-12-22), 12 patches:

- 0001: 0001-name-the-colliding-unit.patch
- 0002: 0002-roots-are-own-definitions.patch
- 0003: 0003-precondition-calls-a-quantified-function.patch
- 0004: 0004-name-reserved-keywords.patch
- 0006: 0006-target-alone-is-a-name.patch
- 0007: 0007-refusal-names-its-file.patch
- 0008: 0008-crate-diagnostics-name-the-module-file.patch
- 0009: 0009-guard-reads-a-call-as-the-precondition-does.patch
- 0011: 0011-a-program-can-import-the-provider-scalars.patch
- 0013: 0013-wrapping-step-reads-as-exact-in-range.patch
- 0015: 0015-a-linear-value-is-unique-only-when-proved.patch
- 0036: 0036-a-library-enables-reclamation-when-loaded.patch

**Stage 3, patched**: Cinch Stage 3 at upstream `e5cec2255531d9e3b21e5fb053213d3e2272aa79` (2026-12-22), 13 patches:

- 0001: 0001-name-the-colliding-unit.patch
- 0002: 0002-roots-are-own-definitions.patch
- 0003: 0003-precondition-calls-a-quantified-function.patch
- 0004: 0004-name-reserved-keywords.patch
- 0006: 0006-target-alone-is-a-name.patch
- 0007: 0007-refusal-names-its-file.patch
- 0008: 0008-crate-diagnostics-name-the-module-file.patch
- 0009: 0009-guard-reads-a-call-as-the-precondition-does.patch
- 0011: 0011-a-program-can-import-the-provider-scalars.patch
- 0012: 0012-nat-from-i64-word-takes-the-fast-path.patch
- 0013: 0013-wrapping-step-reads-as-exact-in-range.patch
- 0015: 0015-a-linear-value-is-unique-only-when-proved.patch
- 0036: 0036-a-library-enables-reclamation-when-loaded.patch
<!-- portbench:end speed-patches -->

What the tables show, and the case they make upstream for each patch set:

- **Stage 3 needs two patches to build Arrow at all.** Unpatched, it stops at
  `arrow/buf.cinch` line 480 (`int-slot-at`; the build reports it as `bootstrap.check:480`),
  friction 9. 0003 lets a precondition call a quantified function; 0009 reads a guard's call
  as the precondition does. With those two, Arrow builds and passes its gold files.
- **The needed set builds a correct but slow Arrow, and 0011 is the patch that makes it
  fast.** Stage 3 with only 0003 and 0009 sums an int64 column 17 times slower than with the
  whole series (189 against 11.3 ms), the narrow columns 11 to 23 times slower, the reader 5
  times and the bulk sum 3.3 times. Leaving 0011 alone out of the whole series gives the
  same figures as the needed set (sum/int64 187 ms, reader 135, bulk 61.6). 0011 gives each
  module the library's scalar implementations (friction 21).
- **0012 counts only on the narrow sums.** With it, int8, uint16 and int32 take 0.85, 0.79
  and 0.88 of the time they take without it; on int64 and every other case the two are
  within 5%. 0036 is in the whole series and was not timed alone.
- **With the whole series, Stage 3's kernels are faster than pyarrow's.** Summing takes
  0.65 of pyarrow's time on int64, 0.30 on int8, 0.49 on uint16 and 0.53 on int32.
- **The seed's parked series is what makes the seed fast.** Unpatched, the seed is 9 to 21
  times slower on the kernels and the reader (sum/int64 221 against 10.9 ms). Patched, it
  is within 5% of Stage 3 on sum/int64. Stage 3 is faster on the narrow sums (0.54 to 0.80
  of the seed's time) and slower on the bulk sum (1.27 times).
- **The paths that allocate per read are where Stage 3 loses.** On `slots` and `values`
  the whole series takes 2.1 and 1.8 times as long as the patched seed, and 1.5 and 1.2
  times the unpatched seed; the needed set is within 5% of the whole series there, so no
  patch of the series reaches them. On Stage 3 these paths spend about half their
  instructions freeing what they allocated, through the runtime's out-of-line release
  (`rc::release_graph`, `rc::release`, `cinch_drop_slow`; callgrind, 2026-12-21).

How the kernels and views get their speed, from the earlier runs:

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
  dictionary at run time (seed friction item 40, friction-rust-seed.md). See "Views" under Design choices.
- **The pinned compiler links the standard library as an object LLVM cannot see into**,
  so every standard-library operation stays a call (seed friction item 20, friction-rust-seed.md); patch 0006 lowers
  it with the program at `--opt-level 2`. Stage 3 has the same gap one module at a time:
  the series' `stage3/0011` gives each module the library's scalar implementations, and
  ThinLTO joins the program's own modules (friction 21 and 22).
- **Memory is the mapping.** Cinch's peak resident set is 252 MiB, the file it touched;
  pyarrow's is 301 MiB, the file and its interpreter.

## Friction log

What made getting started with Cinch less predictable than its materials promised, each with
the change to Cinch or its docs that would have saved it, is the Cinch Patch Series'
friction.md: it is about Cinch generally, and every port adds to it. Items
are cited by number from here and elsewhere.


## Licence

Copyright 2026 Pehr Anderson. Apache-2.0 ([LICENSE](LICENSE)), for the whole repository. Cinch is licensed Apache-2.0 WITH
LLVM-exception since main `65ea4eeaa` (2026-12-21), which covers the compiler, its standard
library and the `cinch-bootstrap` crate cinch-bindings' driver builds on; revisions before it
carry no licence.

## Where it lives

`origin` is the maintainers' private copy, on their own
Forgejo that is the backup. Nothing is public; a public copy waits on the copyright holder
and a cut of this README for outside readers.
