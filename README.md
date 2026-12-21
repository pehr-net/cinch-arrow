# cinch-arrow

A small Apache Arrow implementation written in [Cinch](https://github.com/iand675/cinch):
in-memory arrays in Arrow's own layout, and the Arrow IPC **file** format, read without
copying (from memory or from a mapped file) and written, and the IPC **stream** format, read. It exists to judge Cinch as a systems language on a real format, not to be
used.

**Status: written from Cinch's documentation and standard library source, then compiled and
run on the VM [Where Cinch runs](#where-cinch-runs) describes, with Cinch at commit
`19f6497a8f86` and Rust 1.100.1.** Both programs typecheck, the round trip in `main.cinch`
runs clean, mapped reads included, and the driver validates all 91 gold files and their 91
streams, built at the default level and at `--opt-level 2`. Every recursion is proved
to terminate; none is marked `#[diverges]`. Getting there
took a list of fixes the documentation did not prepare us for; [Friction log](#friction-log)
gives each, with the change to Cinch or its docs that would have saved it.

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
  compile time. Positions are `I64`, so the proof costs no `Nat` arithmetic.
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

Cinch is weeks old, has no licence, and builds from a crate graph and a JavaScript parser
generator nobody here has reviewed. So Cinch, its packages and everything they pull in exist on
one machine, the VM `cincha`, and that machine can reach nothing of ours.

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

The VM is the `alpha` stack of the deploy project in `infra/`, built on the deploy library like
honeybucket's, with its state in a backend of its own (`~/.deploy-cinch-arrow`). A deploy
allocates the VM, shuts it off from our networks, fetches the Rust toolchain, Cinch and
arrow-testing at their pins, and builds Cinch's Rust seed compiler, the `cinch` command:

```bash
# the maintainers' deploy, stack alpha
```

Then each change is tried there, without a deploy:

```bash
python3 infra/check.py                        # codecs, check, run, driver, gold, in order
python3 infra/check.py check                  # one step
python3 infra/check.py --opt-level 2          # the same, the programs built optimised
python3 infra/check.py bench                  # the timing run, about two minutes
python3 infra/check.py -- check arrow/ipc.cinch   # any cinch command, in the shipped tree
python3 infra/lock.py                         # after changing codecs/Cargo.toml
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
  sees a different value (friction item 18). The library makes such values per use, by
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

Every figure in this section was measured with the Rust seed compiler (Stage 0), patched
or pinned. Users install Stage 3, the compiler written in Cinch; its evaluation is
[docs/stage3-evaluation.md](docs/stage3-evaluation.md), and these figures stand until it
replaces them.

Reconnaissance: nothing is chosen on these numbers. They say where a Cinch reader's time
goes on one machine (the VM, 4 cores) and one shape of data, against Arrow's own C++
through pyarrow. `python3 infra/check.py bench` runs it: pyarrow writes 4 int64 columns of
7,999,992 rows in 8 batches of 999,999 (each ending in a partial validity word), every
tenth slot null, 248 MiB uncompressed; each side maps it, reads it in place and adds up
every column, and the sums must agree. It then sums files of the same shape in int8,
uint16 and int32, the kernel's narrower paths. Cinch is built at `--opt-level 2`; times are
medians of 7 runs after a warm-up, page cache warm. 2026-12-20, ns per value:

| side | what it does | pinned | patched |
| --- | --- | ---: | ---: |
| Cinch | sum, `column-sum`: the kernel, nulls masked | 7.9 | 0.3 |
| Cinch | the kernel on int8, uint16, int32 columns | 12.7, 12.1, 8.6 | 0.4, 0.4, 0.5 |
| pyarrow | the same three | 0.6, 0.4, 0.5 | 0.7, 0.4, 0.4 |
| Cinch | sum through `arr-int`, slot by slot (`column-sum-slots`) | 167 | 134 |
| Cinch | slot by slot through `with-int-array` (`column-sum-reader`) | 14.8 | 1.1 |
| Cinch | sum the values buffers, one `rd-i64` each | | 51 |
| Cinch | sum the values buffers, `buf-sum-i64` | | 0.4 |
| pyarrow | sum, `pyarrow.compute.sum` | 0.4 | 0.4 |

Patched is cinch-arrow's compiler series, 0003, 0004, 0006 and 0007
([upstream/README.md](upstream/README.md)). Opening the file costs nothing on either side.
What they show:

- **The kernel runs at Arrow C++'s speed, which is memory bandwidth.** Over a mapping,
  `buf-sum-ints` sums each validity word's 64 slots as one straight-line block of direct
  loads, which LLVM vectorises; the loop over words counts down a `Nat`, so it terminates
  by proof, and a partial last word goes slot by slot. One generic loop serves every
  width: each width calls it with a constant load kind, and the compiler makes a copy
  per width. Building for the host CPU (`--target-cpu=native`, AVX-512) changes nothing:
  the int64 sum is already reading memory as fast as it arrives. docs/performance-path.md
  has the full ladder.
- **A slot read costs about a nanosecond through a view, and the view is proved.**
  `arr-int` enters the mapping on every read (an effect handler) and builds a closure, a
  copy of the mapping record, a `Result` and an `Option` for each answer: a profile puts
  70% of its 134 ns in allocation and reference counting and 15% in the handler. A view
  enters an array's mappings once and reads plain values: 0.7 to 0.9 ns a slot, against
  pyarrow's 0.4 to 0.7. The width is chosen once per array, not per slot:
  `sum-int-view` branches on `int-slots-kind` and passes each branch's literal kind to
  the loop, the compiler makes one copy of the loop per width, and
  `int-slot-kind-at` requires the kind proved equal to the view's, which the branch
  supplies. Chosen per read it cost 1.2 ns. A width class instead is passed as a
  dictionary at run time (friction item 40). See "Views" under Design choices.
- **The pinned compiler links the standard library as an object LLVM cannot see into**,
  so every standard-library operation stays a call (friction item 20); patch 0006 lowers
  it with the program at `--opt-level 2`.
- **Memory is the mapping.** Cinch's peak resident set is 252 MiB, the file it touched;
  pyarrow's is 301 MiB, the file and its interpreter.

## Friction log

Every place where Cinch's materials led us wrong, or left us to find out by compiling,
recorded as feedback for its onboarding. The code was written from the docs alone, so
each mistake below is one the docs let a careful first reader make. Each item gives what
happened, what the docs say, and a specific change to the docs or the compiler that
would have prevented it, then what this repository does about it. Docs are at Cinch
commit `19f6497a8f86`; "reference 02" is `reference/02-lexical-structure.md`, and so on.

**Getting a compiler**

1. **The build needs Node.** We built the seed compiler from source, and its build generates the tree-sitter parser, which needs the
   tree-sitter command-line tool and Node on `PATH` (`seed/README.md` says so). For a
   team that keeps npm and Node off its machines, this is the largest hurdle.
   *Change:* commit the generated `parser.c` and build without the generator, as most
   tree-sitter grammars do; or publish built `cinch` binaries with checksums.
   *Here:* the build runs on the VM, which has Debian's `nodejs` and nothing from npm.
2. **The first link writes inside Cinch's own source tree.** `cinch build` builds
   the runtime library on first use into `seed/runtime/target`, beside the compiler's
   source. A compiler installed read-only, or run by another user, fails with
   `cinch: Read-only file system (os error 30)`, which names no path. Finding the cause
   meant reading `driver.rs`. *Change:* build the runtime under `CINCH_STORE` or the
   cache directory the base artifact already uses, or as part of `cargo build`; and
   put the path in the error. *Here:* the deploy links an empty program once, with
   that directory writable.
3. **No version to report.** `cinch --version` prints the usage and exits 2, so a
   build log cannot record which compiler ran. *Change:* `--version` printing the
   commit the binary was built from. *Here:* the commit is pinned in `infra/conf.py`.
4. **`cinch check` prints nothing on success.** Silence is also what a hung or skipped
   check looks like. *Change:* one line on success, or `--verbose`.

**Modules**

5. **A module cannot be checked on its own.** Reference 07 says a file's path relative
   to the package source root is its module name, and that imports resolve there. But
   `cinch check arrow/buf.cinch` looks for its imports beside the file
   (`arrow/arrow/buf.cinch`), so the source root is the entry file's directory and only
   a top-level program can be checked. *Change:* say that the root is the entry file's
   directory when there is no package manifest, and give the flag that sets it, if one
   exists. *Here:* `infra/check.py` checks the two programs, which import every module.

**Names and keywords**

6. **Reserved words give parse errors that never say "keyword".** We named bindings
   `meta`, `spec` and `own`, and fields `meta`. All three are in reference 02's table,
   so this was our mistake, but the errors were `expected an expression, found <-?`,
   `expected ->, found Spec` and `expected a local declaration, found Own`, each at a
   line after the real cause. *Change:* when a keyword stands where a name is
   expected, say "`own` is a reserved keyword and cannot name a binding (reference 02)".
   *Here:* renamed to `metadata`, `one-spec` and `n-own`, and `own` caught us a second
   time, in a `<-` binding (renamed `taken`).
7. **A contextual keyword at the start of a definition takes the line over, and the
   error blames the next word.** `extend signed width v = ...` failed with `expected a
   constructor name, found identifier signed`: `extend` starts a declaration header.
   Reference 02 says contextual keywords "remain valid as value names outside their
   specific syntactic headers", which a reader takes to cover defining a function named
   `extend`. *Change:* say that a contextual keyword cannot begin a top-level definition;
   or parse `extend` as a header only when a type name follows. *Here:* renamed to
   `sign-extend`.
8. **The keyword table and the lexer disagree.** Reference 02 lists `to` and `target`
   as reserved; the lexer (`seed/src/lexer.rs`) does not reserve them. The lexer reserves
   `try` and `catch`; the table omits both. *Change:* generate the table from the
   lexer, or test one against the other.
9. **A user type named `Array` gives an error about exports.** Our `data Array` failed
   with ``Array` is not a name in scope to export with (..)``. `Array` is a built-in
   opaque type (reference 20, compiler vocabulary), and nothing says a module may not
   define its own. *Change:* say so at the definition: "`Array` is a built-in type and
   cannot be redefined", and list the built-in type names in reference 04. *Here:*
   renamed to `ArrowArray`.

**Layout**

10. **An `else` at its `if`'s column inside a `do` or `case` block starts a new
    statement.** The error is `expected else, found Semicolon`, at the `if`. A reader
    coming from Haskell, where `DoAndIfThenElse` has made this legal since Haskell 2010,
    writes it that way, and none of the learn chapters show the rule. *Change:* accept
    it, as Haskell does; or say it in the layout chapter, with the error, and have the
    error suggest indenting the `then` and `else` lines. *Here:* every such continuation
    is indented one step past its `if`.

**Types, evidence and termination**

11. **A branch fact on a field is not evidence.** `if 0 <= a.len then nat-from-i64 a.len
    else 0` was refused for want of `0 <= a.len`, while the standard library writes the
    same shape on a local variable (`if 0 <= count then nat-from-i64 count`). Reference
    06 and learn chapter 13 describe branch facts without saying which expressions they
    cover. *Change:* say that a fact attaches to a variable, not a projection; or record
    facts on projections of immutable records. *Here:* a helper, `nat-of`, takes the
    value as a parameter.
12. **The termination rules are learnt by compiling.** Twenty of our functions started as
    `#[diverges]`, recursion over a type tree whose children sit in a `List`, mutual
    recursion between a field and its children, and loops over byte offsets; all twenty
    are now proved. Reference 08 says mutual recursion in logical definitions is
    rejected and reference 23 introduces `#[decreases(expr)]`, but what each accepts we
    found one error at a time:
    - The structural checker follows descent through a record's fields (`f.atype`,
      `a.children`) and a match on a recursive type, but not through a list a helper
      function returns, so a tree walk recurses on a spine type, not on `child-fields f`.
    - A `#[decreases]` measure is arithmetic over parameters: `buf-len b - at` is
      refused ("must be an integer arithmetic expression or structural parameter").
      An `I64` measure such as `n - at` is accepted when each step is
      `wrapping-add-i64` and provably exact: a literal step passes when the branch's
      guard bounds the counter strictly below another `I64` (`if i < end`; `if i <= last`
      is refused, since `last` may be the maximum), a step by a
      parameter is refused until a guard proves the addition cannot overflow ("a
      truncating step whose exactness ... is not proved"), and `+` on `I64` is "not a
      decidable arithmetic expression". A `Nat` counted down avoids all three; the
      standard library's measures all are.
    - Every recursive call in a mutually recursive group must decrease the measure, so
      a field-and-children pair with a depth that drops on one edge only is refused.
      Merging the pair into one function with a lexicographic measure,
      `#[decreases(depth, fields)]`, works.
    - Recursive calls must be saturated: `read-n n 0 (read-field (depth - 1))` is
      refused, `(\ft -> read-field (depth - 1) ft)` accepted.
    - A match on a tuple, `case (fields, cols) of`, satisfies the structural checker but
      not the `#[decreases]` verifier, which wants `case fields of`.
    *Change:* a reference section stating these five rules, and a worked rose tree in
    the form both checkers prove, with a depth measure for children reached through a
    function. *Here:* spine-typed walks, `Nat` counters and a depth limit of 64.
13. **`#[diverges]` is refused on a foreign import, though the docs use it there.**
    Reference 23 lists `#[diverges]` for a "Function or `foreign` declaration", and
    reference 15 puts it on foreign imports in four examples, two marked `cinch:run
    exit=0`, which the compiler refuses verbatim. The compiler says ``#[diverges]
    is not admitted at this position (attribute annotations specification section 1.1)``,
    with or without a doc comment before it. *Change:* admit it, or remove it from the
    table and the three examples. *Here:* the import carries no attribute.
14. **`main` with two effects needs the form one tutorial page shows.** `main: [IO r,
    Foreign Codec] Int` and `main: Unit -> [IO r, Foreign Codec] Int` are both refused
    with `main must have type Int, [IO r] Int, or Unit -> [e] Int (with at most one root
    host region r and no constraints)`, and the second reads as the third form allowed.
    `main: [Foreign Codec, IO] Int`, as learn chapter 20 writes it, is accepted.
    *Change:* list the effect-row forms `main` accepts in reference 09, with the region
    rule, and have the error show the accepted spelling.

**Standard library**

15. **`process-args` documents a call shape its type refuses.** Its doc comment in
    `packages/stdlib/effect/process.cinch` and the generated library page say "call it
    as `process-args ()`", but its type is `[IO] Result ProcessError (List String)`, a
    value. `process-args ()` fails with ``cannot apply a value of type [IO] Result
    ProcessError (List String)``. *Change:* a one-line fix to the doc comment.
16. **`string-substring-index` does not say which argument is the needle.** Its type
    is `String -> String -> Option Nat`, with no doc comment. We passed the haystack first,
    and every gold case failed because the driver could not parse its own command line.
    *Change:* name the parameters in the signature, `(needle: String) -> (text: String)
    -> ...`, which Cinch's syntax allows, or add a doc comment; a check over the
    standard library could require one for every function whose parameters share a type.

**Linking Rust**

17. **A Rust static library cannot sit beside Cinch's runtime.** Both define
    `__rust_alloc` and its three siblings, so the link fails with `multiple definition`.
    Reference 15 shows `--native-object` with C objects only. *Change:* say that Rust
    code links as a shared library (`crate-type = ["cdylib"]`), with an example; or
    build the runtime so its allocator shims do not clash. *Here:* the codecs link as
    `libcinch_arrow_codecs.so`.

**Compiler behaviour**

18. **An optimised build returns a wrong value for a top-level heap constant read
    twice.** This program exits 1 at `--opt-level` 1, 2 and 3, and 0 at level 0:

    ```
    import data/core
    import data/string

    j: String
    j = string-concat "a" "b"

    main: Int
    main = if "ab" == j && "ab" == j then 0 else 1
    ```

    One comparison is right at every level, and so is `j: Unit -> String`. In our
    reader the file magic, a `Bytes` constant, read as 6 bytes once and as a length of
    139582880356952 the second time, and the scan then crashed. Nothing in reference 01
    or 23 warns of it; the default level for `build` is 0, so a first reader meets it
    only on asking for speed. *Cause:* inferring `j`'s LLVM attributes, `classify_units`
    skips a callee the module does not define (`string-concat`, in the base artifact),
    so `j` is marked `memory(none) speculatable` and LLVM merges the two calls and frees
    the one result twice. *Change:* `upstream/compiler/0003-*`, which takes such a callee
    as the worst case; the program then exits 0 at every level. *Here:* every heap value
    is a function of `Unit`, and `infra/check.py --opt-level 2` runs the suite optimised.
19. **A second definition of a name is reported as an arity error.** Adding a helper
    named `with-table`, which already existed with another arity, gave "all equations
    of a definition must take the same number of parameters", pointing at the new
    equations as though they continued the old ones. *Change:* when equations of one
    name are separated by other definitions, report a duplicate definition and show
    both sites. *Here:* renamed to `with-vec-table`.
20. **Primitive arithmetic stays a call at `--opt-level 2`.** Reference 01 says the
    optimising levels run "inlining" in the Core simplifier, yet the summing loop in
    `arrow/buf` calls `prim/machine.wrapping-add-i64`, `wrapping-u64-to-i64` and
    `data/machine.Ord_I64.<=` out of line for every value (seen in `objdump -d` of the
    built program), so the loop runs at 5 ns a value where C++ runs at 0.5. *Cause:*
    the standard library is a prebuilt base artifact, and its prims reach the program
    as `declare`s; an object build copies them, an executable did not. Instance
    methods such as `Ord_I64.<` are carried as unfoldings, read only under
    `--interface-optimisations`. Functions that wrap one prim, and functions returning a
    boxed value, stay calls even then. *Change:* `upstream/compiler/0006-*`: an optimised
    build lowers the standard-library units it reaches instead of linking the prebuilt
    object, as `CINCH_BASE_ARTIFACT=0` already does, and every one of those calls inlines.
    Say in reference 01 what is inlined across modules. *Here:* [docs/performance-path.md](docs/performance-path.md)
    has the measurements and the path.
21. **`--interface-optimisations` breaks a program that passes a function as a value.**
    Built with the stored standard library's `interfaces.cpk`, the bench's `sum` mode
    stopped with "compiler bug: reference count operation on a freed or corrupt block"
    (exit 71) and `slots` segfaulted, with the pinned compiler too; a direct call of the
    same kernel ran. *Cause:* closure-set lowering (`lambda_set.rs`, `specialize_webs`)
    scans only bodies the analyzer counts as local, and a specialised clone of an imported
    unfolding keeps its origin's module name, so it is counted external; the rewrite still
    visits it, and lowered a closure it passed to itself into an integer tag while its call
    of that closure was left alone. Found by tracing the clone after each simplifier pass,
    then each phase of `devirtualize`. *Change:* `upstream/compiler/0004-*`, which keeps
    every closure such a body creates out of lowering; all modes then agree and the gold
    suite passes. *Here:* the flag stays off in `infra/check.py`; the patched compiler is
    opt-in through `--patched`.
22. **A keyword used as a parameter name is reported as a missing `=`.** In
    cinch-flatbuffers, `create-byte-string b0 data =` gave "expected `=`, found Data":
    `data` is a keyword (reference 02 lists it), but the message names a token kind, not
    the word, and not that it is reserved. *Change:* "`data` is a keyword and cannot name
    a parameter". *Here:* renamed to `content`.
23. **`+` on `I64` reports a missing instance.** `wrapping-add-i64 i 1` is the spelling;
    `i + 1` gives "no instance for Add I64". Reference 05 says fixed-width integers have
    no `+`, but the message does not lead there. *Change:* for a machine integer, name the
    three families (`checked-add-i64`, `wrapping-add-i64`, `saturating-add-i64`) in the
    error. *Here:* `wrapping-add-i64` throughout.
24. **A `case` as a `let` binding's value must indent its alternatives past the binding.**
    `let (b3, final) = case ... of` with its alternatives two columns in gave "layout
    block must indent farther than its enclosing block at column 15": the column is the
    binding's pattern, which the message does not say. *Change:* name the token the
    enclosing block starts at. *Here:* such a `case` moves into a helper function, which
    also reads better.
25. **A type of your own named `Task` is linear.** cinch-flatbuffers' verifier declared
    `data Task` for its work list, and `step-of: List Task -> ...` was refused: "parameter
    of linear (%1) type `List Task` must be annotated `%1`". *Cause:* the checker decides
    linearity by the type's bare name (`seed/src/check.rs`, `name == "Task"`, and
    `types.rs` `mentions_task`), not by the standard library's `Task` it means, so any
    module's `Task` is caught. *Change:* compare the resolved name, the standard library's
    `Task` alone. *Here:* renamed to `Job`.
26. **`%` is refused inside a proof over naturals.** Reference 08 says `omega` closes
    linear integer arithmetic, and remainder by a constant is within it, but
    `proof (used: Nat) -> (used + (4 - used % 4) % 4) % 4 == 0 = by omega` fails before the
    tactic runs: "index function `algebra/arithmetic.%`: index literal needs a numeric
    carrier, got { r: Nat | NonZero r }". The literal divisor is given its refined type,
    which the proof's index language does not accept. *Alternatives:* state the rule over
    machine words with bit operations and `by bv_decide` (proved: `pad4 used =
    bit-and-u32 (wrapping-sub-u32 0 used) 3` aligns and is below 4), or introduce the
    quotient as a hypothesis (`u == 4 * q + r`, `r < 4`). *Change:* give a literal in an
    index position its plain carrier, or say in reference 08 which operators a proof
    accepts.
27. **`bv_decide` refuses an equation whose sides come from different widths.** Proving our
    reader's sign extension, `sign-extend 16 (u16-to-i64 (wrapping-i16-to-u16 x)) ==
    i16-to-i64 x` for `x: I16`, fails with "source byte proof could not be attached: source
    proof equality compares different actual carriers", though both sides are `I64`.
    Upstream's own `bv_decide` tests compare same-width round trips only. *Here:* open;
    the decision it affects is whether the readers' widening can be proved rather than
    tested.
28. **Whether an imported module's `bv_decide` proof checks depends on the rest of the
    program.** cinch-flatbuffers' reader proves `low-byte (join16 lo hi) == lo` by
    `bv_decide`, where `join16` calls `wrapping-u8-to-u16`. Its test suite builds and runs,
    but an entry of three lines that only imports the reader fails: "source byte proof could
    not be attached ... unresolved global value `data/machine.wrapping-u8-to-u16` in Core
    TV". Of eleven imports tried beside the reader, only the test module `tests/verify`
    makes it pass. *Cause:* not found; the proof's checked body seems to need the conversion
    to be instantiated by some other use in the program. *Alternative:* import a module that
    uses it. *Change:* resolve a proof's globals from the module that states it.
29. **`Nat` arithmetic compiles to calls, so proofs over positions cost speed.** Multi-byte
    bounds can be proved only over `Nat` (item 30), and every `Nat` `+`, `==` and `<=` is a
    call to its type-class method (`data/nat.Add_Nat.+`, `Ord_Nat.<=.app` through a
    dictionary): 20 to 25% of cinch-flatbuffers' reader under perf, linked from the
    prebuilt standard-library object (item 20). A reader on `Nat` positions with
    plain return values took 1.27 s for a workload the `I64` reader runs in 0.93 s (0.53 s
    with the patched compiler). A `Result` from every read costs more again: its heap
    allocation and release were 36% of a 1.57 s run. The calls go once the standard library is lowered with the
    program (`upstream/compiler/0006-*`): with 0003, 0004 and 0006, cinch-flatbuffers'
    bench runs the `Nat` reader in 0.16 s and the `I64` one in 0.07 s (its bounds
    written as `if`, item 35). Neither allocates or calls the runtime. What remains is
    `Nat`'s tagged representation: every value is tagged (`lea 1(,x,2)`), tag-tested
    (`test $1`) and untagged (`shr $1`) around each operation, a buffer's length included,
    and the values cross function boundaries where their ranges are lost.
    `#[inline(always)]` on the small readers and `--case-of-case` change nothing. A
    compiler that kept a `Nat` known to be small (from `u32-to-nat`, a length, a sum of
    two such) as a plain machine word would close the gap; that is a representation
    change, not a flag. *Here:* the reader stays on `I64` positions, which are proved in bounds
    just as well (item 30: every load is guarded by the branch that discharges it), and
    moves to `Nat` once exact positions cost nothing; a `Result` per read stays out of hot
    paths whatever the compiler does.
30. **How to bound an `I64` position for a multi-byte load is not written down, and the
    obvious forms fail.** `bytes-load-le32-at` demands `0 <= i, i + 4 <= bytes-len-i64 b`.
    Branch facts in `I64` (`i <= wrapping-sub-i64 (bytes-len-i64 b) 4`, three spellings
    tried) do not discharge it, and `case decide (i + 4 <= bytes-len-i64 b)` is refused:
    "runtime arithmetic needs an actual checked mathematical implementation before it can
    appear in a dependent type or refinement fact". The form that works is the standard
    library's own, found only by reading `data/bytes`: `if 0 <= i && 4 <= n then (if
    nat-from-i64 i <= n - 4 then ... bytes-load-le32-at b i ...)` with `n = bytes-len b`.
    It costs one comparison: cinch-flatbuffers' reader, with each `u32` read so instead of
    as four guarded bytes, went from 0.10 to 0.07 s. *Change:* show that form in reference
    06 beside the branch-fact rules, and have the refusal above suggest it.
31. **No law over an index times a stride can be proved on `I64`.** `bv_decide` refuses
    64-bit multiplication ("bit-blasting 64-bit multiplication exceeds SAT width limit
    (32)"), and `omega` does not take wrapping machine integers, so `base + size * i`, the
    arithmetic of every vector and array, is out of reach of both. cinch-flatbuffers' law
    that vector elements do not overlap is tested, not proved, for this reason; `2 * id`
    had to be rewritten `id + id` for the field-slot law. *Change:* say the width limit in
    the `bv_decide` reference with its workaround, or lift it for multiplication by a
    bounded operand; a linear-arithmetic tactic for `I64` under range hypotheses.
32. **`&&` is refused in a proof's statement, with a carrier message.**
    `(r: (le-i64 0 v && lt-i64 v 128) == True)` gives "index function `data/bool.&&`: index
    function argument carrier ... type mismatch: expected Bool, got [] Bool". Splitting it
    into one hypothesis per condition works, and so does one proof per conjunct. *Change:*
    accept `&&` there, or say in the proof reference that each condition is its own
    hypothesis, and word the error for a proof's author. The site's proofs chapter
    (https://cinch.systems/learn/25-proving-programs-and-math/) uses `&&` in proof statements,
    so either the docs are ahead of our pin (19f6497a8) or that form works only for `Bool`
    propositions over exact numbers, not over machine-integer prims; item 38.
33. **A proof named like `x-in-range-1` is a parse error far from its cause.**
    `proof sign-extend-i32-in-range-1: ...` gives "expected `=`, found `:`": the name parses
    as a subtraction. The identifier rule in reference 02 says so, but the message points
    at the colon. *Change:* name the rule in the message (an identifier cannot end in
    `-` and a digit).
34. **A proof cannot see through an instance operator, so proved code is written with
    prims.** `sign-extend-i32 v = if 2147483648 <= v then ...` could not be proved: "proof
    could not be attached ... actual callee `data/machine.Ord_I64.<=` parameter 0", and
    `bv_decide` over it failed until `<=` was written `le-i64`. Code meant to be proved
    therefore reads worse than code that is not. *Change:* let the proof kernel unfold an
    instance whose method is one prim, as the simplifier already does at
    `--interface-optimisations`.
35. **`case decide` costs a run-time test that `if` does not, and the messages offer
    `decide` first.** A bound discharged by `case decide (p + 4 <= bytes-len b) of Yes _ ->
    ...; No _ -> ...` compiles to: compute the comparison, pick the static `Yes` or `No`
    object, then read that object's header with an atomic load and switch on its
    constructor. LLVM does not fold the atomic load, so the round trip survives `-O2`.
    `if p + 4 <= bytes-len b then ... else ...` discharges the same obligation as a branch
    fact and compiles to the comparison alone: cinch-flatbuffers' `Nat` reader went from
    0.21 to 0.16 s. The refusal for a missing bound suggests "`case decide (...) of Yes w
    -> ...`" before the branch fact, and `--case-of-case` does not remove the test.
    *Change:* lower a `case` on `decide` whose evidence is unused to a branch: compiler
    patch 0007 does, and with it the `decide` form runs as fast as the `if` form (0.16 s).
    The site's refinements chapter says branch facts work "without allocating `Dec`" but not
    that `decide` costs more; until 0007 or its like lands, say so there and list the `if`
    form first in the message.
36. **The website's install gives a different compiler from the one the docs describe.**
    https://cinch.systems/downloads/ installs "the latest checked Stage 3 nightly" (the
    self-hosted compiler) with `curl ... install.sh | sh`. The documentation says its
    chapters track the Rust compiler in `seed/`, and reference 16
    (https://cinch.systems/reference/16-support-and-roadmap/) lists features that exist only
    there (`cinch cxx`, `build --shared`, the REPL, `cinch watch`, `cinch pkg`, the JIT), some
    of which the homepage advertises. Building from source is given two ways that differ:
    `tooling/bootstrap.sh check` on the downloads page, `cargo build --manifest-path
    seed/Cargo.toml` in tutorial 01, which also assumes a checkout that install.sh does not
    make. The install's SHA-256 is served from the same host as the binary, so it catches a
    bad download, not a bad host. *Here:* we build `seed/` from a pinned commit on the VM,
    which is the compiler the docs describe. *Change:* say on the downloads page which
    compiler install.sh gives and which chapters do not apply to it; one build-from-source
    route; a signature from a key published elsewhere.
37. **Counts, versions and syntax disagree between pages.** The homepage says 22 tutorial
    and 29 reference chapters; the documentation index says 24 and 31, and its navigation
    lists 25 and 33. Clang is required at 20 (downloads), 19 or later (reference 19, for
    WebAssembly) and at no stated version (tutorial 01). The homepage writes a refinement as
    `refine (pct :: Int) with ...`, reference 06 as `{ x: T | P }`. The homepage says "no
    libc needed" on Linux and macOS; the downloads page says the macOS binaries use system
    libraries. *Change:* generate the counts and the clang version from one source; one
    refinement syntax on the homepage, the reference's.
38. **What the proof system can do is stated three ways.** Reference 06 lists "broader proof
    automation ... a tactic surface" as Coming soon; reference 16 and tutorial 25 document a
    tactic surface as current. Tutorial 25 shows `&&` in proof statements, which our pin
    refuses over machine-integer prims (item 32). `bv_decide`'s 64-bit multiplication limit
    (item 31) is stated nowhere. *Change:* one status per feature, and the limits of each
    tactic beside its description.
39. **No page says what type a position should have.** Reference 05
    (https://cinch.systems/reference/05-numbers-and-primitives/) lists `Usize` for "sizes,
    indices, pointer offsets", while `bytes-get` takes `Nat` and tutorial 13 uses `Fin n` or a
    refined `Nat`. Reference 05 says `Nat` is a tagged immediate, but no page prices it
    against `I64` (item 29: 0.16 against 0.07 s on our reader) or shows how to bound an
    `I64` position for a multi-byte load (item 30). *Change:* a short section in reference
    05 on choosing a position type, with the cost and the bound idiom for each.
40. **Generic code over a closed set of types is dispatched at run time.** A view generic
    over a width class (`signature Slot (w: Type)`, an instance per width, the
    continuation `forall s w. Slot w => View s w -> r`) compiles to a loop that calls
    through the dictionary on every read: six indirect calls in the loop, slower than a
    jump table on a width code. The dictionary is a constant at each of the call sites that
    picks it, but a function passed into a continuation is not specialised per constant
    or per dictionary, so the loop arrow-rs would monomorphise exists once. Neither does
    LLVM split it, at `-O3` or with the view's fields passed as plain arguments: it keeps
    the seven-way switch in the loop. What works is a literal at a direct call: branch on
    the width once and call the loop with the branch's constant, and the simplifier's
    `.sp` clones make one loop per width (`sum-int-view`, 0.7 to 0.9 ns against 1.2).
    Reference 12 lists `dictionary-specialize` without saying it stops at a
    continuation, and says nothing of constant-argument clones. *Change:* document the
    constant-argument clones as the way to monomorphise, and where dictionary
    specialisation reaches; specialising a known lambda per constant or static
    dictionary would let a library offer the dispatch once instead of each loop writing
    its seven branches.
41. **Two parse errors that name the wrong thing.** `data W64 = W64`, a type with one
    nullary constructor, gives "expected `{` starting the record fields": `=` starts a
    record, and the form is `data W64 | W64`. A parameter named `data` gives "expected `=`,
    found Data" at the start of the definition. *Change:* for the first, suggest `|`; for
    the second, say that `data` is a keyword.

## Licence

None chosen yet. Cinch itself has no licence, so nothing built on it can be shipped.
