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

**Don't open files from people you don't trust yet**: a small one made for the purpose can take gigabytes of memory
([Large and hostile files](#large-and-hostile-files)).

**Status: conformant.** At Cinch `dd48b4847` (2026-12-24), on Stage 3 with no patches and
built with the library files of cinch-flatbuffers 0.1.2, the release pinned here, the round
trip, the malformed files and all 91 of Arrow's gold files pass, and every claim of
[proofs/result.json](proofs/result.json) was checked. Every recursion is proved to terminate
but one, a sum loop marked `#[diverges]` that only the timing programs call, to price the
counter a termination proof needs. How the library is made, and why, is
[docs/design.md](docs/design.md).

Arrow's calculations have begun ([Compute](#compute)): `filter`, `take`, `slice`, the count, sums, least and
greatest, comparisons with one value, and `and`, `or` and `not`. Every case is compared with arrow-rs and
pyarrow. Their proofs, too, are about staying inside a buffer and ending; that an answer is right, and that
`filter` keeps the rows in their order, is tested, not proved.

Not done or not covered: compressed bodies need the codecs of `codecs/`, which are Rust; tensors, sparse
tensors and Arrow's C data interface are not read or written. The proofs are about termination
and staying inside a buffer, not that the values read are the right ones, which the gold files
test. The Python and Rust packages ([docs/package-readme.md](docs/package-readme.md)) are built,
installed and called: 41 calls each from Rust and from Python give the expected answers, with no memory
leaked (2026-12-25). They are not published.

## Known faults

**`ipc-read-skip-validation` can give wrong data without an error.** `ipc-read` and `ipc-read-buf` check
every value. This one, for files you trust, leaves two things unchecked, and so does
`ipc-read-buf-compressed-with` when it is given a check that accepts everything:

- **A null can read as a value.** It does not compare a column's stated count of nulls with its
  validity bits. When a file states 0, the bits are never looked at, and a slot they mark as null
  comes back as whatever its bytes hold.
- **Bad text is found when it is read, not when the file is opened.** It checks a file's
  lengths, offsets and indexes, but not that its text is UTF-8. `arr-utf8` gives `Err BadUtf8` for
  such a string.

**A mapped file stays mapped until the program ends.** With the Cinch version pinned here, dropping
every array read from a file opened with `map-file` does not unmap it. No data is wrong, but a
long-running program that opens many files can run out of address space. Such a program can read each
file into memory instead, with the standard library's `fs/read` and `ipc-read`: that memory is given
back.

## Checking every value

`ipc-read`, and `ipc-read-buf` for a file in memory or mapped, refuse a file unless every array's values
keep Arrow's rules, and so do the readers of compressed files. `validate-array` checks one array. The rules are those of Arrow C++'s full validation:

- the stated count of nulls is the number of nulls, and text is UTF-8;
- a Date64 is a whole number of days, a time lies within its day, and a decimal fits its precision;
- a string view's padding is zero and its prefix is its value's, a dense union's offsets do not step
  back, and a map's entries and keys are not null.

Two answers differ from C++'s. C++ takes a stated count of 0 without counting, so it accepts the first
fault above; this check refuses it. C++ also accepts the lowest integer of a decimal of the full
precision, which has more digits than the precision allows; this check refuses it. A field declared
without nulls that holds one is not refused, as in C++.

The check reads every value once, so opening an ordinary file takes time in proportion to its size. A file made
to be slow can take far longer ([Large and hostile files](#large-and-hostile-files)).
`ipc-read-skip-validation` looks only at lengths, offsets and indexes. That the check finds every breach is tested, not proved.

**Before 2026-12-25 `ipc-read` did not make this check**, and `ipc-read-valid` did. A program that called
`ipc-read-valid` now calls `ipc-read-buf`. The speed records of that day name the readers as they were
then: their `ipc-read-buf` is what is now `ipc-read-skip-validation`.

## Large and hostile files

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

On 2026-12-25 the Rust and Python functions were run on threads with stacks of 2 and 8 MiB. Files
with 300,000 columns, 400,000 buffers in one column, 100,000 batches, 300,000 children of one struct
and 3,000 dictionary columns, and one column of 48 MB, were each read and written back as the same
table pyarrow reads. A file is refused when the buffers of one message hold more than its body, or when
the bodies its footer lists hold more than the file: each is a way for a small file to ask for much more
memory than it holds. Types nested deeper than 64 are refused too. Memory still grows with the file: writing the one of 300,000
columns, 48 MB, took about 1 GB.

**This needs cinch-flatbuffers 0.1.2 or later**, which `package.toml` pins. With 0.1.1, writing a file
with 400,000 buffers in one column or 100,000 batches overflows a 2 MiB stack and ends the process. The
Rust and Python functions also need cinch-bindings at eff21d5 or later, whose copy of a caller's bytes
takes the same stack whatever their length.

## Reading a slot

Each accessor (`arr-int`, `arr-utf8`, `arr-range` and the rest) gives one of three answers:

- `Ok (Some v)`: the value.
- `Ok None`: a null.
- `Err why`: the slot cannot be read. `OutOfRange` is a slot past the end, `WrongType` a column the
  accessor does not read, `BadUtf8` text that is not UTF-8, `Truncated` a buffer too short, and
  `Overflow` a uint64 above the largest int64 asked of `arr-int`.

`arr-uint` reads unsigned columns whole. A sum is modulo 2^64: for unsigned columns, take its 64 bits as
unsigned.

`column-sum` gives `Ok total` or `Err why`, and `WrongType` for a column that is not of integers or
is dictionary-encoded. `sum-columns` adds up a table's integer columns and passes over the others.
`values.cinch` tests each answer.

## What works

| Area | Covered | Refused or absent |
| --- | --- | --- |
| Types | Every type in Schema.fbs: Null, Int, Float 16/32/64, Bool, Decimal 32/64/128/256, Date, Time, Timestamp (with or without a zone), Duration, Interval (year-month, day-time, month-day-nano), Utf8, Binary and their Large and View forms, FixedSizeBinary | None |
| Shape | List, LargeList, ListView, LargeListView, FixedSizeList, Struct, Map, sparse and dense Union, RunEndEncoded, to any depth; dictionary-encoded fields, nested dictionaries, shared dictionaries and delta dictionaries; field and schema metadata, so extension types round-trip; several record batches | Dictionary replacement, which the file format forbids and a stream may do after a batch; nesting more than 64 deep, Arrow C++'s limit |
| IPC | File and stream formats, told apart by the file's opening magic; V5 metadata, and V4 from before Arrow 1.0 (unions with a validity bitmap); reads pre-0.15 unprefixed messages; reads big-endian files, swapping to little-endian; reads LZ4 and Zstandard bodies through Rust codecs | Writing streams, writing big-endian, writing compressed bodies |
| Memory | Arrow layout; read arrays are views into the file, held in memory or mapped (Linux), the mapping living as long as any view | The C data interface |

A type or feature this table lists as refused comes back as `Err (Unsupported ...)`. A bad value inside a
file can still come back as a null: see [Known faults](#known-faults).

## Compute

Arrow's calculations, in modules of their own under `compute/`, as arrow-rs has them. Written so far:

| Verb | Of what | Not yet |
|---|---|---|
| `filter`, `take`, `slice` | integers, floats, dates, times, timestamps, durations, 32-bit and 64-bit decimals, booleans, nulls, and dictionary columns by their indices | text, wider decimals, lists, structs |
| `count` | any array with its own validity | |
| `sum`, `sum-checked`, `min`, `max` | integers, dates, times, timestamps and durations | sums of decimals; the least and greatest boolean or text |
| `sum-float` | float64 | float16 and float32 |
| `min-float`, `max-float` | floats of 16, 32 and 64 bits | |
| `eq`, `neq`, `lt`, `lt-eq`, `gt`, `gt-eq` | a column with one value of its own type: integers, floats, dates, times, timestamps, durations, 32-bit and 64-bit decimals | two columns; booleans, text, dictionaries |
| `and`, `or`, `not`, `and-kleene`, `or-kleene` | booleans | |
| `filter-batch` | every column of a batch, the mask counted once for all; a column `filter` does not take is an error, not dropped | text, as `filter` |
| `project` | a table with chosen columns, by place, in any order | |
| `map-batches`, `fold-batches` | a table's batches, one after another, up to the first error | |

- A result has the array's own type. Nulls are counted from the bitmap, never taken from the count a file states.
- `filter` drops a row whose mask is null. A mask shorter than the array drops the rest, as in arrow-rs;
  a longer one is refused.
- `take` gives a null for a null row number, whatever number lies under it, and refuses one outside the array.
- `slice` shares the array's values. It copies the bitmaps when it starts off a byte, one bit a row.
- No loop keeps stack for a row: the step `compute` runs every case on a 2 MiB stack, columns of 8,000,000
  rows among them. Every result's size is known before its buffer is made.
- `sum` wraps at the column's own width, and is `None` where nothing is valid. `sum-checked` refuses an
  overflow. A `uint64` answer is its 64 bits in an `I64`.
- `sum-float` adds in the order arrow-rs does on x86-64 as `cargo` builds it, so its answer is arrow-rs's to
  the bit: four lanes when no slot is null, two when one is. pyarrow adds pairwise, and its last digits differ.
- The least and greatest float go by IEEE 754's totalOrder, so a NaN counts, by its sign. So do the comparisons:
  a NaN equals a NaN of the same bits, and -0 is below 0. pyarrow goes by IEEE 754's own rules there.
- A comparison's value is an array of one slot (`scalar-int`, `scalar-float`), as arrow-rs's `Scalar` is. A null
  slot answers null. In `and` and `or` a null on either side does too, but not in the Kleene forms where the other side settles it.

## What is proved, and what is tested

`run.py prove` has Stage 3 check eleven claims, six of the reader and writer and five of the verbs under `compute/`, and refuse at least one false version of each
([proofs/result.json](proofs/result.json)). The exact wording, with what is left out, is in
`port.json` under `proofs`; what the claims rest on is under `environment`.

| Claim | State | In short |
| --- | --- | --- |
| `parser/bounds` | Partly proved | Every byte the reader loads, from memory or a mapped file, is in bounds. Tested and reviewed: that a mapped slice's address is one the kernel gave |
| `parser/no-fault` | Partly proved | No input makes the reader trap. It rests on the mapping as `parser/bounds` does: a file cut short while it is mapped still faults |
| `kernel/bounds` | Partly proved | Every index and range taken from a file's data lies in the array it points into. Tested: the column kernels' and slot views' own loads, checked once per buffer, and a union's slots |
| `effects/pure-core`, `effects/capability-only`, `effects/foreign-listed` | Checked from the types and the source | The reader and writer do no I/O and reach no C symbol; `arrow/mapped` and `arrow/compress`, which do, are outside the first two |
| `compute:kernel/bounds` | Partly proved | Every load a verb makes is inside the count or size its loop is given, and every store inside the result's own buffer. By reading, not proved: that this count or size is that of the address loaded from |
| `compute:kernel/no-overflow` | Partly proved | No array makes a verb trap. A load by address rests on its address and size, as in `compute:kernel/bounds`; running out of memory is left out, and a `take`'s result is as large as its row numbers ask |
| `compute:kernel/bounded-output` | Partly proved | Every loop of a verb ends. Tested: that a result is no larger than the rows kept or asked for |
| `compute:effects/pure-core` | Checked from the types and the source | No verb does I/O. Left out: a store into a buffer the caller holds, which no type shows; by reading, a verb stores only into buffers it made |
| `compute:effects/foreign-listed` | Checked from the source | The verbs reach no C symbol of their own; what the standard library calls is the compiler's |

No claim says that a verb's answer is right, or that `filter` keeps the rows in their order. Both are
tested: `run.py compute` compares every case with arrow-rs and pyarrow.

Beside the claims:

- **`run.py hidden`**: three programs that try to forge a slice of mapped memory from outside
  `arrow/view`, each refused by the compiler, and each built once the one rule it breaks is
  lifted. A test, not a proof.
- **`run.py malformed`** and **`malformed-compare`**: malformed files, each refused for its
  reason, and read beside arrow-rs and pyarrow.
- What the checker holds about a column's views is in docs/design.md, "Views".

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
run.py conformance
```

That step builds the codecs and the driver on the VM, then runs `run-gold.py` there
against arrow-testing at its pin. The VM has Ubuntu's `python3-pyarrow` (23.0.1, Arrow C++),
so every case also has Arrow C++ read the file our writer made and the gold file, and
requires the two tables to be equal. All 91 pass that too. pyarrow's `Table.equals`
leaves out schema and field metadata by default.

arrow-rs (60.2.0, `conformance/arrow-rs`, built on the VM) reads all 91 of our files,
verifying their FlatBuffers, and finds each equal to its gold file wherever it can read
that gold file (this build reads neither big-endian nor compressed ones, so there pyarrow's
judgement stands alone). Written by arrow-rs at our alignment, 8, the same data's metadata
is byte-identical to ours in 77 of 91 cases, 475 of 513 pieces (2026-12-23). The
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
and each side calls the others directly.** Stage 3 is the compiler
users install; the Python and Rust libraries are what a user would otherwise choose. The
Cinch bench calls the Rust and Python libraries by declaring them, through cinch-project's
`crates` and `pypi` routes (cinch-bindings' project/README.md, "Calling Rust and
Python"); a Rust bench and a Python bench call the Cinch one through the
`rust` and `python` routes, as a crate and as a wheel, with the caller
supplying `main`. Each times all
three in one process on one clock and requires the same answer, so the comparison is
also a differential test. Stage 3 emits a `foreign export` as a plain C symbol, and
`cinch-project --lib shared|static` links a program with exports and no `main` into a
library, and `--route rust|python` into a crate's static library or a wheel
(cinch-bindings' project/README.md, "Library mode" and "Routes", give what it does and
the rule a caller keeps).

**On Cinch as it is today, cinch-arrow is 3.4 to 9.3 times slower than arrow-rs and pyarrow** when all three
check every value, and 2.8 to 8.7 times slower when none do. Both were timed on 2026-12-25 at Cinch
`dd48b4847` with no patches. About 63% of the instructions of an int64 sum are calls to small arithmetic
functions that this Cinch does not build in line.

**With 13 patches of ours, which Cinch does not have, cinch-arrow was 1.6 to 2.9 times faster than arrow-rs** on
2026-12-23 ([With our patches](#with-our-patches)). Most of that comes from patch 0011, which puts the library's arithmetic
in line. That patch reaches a program only through our driver, `cinch-project`, never through `cinch build`.

### On Cinch as it is

Rendered from the newest records in `bench/results/` by `uv run ../cinch-ports/portbench/render.py .` after
`run.py compare -- --read checked` and `run.py compare -- --read skip-validation`; portbench/README.md
says what a record holds and how the intervals and tests are computed.

- **checked**: every value is checked before the sum. cinch-arrow checks as Arrow C++'s full validation does,
  pyarrow is that validation (`validate(full=True)`), and arrow-rs makes its default checks. What each one
  checks is in the table.
- **skip-validation**: each library reads as if it trusted the file: arrow-rs with
  `with_skip_validation(true)`, pyarrow without `validate`.

The pyarrow timed is Ubuntu's `python3-pyarrow` 23.0.1; the [coverage list](#feature-coverage) counts
the features of 25.0.1. How Ubuntu built it (its optimisation and vector instructions) we have not read. cinch-arrow was built without
`--scalar-imports`, our driver's switch for in-line arithmetic on an unpatched Cinch, which is not timed yet.

<!-- portbench:begin -->
<!-- DO NOT CHANGE - Autogenerated by portbench render.py. Edit the records in bench/results/ (by a bench run) instead. -->

2026-12-25 on chatg: chatg, 12 cores (Intel(R) Core(TM) Ultra X7 358H, microcode 0x11a), a KVM guest on girdwood, kernel 7.0.0-56-generic, load 0.3, 1.0, 6.4 at the start; Cinch Stage 3 at upstream `dd48b4847` (2026-12-24), unpatched; `--opt 2`, LTO thin. Milliseconds, the median of 10 launches' medians, each over 20 rounds after a warm-up; the chart shows every round and each median's 95% interval. Every implementation gave the same answer. The full report, with every run so far: [bench/report/](bench/report/README.md).

![cinch-arrow against arrow-rs: from 3.9x slower (checked/sum-int8) to 6.9x slower (checked/sum-int64) (time per call, lower is faster): read and sum an Arrow IPC file, 4 columns of 7,999,992 rows, a tenth null · arrow/compare/2026-12-25T1515-chatg](bench/report/2026-12-25T1515-chatg.svg)

Each round is a faint dot and each median a large one with its 95% interval; the axis is logarithmic.

**read and sum an Arrow IPC file, 4 columns of 7,999,992 rows, a tenth null, `arrow/compare/2026-12-25T1515-chatg`: time per call in milliseconds, and Cinch's time over each other's.** Cinch is faster than arrow-rs in 0 of 4 cases and slower in 4; faster than pyarrow in 0 of 4 cases and slower in 4. A time is the median of 10 launches' medians, each over 20 rounds; a ratio is each launch's median of its rounds paired, then the median over launches, and below 1 Cinch is faster.

| case: what it times | cinch-arrow, ms per call | arrow-rs, ms per call | Cinch / arrow-rs, time ratio, below 1 = Cinch faster | pyarrow, ms per call | Cinch / pyarrow, time ratio, below 1 = Cinch faster |
|---|---|---|---|---|---|
| sum every int64 column of the file, every value checked first (checked/sum-int64) | 123 | 17.8 | 6.90 | 19.0 | 6.43 |
| sum every int8 column of the file, every value checked first (checked/sum-int8) | 68.8 | 17.5 | 3.91 | 20.4 | 3.37 |
| sum every uint16 column of the file, every value checked first (checked/sum-uint16) | 124 | 18.2 | 6.83 | 13.4 | 9.26 |
| sum every int32 column of the file, every value checked first (checked/sum-int32) | 122 | 21.9 | 5.58 | 16.5 | 7.38 |

Every difference is significant at p < 0.05 (Wilcoxon's signed-rank test on the paired ratios, and the 95% interval lies beyond 1 by more than 5%, the spread between separate runs).

What each checks of its input:

- `checked/`, cinch-arrow: lengths, offsets, null counts (read in the source, arrow/validate.cinch, ipc-read-valid at 469dc13)
- `checked/`, arrow-rs: lengths, offsets, null counts (read in the source, arrow 60.2.0, ArrayDataBuilder::build and its validate_data)
- `checked/`, pyarrow: lengths, offsets, null counts (read in the source, Arrow C++ 23.0.1, reader.cc ArrayLoader::ReadBuffer, then validate.cc ValidateLayout and ValidateNulls through validate(full=True))
<!-- portbench:end -->

<!-- portbench:begin compare-skip-validation -->
<!-- DO NOT CHANGE - Autogenerated by portbench render.py. Edit the records in bench/results/ (by a bench run) instead. -->

2026-12-25 on chatg: chatg, 12 cores (Intel(R) Core(TM) Ultra X7 358H, microcode 0x11a), a KVM guest on girdwood, kernel 7.0.0-56-generic, load 1.0, 1.0, 5.6 at the start; Cinch Stage 3 at upstream `dd48b4847` (2026-12-24), unpatched; `--opt 2`, LTO thin. Milliseconds, the median of 10 launches' medians, each over 20 rounds after a warm-up; the chart shows every round and each median's 95% interval. Every implementation gave the same answer. The full report, with every run so far: [bench/report/](bench/report/README.md).

![cinch-arrow against arrow-rs: from 3.3x slower (skip-validation/sum-int8) to 6.2x slower (skip-validation/sum-int64) (time per call, lower is faster): read and sum an Arrow IPC file, 4 columns of 7,999,992 rows, a tenth null, no value checked · arrow/compare-skip-validation/2026-12-25T1517-chatg](bench/report/2026-12-25T1517-chatg.svg)

Each round is a faint dot and each median a large one with its 95% interval; the axis is logarithmic.

**read and sum an Arrow IPC file, 4 columns of 7,999,992 rows, a tenth null, no value checked, `arrow/compare-skip-validation/2026-12-25T1517-chatg`: time per call in milliseconds, and cinch-arrow's time over each other's.** cinch-arrow is faster than arrow-rs in 0 of 4 cases and slower in 4; faster than pyarrow in 0 of 4 cases and slower in 4. A time is the median of 10 launches' medians, each over 20 rounds; a ratio is each launch's median of its rounds paired, then the median over launches, and below 1 cinch-arrow is faster.

| case: what it times | cinch-arrow, ms per call | arrow-rs, ms per call | cinch-arrow / arrow-rs, time ratio, below 1 = cinch-arrow faster | pyarrow, ms per call | cinch-arrow / pyarrow, time ratio, below 1 = cinch-arrow faster |
|---|---|---|---|---|---|
| sum every int64 column of the file, read in place (skip-validation/sum-int64) | 110 | 17.7 | 6.16 | 18.3 | 6.01 |
| sum every int8 column of the file, read in place (skip-validation/sum-int8) | 55.2 | 16.9 | 3.29 | 19.6 | 2.84 |
| sum every uint16 column of the file, read in place (skip-validation/sum-uint16) | 111 | 18.6 | 6.00 | 12.8 | 8.66 |
| sum every int32 column of the file, read in place (skip-validation/sum-int32) | 109 | 21.5 | 5.09 | 16.0 | 6.84 |

Every difference is significant at p < 0.05 (Wilcoxon's signed-rank test on the paired ratios, and the 95% interval lies beyond 1 by more than 5%, the spread between separate runs).

Not like for like: Cinch checks lengths, which pyarrow does not.

What each checks of its input:

- `skip-validation/`, cinch-arrow: lengths, offsets (read in the source, ipc-read-buf at 469dc13)
- `skip-validation/`, arrow-rs: lengths, offsets (read in the source, arrow 60.2.0, FileDecoder with with_skip_validation(true): ScalarBuffer::new and Buffer::slice_with_length)
- `skip-validation/`, pyarrow: offsets (read in the source, Arrow C++ 23.0.1, reader.cc ArrayLoader::ReadBuffer: an offset's sign and alignment and a length's sign; a buffer is not held to its column's rows)
<!-- portbench:end compare-skip-validation -->

### With our patches

<!-- portbench:begin patched -->
<!-- DO NOT CHANGE - Autogenerated by portbench render.py. Edit the records in bench/results/ (by a bench run) instead. -->

**Preliminary.** These figures are the wall-clock time of one call on a shared VM (chatg, load 2.5, 1.9, 1.8 at the start of the run; clock: portbench's clocks (clocks.rs) around one call: CLOCK_MONOTONIC as real_time, the calling thread's CPU time as cpu_time, the process's as process_cpu_time), and have not been reviewed for integrity.

Cinch was built here with patches of ours that Cinch does not have yet, so a program you build with Cinch's own `cinch build` may be slower than these figures. Patch 0011 reaches a program only through our driver, `cinch-project`, whichever compiler has it.

2026-12-23 on chatg: chatg, 12 cores (Intel(R) Core(TM) Ultra X7 358H, microcode 0x11a), a KVM guest on girdwood, kernel 7.0.0-56-generic, load 2.5, 1.9, 1.8 at the start; Cinch Stage 3 at upstream `e5cec2255` (2026-12-22), with 13 patches of ours (0001 to 0004, 0006 to 0009, 0011 to 0013, 0015, 0036); `--opt 2`, LTO thin. Milliseconds, the median of 10 launches' medians, each over 20 rounds after a warm-up; the chart shows every round and each median's 95% interval. Every implementation gave the same answer. The full report, with every run so far: [bench/report/](bench/report/README.md).

![cinch-arrow against arrow-rs: from 2.9x faster (sum/uint16) to 1.6x faster (sum/int64) (time per call, lower is faster): read and sum an Arrow IPC file, 4 columns of 7,999,992 rows, a tenth null · arrow/compare/2026-12-23T2014-chatg · Preliminary: not reviewed for integrity](bench/report/2026-12-23T2014-chatg.svg)

Each round is a faint dot and each median a large one with its 95% interval; the axis is logarithmic.

**read and sum an Arrow IPC file, 4 columns of 7,999,992 rows, a tenth null, `arrow/compare/2026-12-23T2014-chatg`: time per call in milliseconds, and Cinch's time over each other's.** Cinch is faster than arrow-rs in 4 of 4 cases; faster than pyarrow in 4 of 4 cases; faster than arrow-rs-shim in 4 of 4 cases; faster than pyarrow-shim in 4 of 4 cases. A time is the median of 10 launches' medians, each over 20 rounds; a ratio is each launch's median of its rounds paired, then the median over launches, and below 1 Cinch is faster.

| case: what it times | cinch-arrow, ms per call | arrow-rs, ms per call | Cinch / arrow-rs, time ratio, below 1 = Cinch faster | pyarrow, ms per call | Cinch / pyarrow, time ratio, below 1 = Cinch faster | arrow-rs-shim, ms per call | Cinch / arrow-rs-shim, time ratio, below 1 = Cinch faster | pyarrow-shim, ms per call | Cinch / pyarrow-shim, time ratio, below 1 = Cinch faster |
|---|---|---|---|---|---|---|---|---|---|
| sum every int64 column of the file, read in place (sum/int64) | 10.9 | 17.2 | 0.636 | 18.2 | 0.600 | 16.9 | 0.644 | 18.2 | 0.599 |
| sum every int8 column of the file, read in place (sum/int8) | 5.41 | 15.4 | 0.351 | 20.0 | 0.270 | 15.3 | 0.350 | 19.8 | 0.276 |
| sum every uint16 column of the file, read in place (sum/uint16) | 5.66 | 16.7 | 0.340 | 13.4 | 0.423 | 16.4 | 0.346 | 13.4 | 0.424 |
| sum every int32 column of the file, read in place (sum/int32) | 7.80 | 19.9 | 0.392 | 16.1 | 0.483 | 19.4 | 0.402 | 16.1 | 0.485 |

Every difference is significant at p < 0.05 (Wilcoxon's signed-rank test on the paired ratios, and the 95% interval lies beyond 1 by more than 5%, the spread between separate runs).

This record does not say, for every case, whether Cinch and arrow-rs or arrow-rs-shim or pyarrow or pyarrow-shim check the same things of their input, so part of a difference may be work one of them does not do.
<!-- portbench:end patched -->

**In the patched run the libraries do not check the same things.** cinch-arrow and pyarrow read without
checking values, while arrow-rs 60.2.0 counted the nulls, its default. So part of that lead over arrow-rs is
work cinch-arrow did not do. That part is small: in the
two runs above arrow-rs takes 17 to 22 ms a call both with its checks and without them.

### Earlier runs, on a patched Cinch

These also called arrow-rs and pyarrow through functions written by hand, the shims, which are no longer
kept: they showed that the direct calls cost nothing measurable.

The `compare` step built `compare.cinch` on
patched Stage 3 at `--opt 2` with both routes and the crates manifest `routes/crates`, and
the program timed each library around one sum that maps the file, reads its table and sums
every column, nulls as zero: arrow-rs through the `crates` route (competitors'
`arrow_rs_sum`, declared by its path) and through its shim, pyarrow through the `pypi`
route (`memory_map`, `ipc.open_file`, `read_all`, then `column`, `compute.sum` and `as_py`
per column, each a declaration) and through its shim, which runs the same Python inside one
call (Cinch at main `e5cec2255`, 2026-12-22, a shared VM with 8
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

The table above has cinch-arrow's kernel as main had it at `e5cec2255`. With the later
kernel, `79ca255`, the same run (2026-12-22, the same VM, load about 2 from
other work), alternating with runs of the earlier kernel in the same build, two each,
arrow-rs and pyarrow through the routes:

**Sum of every column of a file, cinch-arrow's kernel against its earlier one, at
`79ca255`, 2026-12-22: ms per call, the lowest and highest of the runs.**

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
(cinch-bindings' docs/cross-language.md): the `embed` step builds `embed.cinch`
at `--opt 2` as a wheel and installs it into a venv, and builds the Rust bench
(`bench/embed-rust`) with cargo against the cinch-arrow crate, whose build script builds the
static library; then it runs the Rust bench and the Python bench (`bench/embed-python.py`).
A Rust caller writes `cinch_arrow::sum(path)` and a Python one `cinch_arrow.sum(path)`, with
nothing typed by hand. Each times cinch-arrow against its own library in its own process, on
its monotonic clock, with the same files, rounds and warm-up as above, and every caller must
get the same sum (main `e5cec2255` patched, 2026-12-22, a VM shared with other
builds, load 3 to 4 on 8 cores):

**Sum of every column of a file, called from Rust and from Python, main `e5cec2255` patched,
2026-12-22: ms per call, and cinch-arrow's time over the library's in the same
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

With the later kernel (the same VM, load about 2; one run):

**Sum of every column of a file, called from Rust and from Python, at
`79ca255`, 2026-12-22: ms per call, and cinch-arrow's time over the library's in the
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
pyarrow in one run on one VM, the implementations interleaved round by round:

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
--stage3-lane main` makes the first table, and `compilers --speed --variant
no0011='Stage 3, without 0011' --variant no0012='Stage 3, without 0012'` the second.
[docs/stage3-evaluation.md](docs/stage3-evaluation.md) is the full evaluation.

Reconnaissance: nothing is chosen on these numbers. They say where a Cinch reader's time
goes on one machine (a VM) and one shape of data, against Arrow's own C++ through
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

Cinch was built here with patches of ours that Cinch does not have yet, so a program you build with Cinch's own `cinch build` may be slower than these figures. Patch 0011 reaches a program only through our driver, `cinch-project`, whichever compiler has it.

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

This record does not say, for every case, whether Cinch and "Stage 3, needed only" or pyarrow or "seed, patched" or "seed, pinned" check the same things of their input, so part of a difference may be work one of them does not do.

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

Cinch was built here with patches of ours that Cinch does not have yet, so a program you build with Cinch's own `cinch build` may be slower than these figures. Patch 0011 reaches a program only through our driver, `cinch-project`, whichever compiler has it.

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

This record does not say, for every case, whether Cinch and "Stage 3, without 0011" or "Stage 3, without 0012" or pyarrow check the same things of their input, so part of a difference may be work one of them does not do.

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
  dictionary at run time (seed friction item 40, friction-rust-seed.md). See "Views" in docs/design.md.
- **The pinned compiler links the standard library as an object LLVM cannot see into**,
  so every standard-library operation stays a call (seed friction item 20, friction-rust-seed.md); patch 0006 lowers
  it with the program at `--opt-level 2`. Stage 3 has the same gap one module at a time:
  the series' `stage3/0011` gives each module the library's scalar implementations, and
  ThinLTO joins the program's own modules (friction 21 and 22).
- **Memory is the mapping.** Cinch's peak resident set is 252 MiB, the file it touched;
  pyarrow's is 301 MiB, the file and its interpreter.

## Working here

Cinch runs only on the VMs that the maintainers' tooling builds, never on the
workstation; the maintainers' README, "Where Cinch runs", gives the rules and the deploy.
`port.json` names the files that go there, with cinch-bindings' `project/`, `routes/` and its
embed bench laid over them, and the steps, each a script in `steps/` that the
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
run.py stage3            # the round trip and the malformed files, the whole suite
run.py conformance       # the gold files through the integration driver
run.py conformance -- --arrow-rs --writer PATH   # the same, judged by arrow-rs too,
                         # and the files an earlier driver at PATH writes read back
run.py bench             # the timing run against pyarrow (a timing step)
run.py compare           # Speed: the record into bench/results/ (a timing step)
run.py embed             # Rust and Python calling cinch-arrow (a timing step)
run.py package           # the wheel and the crate, into scratch/packages/; publishes nothing
run.py exports           # both installed offline, and the route cases run from Rust and Python
run.py --sh '"$CINCH" check arrow/ipc.cinch'   # any command, in the shipped tree
```

Every step but `check` builds with Stage 3, Cinch's own compiler. cinch-arrow's own modules
build on it at Cinch `dd48b4847` with no patches. `check` asks the Rust seed for a second
opinion; today it refuses `buf-slice`'s and `view-cut`'s proofs (friction item 119), which Stage 3 accepts.
cinch-flatbuffers 0.1.2, the release pinned here, needs none either.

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

cinch-arrow is one of the Cinch Ports, one of three Cinch projects, which
[cinch-ports](https://github.com/pehr-net/cinch-ports) describes. This repository holds the port alone: its build and test steps are its own (`port.json`,
`steps/`), run by a porting driver, `run.py`, through the maintainers' tooling; the driver and routes that let Rust and Python call it are
cinch-bindings, and the compiler patches its findings led to are the
Cinch Patch Series.

What upstream has changed since the pins of `upstream.json` is kept in `upstream-ledger.json`, a
line of decision for each commit; `watch.py`, the porting kit's, adds new ones.

## Friction met

What made getting started with Cinch less predictable than its materials promised is the Cinch
Patch Series' friction.md, and friction-rust-seed.md for the Rust seed alone: both are about
Cinch generally, and every port adds to them. The items this port met and cites:

- 9: a precondition could not call a quantified function, nor a guard be read as one; closed for
  Arrow, which now builds unpatched.
- 12: which recursions the termination checker follows.
- 21 and 22: a module could not see the library's scalar implementations, so each stayed a call.
- 119: the seed refuses the guards of `buf-slice` and `view-cut`, which Stage 3 accepts.
- Seed 18: top-level heap constants read wrongly in optimised builds; seed 20: the library is an
  object LLVM cannot see into; seed 40: a width class is passed at run time.

## Layout

| File | What it holds |
| --- | --- |
| `arrow/buf.cinch` | Error type and `Buf`: bounds-checked, read-only byte ranges over `Bytes` or mapped memory |
| `arrow/view.cinch` | `View`, a slice of mapped memory: an abstract type only this module can make or cut, and its bounded loads |
| `arrow/metadata.cinch` | Arrow's FlatBuffers tables (Schema.fbs, Message.fbs, File.fbs) as cinch-flatbuffers schema values; `footer-open` and `message-open` verify a private copy of a footer or message before anything reads it |
| `arrow/mapped.cinch` | `map-file`: a file mapped read-only and private, through Linux syscalls, as a `Buf` that owns the mapping |
| `arrow/array.cinch` | Types, each type's buffer layout, arrays, value accessors, dictionaries, builders, a column sum through `buf-sum-ints`, a kernel in `arrow/buf` that checks each buffer once and reads validity a byte at a time |
| `arrow/endian.cinch` | `to-little`: an array read from a big-endian file rewritten little-endian, buffer by buffer according to its role |
| `arrow/ipc.cinch` | `ipc-read-buf: Buf -> Result ArrowError Table` (`ipc-scan-any`, a file's `ipc-scan` or a stream's `ipc-scan-stream`, then `ipc-assemble-with` the check of `arrow/validate`), `ipc-read` for `Bytes`, `ipc-read-skip-validation` without the check ([Known faults](#known-faults)), and `ipc-write: Table -> Bytes` |
| `arrow/validate.cinch` | `validate-array`, the check of an array's values that the readers make ([Checking every value](#checking-every-value)) |
| `arrow/compress.cinch` | `ipc-read-buf-compressed`: a scan's LZ4 and Zstandard buffers decoded through the codecs library, the one module with foreign code. One file may decode to 1 GiB (`default-max-out`); past that it is refused with `TooLarge` before the memory is taken. `ipc-read-buf-compressed-within` takes a limit of the caller's |
| `codecs/` | The codecs library, Rust: one C-ABI function, `cinch_arrow_decompress`, over lz4_flex and ruzstd |
| `compute/slots.cinch`, `compute/select.cinch`, `compute/aggregate.cinch`, `compute/compare.cinch`, `compute/boolean.cinch`, `compute/table.cinch` | [Compute](#compute): how a slot, a bitmap word and a result are read and made; `filter`, `take` and `slice`; the count, sums, least and greatest; the comparisons; `and`, `or` and `not`; the verbs over a table's batches |
| `verbs.cinch`, `conformance/compute/judge.py` | The verbs run over a file's columns, and their comparison with arrow-rs and pyarrow |
| `arrow/integration.cinch` | Arrow's JSON integration format read into a `Table`, and `table-diff`, the comparison Arrow's validators make |
| `malformed.cinch` | Malformed files, each refused when read for its own reason, one of them mapped |
| `read-file.cinch`, `conformance/malformed.py` | One file read by path, and such files given to cinch-arrow, arrow-rs and pyarrow side by side |
| `main.cinch` | Round trip: write, read, write again, compare bytes and values; then save `roundtrip.arrow`, map it and check it in place |
| `json-integration-test.cinch` | The driver Arrow's integration runner calls: `--mode=JSON_TO_ARROW` and `--mode=VALIDATE` |
| `conformance/run-gold.py` | Runs the driver over every gold file and stream in an arrow-testing checkout and reports pass, not covered or fail |
| `bench.cinch`, `bench/run-bench.py` | A timing probe over a mapped file, and the run that times it against pyarrow ([Speed](#speed)) |
| `compare.cinch`, `competitors/`, `bench/compare.py` | A Cinch program timing cinch-arrow against arrow-rs and pyarrow, reached through the `crates` and `pypi` routes and through `competitors/`' hand-written C ABI ([Speed](#speed)) |
| `cinch-arrow.cinch` | cinch-arrow called from Rust and Python: `check`, `to_ipc_file` and `sum` ([docs/package-readme.md](docs/package-readme.md)) |
| `embed.cinch` | `sum` over a mapped file, read in place: what the `embed` step times from Rust and Python |
| `conformance/routes/` | Calls to `cinch-arrow.cinch` with the answer each must give, for the `exports` step |
| `Cargo.toml` | cinch-arrow as a Rust crate by path, for the `embed` step: configuration only, naming the driver's build script and crate root |
| `package.toml`, `docs/package-readme.md` | cinch-arrow as a Cinch package (its version, licence and its one dependency, cinch-flatbuffers, pinned to a release's commit) and what PyPI and crates.io show for it; the `package` step reads both |
| `steps/`, `port.json` | The port's steps, and what it ships, claims and rests on |
| `proofs/` | The claims' checks, their false versions, the forgeries of `run.py hidden`, and the result |
| `upstream.json`, `upstream-ledger.json` | The upstreams followed, at their pins, and what was decided about each later change |
| `docs/` | [Design](docs/design.md), [speed](docs/performance-path.md), [Stage 3 against the seed](docs/stage3-evaluation.md), and [what Arrow asks of the standard library](docs/stdlib-for-arrow.md) |

## Licence

Copyright 2026 Pehr Anderson. Apache-2.0 ([LICENSE](LICENSE)), for the whole repository. Cinch is licensed Apache-2.0 WITH
LLVM-exception since main `65ea4eeaa` (2026-12-21), which covers the compiler, its standard
library and the `cinch-bootstrap` crate cinch-bindings' driver builds on; revisions before it
carry no licence.

## Feature coverage

The three rows of safety proofs are 0% below because they count only a claim proved in full. "Proved
to end" has no claim yet. The other two do. For the 57 written features that compute something, the reader's loads are proved in
bounds and free of traps, down to the length and address of a mapped file. The step missing
there is a proof that this length belongs to this address, which is reviewed and tested so far.

<!-- coverage:begin -->
**Of the whole library, 28% (67 of 236) of the planned features are written** and 26% (63 of 236) tested, counted in 2 lists. The figures below are one list's alone.

Counted by feature, so roughly, against the Rust crates arrow-ipc and arrow-schema 60.2.0, and pyarrow.ipc 25.0.1 where it has more: 91 public features, of which 90 are planned here.

| | of all features | of the planned ones |
|---|---|---|
| Code | 67% (61 of 91) | 67% (61 of 90) |
| Tests | 62% (57 of 91) | 63% (57 of 90) |
| Proved in bounds | 0% (0 of 91) | 0% (0 of 90) |
| Proved never to trap | 0% (0 of 91) | 0% (0 of 90) |
| Proved to end | 0% (0 of 91) | 0% (0 of 90) |
| Proved right | 0% (0 of 91) | 0% (0 of 90) |

Code: we have it, for a program in Cinch; what Rust and Python can call is said elsewhere on this page. Tests: its answers were compared with the reference or an official test set. The three proofs of safety are counted apart: in bounds (every read and write by index stays inside its buffer), never to trap (running out of memory or stack is not counted as one), and always to end. All three hold of 0% (0 of 91), which is the one figure the results page gives. Proved right: that it gives the right answer is proved. A proof is of the port's own code: what that calls in the standard library is outside it, unless the claim says otherwise. A function with no read by index, or nothing that can trap, is ticked only where a claim covers it, and a type or a constant has nothing to prove and is not. Computed from the committed list and results, never typed in.

**Not written yet:** `Canonical extension types as types of their own (Uuid, Json, Bool8, Opaque, FixedShapeTensor, VariableShapeTensor, TimestampWithOffset)`, `Dictionary deltas, written (DictionaryHandling::Delta)`, `Dictionary replacement in a stream, read`, `Dictionary replacement in a stream, written (DictionaryHandling::Resend)`, `pyarrow: unify_dictionaries, one dictionary for all batches of a file`, `Footer metadata (FileReader::custom_metadata, FileWriter::write_metadata)`, `pyarrow: metadata of one batch`, `Stream format, read batch by batch (StreamReader)`, `Stream format, decoded as its bytes arrive (StreamDecoder)`, `One batch of a file by its number (FileReader::set_index, FileDecoder)`, `Only the columns asked for (with_projection)`, `The schema alone, from a schema message (try_schema_from_ipc_buffer)`, `pyarrow: one message at a time (MessageReader, read_message)`, `pyarrow: one batch from its message (read_record_batch)`, `Read from or written to a caller's own stream (Read, Write)`, `LZ4 bodies, written`, `Zstandard bodies, written, with a level`, `Reading without those checks (with_skip_validation)`, `Refusing misaligned buffers instead of accepting them (with_require_alignment)`, `Limits on the footer's tables and depth, set by the caller`, `File format, written batch by batch (FileWriter)`, `Stream format, written (StreamWriter, StreamEncoder)`, `Alignment chosen by the caller (IpcWriteOptions)`, `Metadata version 4, and messages without the prefix, written`, `pyarrow: tensors, read and written`, `pyarrow: sparse tensors, read and written`, `pyarrow: a batch's or a tensor's size before writing it`, `pyarrow: statistics of a read or a write (ReadStats, WriteStats)`, `pyarrow: columns decoded on several threads`.

**Left out on purpose:**

- `pyarrow: pandas frames, read and written`: pandas is a Python library
<!-- coverage:end -->

## Feature coverage: compute

<!-- coverage:begin compute -->
Counted by feature, so roughly, against the Rust crates arrow-select, arrow-ord, arrow-arith, arrow-cast, arrow-string and arrow-row 60.2.0, and pyarrow.compute 25.0.1 where it has more: 147 public features, of which 146 are planned here.

| | of all features | of the planned ones |
|---|---|---|
| Code | 4% (6 of 147) | 4% (6 of 146) |
| Tests | 4% (6 of 147) | 4% (6 of 146) |
| Proved in bounds | 0% (0 of 147) | 0% (0 of 146) |
| Proved never to trap | 0% (0 of 147) | 0% (0 of 146) |
| Proved to end | 0% (0 of 147) | 0% (0 of 146) |
| Proved right | 0% (0 of 147) | 0% (0 of 146) |

Code: we have it, for a program in Cinch; what Rust and Python can call is said elsewhere on this page. Tests: its answers were compared with the reference or an official test set. The three proofs of safety are counted apart: in bounds (every read and write by index stays inside its buffer), never to trap (running out of memory or stack is not counted as one), and always to end. All three hold of 0% (0 of 147), which is the one figure the results page gives. Proved right: that it gives the right answer is proved. A proof is of the port's own code: what that calls in the standard library is outside it, unless the claim says otherwise. A function with no read by index, or nothing that can trap, is ticked only where a claim covers it, and a type or a constant has nothing to prove and is not. Computed from the committed list and results, never typed in.

**Not written yet:** `FilterBuilder and FilterPredicate, a mask prepared for reuse`, `prep_null_mask_filter`, `SlicesIterator`, `take_arrays`, `take_record_batch`, `concat`, `concat_batches`, `zip`, `ScalarZipper, prepared for reuse`, `nullif`, `interleave`, `interleave_record_batch`, `merge`, `merge_n`, `shift`, `BatchCoalescer`, `garbage_collect_dictionary, garbage_collect_any_dictionary`, `union_extract, union_extract_by_id`, `distinct`, `not_distinct`, `in_list, in_list_utf8`, `compare_byte_view`, `make_comparator`, `sort_to_indices`, `sort, sort_limit`, `partial_sort`, `partition_validity`, `lexsort, lexsort_to_indices`, `LexicographicalComparator, FixedLexicographicalComparator`, `rank`, `partition`, `and_not`, `is_null`, `is_not_null`, `product`, `product_checked`, `bool_and`, `bool_or`, `add`, `add_wrapping`, `sub`, `sub_wrapping`, `mul`, `mul_wrapping`, `div`, `rem`, `neg`, `neg_wrapping`, `multiply_fixed_point, and its checked and dyn forms`, `bitwise_and`, `bitwise_or`, `bitwise_xor`, `bitwise_not`, `bitwise_and_not`, `bitwise_shift_left`, `bitwise_shift_right`, `date_part`, `unary, try_unary, and their _mut forms`, `binary, try_binary, and their _mut forms`, `cast: integer to integer`, `cast: integer and float`, `cast: boolean and number`, `cast: number and string`, `cast: decimal to decimal`, `cast: decimal and integer`, `cast: decimal and float`, `cast: decimal and string`, `cast: dates, times and timestamps to each other`, `cast: dates, times and timestamps to string and back`, `cast: durations and intervals`, `cast: string and binary layouts to each other`, `cast: list layouts to each other, and their items`, `cast: struct by its fields`, `cast: to and from a dictionary`, `cast: to and from run ends`, `can_cast_types`, `display: a value as text`, `parse: a value from text`, `pretty: a table as text`, `base64: encode and decode`, `length, bit_length`, `substring`, `substring_by_char`, `starts_with`, `ends_with`, `contains`, `like, nlike`, `ilike, nilike`, `eq_ignore_ascii_case`, `concat_elements_dyn and its typed forms`, `regexp_is_match`, `regexp_match`, `RowConverter: rows as bytes that compare in order, and back`, `pyarrow: abs, sign`, `pyarrow: exp, expm1, sqrt, power`, `pyarrow: logarithms (ln, log10, log2, log1p, logb)`, `pyarrow: trigonometric and hyperbolic functions`, `pyarrow: round, ceil, floor, trunc, round_to_multiple`, `pyarrow: is_nan, is_inf, is_finite`, `pyarrow: xor, and_not_kleene`, `pyarrow: max_element_wise, min_element_wise`, `pyarrow: case_when, choose, coalesce, replace_with_mask`, `pyarrow: fill_null_forward, fill_null_backward, drop_null`, `pyarrow: index_in, index, indices_nonzero`, `pyarrow: first, last, min_max`, `pyarrow: mean, variance, stddev, skew, kurtosis`, `pyarrow: quantile, median, mode, tdigest, winsorize`, `pyarrow: unique, value_counts, count_distinct`, `pyarrow: cumulative_sum and the other running totals`, `pyarrow: pairwise_diff`, `pyarrow: partition_nth_indices, select_k_unstable`, `pyarrow: rank_quantile, rank_normal`, `pyarrow: inverse_permutation, scatter`, `pyarrow: case, capitals and reversal of text (utf8_upper, ascii_reverse and the like)`, `pyarrow: padding, trimming and centring of text`, `pyarrow: splitting, joining, repeating and replacing of text`, `pyarrow: tests of what text is made of (utf8_is_alpha and the like)`, `pyarrow: utf8_normalize`, `pyarrow: find_substring, count_substring, extract_regex`, `pyarrow: strftime, strptime`, `pyarrow: floor_temporal, ceil_temporal, round_temporal`, `pyarrow: time between two dates (days_between and the like)`, `pyarrow: assume_timezone, local_timestamp, is_dst`, `pyarrow: list_element, list_slice, list_flatten, list_parent_indices`, `pyarrow: make_struct, struct_field, map_lookup`, `pyarrow: random`.

**Partly written, and counted as not written:**

- `filter`: fixed-width types up to 64 bits, Bool, Null and dictionary indices; not text, wider decimals, lists or structs
- `filter_record_batch`: columns of the types filter takes; not text
- `take`: fixed-width types up to 64 bits, Bool, Null and dictionary indices; not text, wider decimals, lists or structs
- `slice (arrow-array)`: fixed-width types up to 64 bits, Bool, Null and dictionary indices; not text, wider decimals, lists or structs
- `eq`: integers, floats, dates and times, and decimals of up to 64 bits, against one value; not a second column, booleans, text or dictionaries
- `neq`: integers, floats, dates and times, and decimals of up to 64 bits, against one value; not a second column, booleans, text or dictionaries
- `lt`: integers, floats, dates and times, and decimals of up to 64 bits, against one value; not a second column, booleans, text or dictionaries
- `lt_eq`: integers, floats, dates and times, and decimals of up to 64 bits, against one value; not a second column, booleans, text or dictionaries
- `gt`: integers, floats, dates and times, and decimals of up to 64 bits, against one value; not a second column, booleans, text or dictionaries
- `gt_eq`: integers, floats, dates and times, and decimals of up to 64 bits, against one value; not a second column, booleans, text or dictionaries
- `sum, sum_array`: integers, dates, times and float64; not float16, float32 or decimals
- `sum_checked, sum_array_checked`: integers, dates and times; not floats or decimals
- `min, min_array, and min_ for each layout`: numbers, dates and times; not booleans, decimals, text or fixed-size binary
- `max, max_array, and max_ for each layout`: numbers, dates and times; not booleans, decimals, text or fixed-size binary

**Left out on purpose:**

- `pyarrow: grouped aggregates (hash_sum and the like), pivot_wider, joins`: grouping, joins and queries are work for a query engine built on this port, which has none of them
<!-- coverage:end compute -->
