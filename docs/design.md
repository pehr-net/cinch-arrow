# How cinch-arrow is made

The choices behind the library, what the checker proves about its views, and what running it
settled about Cinch.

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
  are left to `arrow/validate`: that text is UTF-8, and that a stated null count agrees with the validity
  bits ([Known faults](../README.md#known-faults)). `ipc-assemble-with` asks a check about each column and
  each dictionary batch before dictionaries are attached, so an array many columns share is checked once. A batch's row count must be each of its columns' length, and a compressed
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
  handle is made to unmap the file when the last one is dropped, but with the Cinch
  version pinned here that does not happen: a mapped file stays mapped until the program
  ends ([Known faults](../README.md#known-faults)). A slice's address is used only inside
  `with-managed`, which keeps the handle alive across each load.
- **Foreign code stays in one module.** Reading is a pure scan, which slices each
  message's buffers as stored, and a pure assembly, which builds the table from a scan
  whose buffers are plain. `ipc-read-buf` is the two together, each array's values checked as it is built, and
  refuses a compressed body; `ipc-read-skip-validation` leaves that check out. `arrow/compress` decodes a scan's buffers between them, so its `IO` effect,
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
