# cinch-arrow

A small Apache Arrow implementation written in [Cinch](https://github.com/iand675/cinch):
in-memory arrays in Arrow's own layout, and the Arrow IPC **file** format, read without
copying (from memory or from a mapped file) and written. It exists to judge Cinch as a systems language on a real format, not to be
used.

**Status: written from Cinch's documentation and standard library source, then compiled and
run on the VM [Where Cinch runs](#where-cinch-runs) describes, with Cinch at commit
`19f6497a8f86` and Rust 1.100.1.** Both programs typecheck, the round trip in `main.cinch`
runs clean, mapped reads included, and the driver validates all 91 gold files. Getting there
took a list of fixes the documentation did not prepare us for; [Friction log](#friction-log)
gives each, with the change to Cinch or its docs that would have saved it.

## What it covers

| Area | Covered | Refused or absent |
| --- | --- | --- |
| Types | Every type in Schema.fbs: Null, Int, Float 16/32/64, Bool, Decimal 32/64/128/256, Date, Time, Timestamp (with or without a zone), Duration, Interval (year-month, day-time, month-day-nano), Utf8, Binary and their Large and View forms, FixedSizeBinary | None |
| Shape | List, LargeList, ListView, LargeListView, FixedSizeList, Struct, Map, sparse and dense Union, RunEndEncoded, to any depth; dictionary-encoded fields, nested dictionaries, shared dictionaries and delta dictionaries; field and schema metadata, so extension types round-trip; several record batches | Dictionary replacement, which the file format forbids |
| IPC | File format; V5 metadata, and V4 from before Arrow 1.0 (unions with a validity bitmap); reads pre-0.15 unprefixed messages; reads big-endian files, swapping to little-endian; reads LZ4 and Zstandard bodies through Rust codecs | Stream format, writing big-endian, writing compressed bodies |
| Memory | Arrow layout; read arrays are views into the file, held in memory or mapped (Linux), the mapping living as long as any view | The C data interface |

Anything refused comes back as `Err (Unsupported ...)`, never as wrong data.

## Files

| File | What it holds |
| --- | --- |
| `arrow/buf.cinch` | Error type and `Buf`: bounds-checked, read-only byte ranges over `Bytes` or mapped memory |
| `arrow/flatbuf.cinch` | A FlatBuffers reader over `Buf` and a back-to-front builder |
| `arrow/mapped.cinch` | `map-file`: a file mapped read-only and private, through Linux syscalls, as a `Buf` that owns the mapping |
| `arrow/array.cinch` | Types, each type's buffer layout, arrays, value accessors, dictionaries, builders, a column sum |
| `arrow/endian.cinch` | `to-little`: an array read from a big-endian file rewritten little-endian, buffer by buffer according to its role |
| `arrow/ipc.cinch` | `ipc-read-buf: Buf -> Result ArrowError Table` (`ipc-scan` then `ipc-assemble`), `ipc-read` for `Bytes`, and `ipc-write: Table -> Bytes` |
| `arrow/compress.cinch` | `ipc-read-buf-compressed`: a scan's LZ4 and Zstandard buffers decoded through the codecs library, the one module with foreign code |
| `codecs/` | The codecs library, Rust: one C-ABI function, `cinch_arrow_decompress`, over lz4_flex and ruzstd |
| `arrow/integration.cinch` | Arrow's JSON integration format read into a `Table`, and `table-diff`, the comparison Arrow's validators make |
| `main.cinch` | Round trip: write, read, write again, compare bytes and values; then save `roundtrip.arrow`, map it and check it in place |
| `json-integration-test.cinch` | The driver Arrow's integration runner calls: `--mode=JSON_TO_ARROW` and `--mode=VALIDATE` |
| `conformance/run-gold.py` | Runs the driver over every gold file in an arrow-testing checkout and reports pass, not covered or fail |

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
- **Codecs in Rust, through the C ABI, without C.** Cinch has no LZ4 or Zstandard, and
  writing one is the hand-written general-purpose code we avoid. `codecs/` wraps
  lz4_flex and ruzstd, both MIT and pure Rust (the usual `zstd` crate compiles the C
  library), in one `extern "C"` function that decodes into a buffer Cinch allocates at
  the length the buffer's prefix states, and fails on any other length. It is built
  with `panic = "abort"`, since an unwind cannot cross into Cinch.
- **The reclaimer issues its own syscall.** A `Managed` reclaimer has the empty effect
  row, so it cannot call the standard library's `[IO]` `sys-munmap`. `arrow/mapped`
  declares the munmap syscall as its own `unsafe` prim, as the standard library's
  `linux-munmap` and the `terminal-ui` package do. Freeing a mapping nothing can reach
  is invisible to the program, as freeing a heap block is.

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
- **Twenty functions need `#[diverges]`.** Cinch's termination checker proved none of
  the recursions over the nested type tree, the field lists or the JSON digits.
  Each carries the attribute and a comment saying why. A `#[decreases]` measure
  could replace some; we have not tried.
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
in bytes the comparison skips (padding, or values under a null slot); we did not check
which.

The 2.0.0-compression files bear out the framing `arrow/compress` follows: of their 30
buffers, 4 are empty, 8 are stored as they are (length -1), and 18 are compressed, each
decoding to exactly its stated length, and their integer columns then match the JSON
(a Python check over the files, with the standard library's Zstandard and a small LZ4
frame decoder; it checks the rules, not the Cinch code). The
stream files (`.stream`) are not read; archery turns them into files with each
implementation's own converter, which this package does not have.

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
   *Here:* renamed to `metadata`, `one-spec` and `n-own`.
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
12. **The termination checker proved none of our recursions over nested data.** Twenty
    functions needed `#[diverges]`: recursion over a type tree whose children sit in a
    `List`, mutual recursion between a field and its children, and loops over list
    indices. Reference 08 says mutual recursion in logical definitions is rejected,
    and reference 23 introduces `#[decreases(expr)]`, but no example shows the usual
    tree-with-a-list-of-children or how to write a size measure for it.
    *Change:* a worked example of recursion over a rose tree, in the form the checker
    proves and with a `#[decreases]` measure. *Here:* `#[diverges]`, each with a comment.
13. **`#[diverges]` is refused on a foreign import, though the docs use it there.**
    Reference 23 lists `#[diverges]` for a "Function or `foreign` declaration", and
    reference 15 puts it on foreign imports in three examples. The compiler says ``#[diverges]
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

## Licence

None chosen yet. Cinch itself has no licence, so nothing built on it can be shipped.
