# Compute verbs

Which of arrow-rs's compute functions cinch-arrow will offer, in what order, and what each must do
at its edges.

**Status: the first twenty-four are written.** `filter`, `take` and `slice` (`compute/select`); `count`, `sum`,
`sum-checked`, `sum-float`, `min` and `max` (`compute/aggregate`); the six comparisons of a column with one value
(`compute/compare`); `and`, `or`, `not` and the Kleene forms (`compute/boolean`); and `filter-batch`, `project`, `map-batches` and
`fold-batches` (`compute/table`), over the types the README's [Compute](../README.md#compute)
lists. The rest of this page is the plan for the others.

Followed: arrow-rs 60.2.0, the crates arrow-select, arrow-ord, arrow-arith, arrow-cast, arrow-string
and arrow-row (Apache-2.0). The rules below were read in its source; nothing is copied from it. Rules
not yet read are listed in [Still to read](#still-to-read).

Joins, grouping and queries aren't arrow-rs verbs and stay out.

## Rules every verb follows

a1. **It says why it failed.** A verb returns `Result ArrowError`. Where arrow-rs panics (an index out
of range in `take`, `slice` past the end), ours returns an error.

a2. **It counts nulls itself.** A file's stated null count isn't trusted: a verb reads the validity
bits whenever there are any, and writes a count it made. So the fault "a null can read as a value"
doesn't pass through a verb.

a3. **Lengths must match.** Two arrays of different lengths are an error. The exception is `filter`,
where arrow-rs lets the mask be shorter and drops the rows past its end; we follow it.

a4. **A scalar is one value and a type**, given beside an array. arrow-rs calls this a `Datum`. A null
scalar makes every result slot null.

a5. **Floats are ordered by IEEE 754 totalOrder**, as arrow-rs orders them, in comparisons, minimum,
maximum, sorting, ranking and partitioning alike: negative NaN, negative infinity, ..., -0.0, +0.0, ...,
positive infinity, positive NaN. So a NaN equals a NaN with the same bits, and -0.0 is less than +0.0.

a6. **Both sides have the same type.** No verb widens or converts for you; `cast` does that.

a7. **Offsets that outgrow 32 bits are an error**, never a wrapped offset.

a8. **An empty array is an ordinary input.** Each table says what comes back.

a9. **A sliced array is an ordinary input.** Every verb's tests include one that starts at slot 3, so
its bits don't start on a byte.

## The first set

"Types" names the groups in the order we build them: **F** fixed-width (integers, floats, decimals,
dates, times, timestamps, durations, intervals, FixedSizeBinary), **B** booleans, **S** strings and
binary in all three layouts, **D** dictionary-encoded. arrow-rs also takes nested types in most
selection verbs; those come after the first set and return `Unsupported` until then.

### 1. Selection

| Verb | arrow-rs | Types | Nulls | Edges |
| --- | --- | --- | --- | --- |
| filter | `filter` | F B S D | a null in the mask drops the row; a null value is kept | shorter mask allowed, longer refused; a mask of all false gives an empty array |
| take | `take` | F B S D; indices any integer type | a null index gives a null | out of range or negative is an error; the value under a null index isn't checked; repeats allowed |
| concat | `concat` | F B S D | kept | no arrays, or two types, is an error; one array comes back as it is; dictionaries are merged, and too many values for the key type is an error |
| slice | `Array::slice` (arrow-array) | F B S D | kept, and counted again | past the end is an error; length 0 is allowed at the end |

### 2. Comparison and logic

| Verb | arrow-rs | Types | Nulls | Edges |
| --- | --- | --- | --- | --- |
| eq, neq, lt, lt_eq, gt, gt_eq | same names | F B S D | null on either side gives null | a5 for floats; strings by bytes; a dictionary compares by its values, also with a plain array; nested types refused |
| and, or, not | `and`, `or`, `not` | B | null on either side gives null | |
| and, or (Kleene) | `and_kleene`, `or_kleene` | B | false and null is false; true or null is true; otherwise null | |
| is_null, is_not_null | same names | any | the result has no nulls | a dictionary slot whose value is null counts as null |

### 3. Aggregates

| Verb | arrow-rs | Types | Nulls | Edges |
| --- | --- | --- | --- | --- |
| sum, wrapping | `sum` | integers, floats, decimals | skipped | empty or all null gives none, not 0; the result has the column's own type, so an int8 sum wraps at 8 bits |
| sum, checked | `sum_checked` | same | skipped | overflow is an error |
| min, max | `min`, `max`, `min_boolean`, `max_boolean`, and one each for strings, binary, their views and FixedSizeBinary (`min_string_view`, `max_fixed_size_binary` and so on) | F B S D | skipped | empty or all null gives none; a5, so a positive NaN is the maximum |
| count | none: arrow-rs uses `len() - null_count()` | any | not counted | 0 when empty |

A float sum depends on the order of its additions. arrow-rs adds in lanes, row `i` in lane `i mod n`, and
then the lanes in pairs. For float64 on x86-64 as `cargo` builds it, `n` is 4 when no slot is null and 2 when
one is; built for AVX it is 8 and 4, and the last digits change. Ours follows the first, and is compared with
arrow-rs bit for bit. pyarrow adds blocks of 16, a run of valid slots at a time, and those pairwise. Its sum
and ours are each held to the bound any order keeps: `m` units of 2^-53 of the sum of the `m` magnitudes.

### 4. Arithmetic

| Verb | arrow-rs | Types | Nulls | Edges |
| --- | --- | --- | --- | --- |
| add, sub, mul, checked | `add`, `sub`, `mul` | integers, floats, then decimals and dates and times | null on either side gives null | overflow is an error, but not under a null; floats follow IEEE 754 and never fail |
| add, sub, mul, wrapping | `add_wrapping`, `sub_wrapping`, `mul_wrapping` | same | same | integers wrap; dates, times and durations are still checked |
| div | `div` | same | same | integer division by zero, and the least value by -1, are errors; a float divided by zero is infinity or NaN |
| rem | `rem` | same | same | an integer remainder by zero is an error; the least value by -1 is 0; the sign follows the left side |
| neg | `neg`, `neg_wrapping` | signed integers, floats, decimals, durations, intervals | kept | the least value is an error or wraps; unsigned is refused by the checked form |

arrow-rs has no wrapping `div` or `rem`, so neither do we.

Decimals come after integers and floats. Their wrapping forms are checked too, and each result has a
precision `p` and scale `s` worked out from the two sides (`p1`, `s1` and `p2`, `s2`), with `p` held to
the most its width allows:

| Verb | Scale | Precision |
| --- | --- | --- |
| add, sub | the larger of s1, s2 | s + the larger of p1 - s1, p2 - s2, + 1 |
| mul | s1 + s2, an error past the width's maximum | p1 + p2 + 1 |
| div | s1 + 4, held to the width's maximum | p1 - s1 + s2 + s, and at least s |
| rem | the larger of s1, s2 | s + the smaller of p1 - s1, p2 - s2 |

Dates and times last. arrow-rs allows: two durations of one unit, or two intervals of one kind, added or
subtracted; two timestamps of one unit subtracted, giving a duration; a timestamp and a duration of its
unit; two dates of one type subtracted, giving a duration; a timestamp or date and an interval; and an
interval multiplied by an integer. Adding months needs a calendar, and a timestamp with a zone needs the
zone's rules, so the pairs with an interval wait for `date_part`.

### 5. Order

| Verb | arrow-rs | Types | Nulls | Edges |
| --- | --- | --- | --- | --- |
| sort_to_indices | same name | F B S D | first unless asked otherwise, whether ascending or descending | a5; optional limit; indices are uint32, so 2^32 rows or more is an error |
| sort | `sort`, `sort_limit` | same | same | sort_to_indices, then take |
| lexsort | `lexsort`, `lexsort_to_indices`, over `SortColumn` | same, several columns | each column has its own order | no columns, or columns of different lengths, is an error |
| rank | `rank` | F B S | nulls share one rank | ranks start at 1; equal values all get the highest of their ranks |
| partition | `partition`, giving `Partitions` | F B S D, several columns | a null equals a null | the columns must be sorted already; no columns is an error; no rows gives no ranges |

arrow-rs's sorts may order equal rows either way. Ours keeps them in the order they came, so an answer
is always the same. On ties, the comparison with arrow-rs is of the values, not the indices.

### 6. Conversion and the rest

| Verb | arrow-rs | Types | Nulls | Edges |
| --- | --- | --- | --- | --- |
| cast | `cast`, `cast_with_options`, `can_cast_types` | see below | kept | a value that doesn't fit gives null, or an error when asked; a pair of types not offered is always an error |
| zip | `zip` | F B S D | a null in the mask takes the second array | either side may be a scalar |
| nullif | `nullif` | F B S D | a null in the mask changes nothing | |
| interleave | `interleave` | F B S D | kept | takes (array, row) pairs; no arrays, or an index out of range, is an error |
| length, bit_length | same names | S D | kept | bytes, not characters |
| substring | `substring` | S D | kept | counts bytes; cutting a UTF-8 character is an error; a negative start counts from the end; past the end gives empty |
| substring_by_char | same name | strings | kept | counts characters |
| starts_with, ends_with, contains | same names | S D | null on either side gives null | an empty needle matches every value |
| like, nlike, ilike, nilike | same names | strings, D | null on either side gives null, for the negated forms too | `%`, `_`, and `\` to escape; the `i` forms match across Unicode case |
| concat_elements | `concat_elements_dyn` and its typed forms | S | null on either side gives null | joins row by row |

The casts we take first, in order: integer to integer; integer and float; boolean and number; number to
string and back; decimal to decimal and to integer; dates and timestamps; to and from a dictionary.
What arrow-rs does in them:

| Cast | Rule |
| --- | --- |
| integer to a narrower one | out of range gives null, or an error when asked |
| integer to float | never fails, and may lose digits |
| decimal to a smaller scale | rounds half away from zero |
| decimal to integer | drops the fraction |
| float to decimal | rounds half away from zero; NaN and infinity don't fit |
| string to number | ASCII spaces at the ends are allowed; an empty string or anything left over fails |
| string to boolean | true, yes, on, 1 and false, no, off, 0, their short forms, in any case |
| float to string | the shortest text that reads back as the same number |
| timestamp to a coarser unit or a date | precision is lost |
| timestamp without a zone to one with a zone | read as local time there, then changed to UTC; the way back does not undo it |
| dictionary to a smaller key type | an error if any key doesn't fit, even where other casts give null |

`ilike` needs Unicode's case tables. They come from the cinch-unicode port or not at all; we don't
write our own.

## After the first set

| Crate | Functions | Why later |
| --- | --- | --- |
| arrow-select | `shift`, `merge`, `merge_n` (with `MergeIndex`), `garbage_collect_dictionary`, `garbage_collect_any_dictionary`, `union_extract`, `union_extract_by_id` | built from the first set's verbs |
| arrow-select | `take_arrays`, `take_record_batch`, `filter_record_batch`, `concat_batches`, `interleave_record_batch`, `prep_null_mask_filter`, `FilterBuilder`, `FilterPredicate`, `SlicesIterator`, `BatchCoalescer`, `ScalarZipper`, `TakeOptions` | the same verbs over a whole batch, or prepared for reuse |
| arrow-ord | `distinct`, `not_distinct`, `in_list`, `in_list_utf8`, `make_comparator`, `compare_byte_view`, `partition_validity`, `partial_sort`, `LexicographicalComparator`, `FixedLexicographicalComparator` | `partition` needs `distinct` inside; the rest are helpers |
| arrow-arith | `product`, `product_checked`, `bool_and`, `bool_or`, `sum_array`, `sum_array_checked`, `min_array`, `max_array`, `and_not` | small, once their neighbours are right |
| arrow-arith | `bitwise_and`, `bitwise_or`, `bitwise_xor`, `bitwise_not`, `bitwise_and_not`, `bitwise_shift_left`, `bitwise_shift_right` and their `_scalar` forms | a shift by the width or more wraps the count |
| arrow-arith | `date_part`, `DatePart` | needs a calendar |
| arrow-arith | `multiply_fixed_point`, `multiply_fixed_point_checked`, `multiply_fixed_point_dyn` | decimals that round |
| arrow-arith | `unary`, `binary`, `try_unary`, `try_binary` and their `_mut` forms | they take a caller's function; ours are the loops inside `compute` |
| arrow-string | `regexp_is_match`, `regexp_is_match_scalar`, `regexp_match` | needs a regular expression engine |
| arrow-string | `eq_ignore_ascii_case` | small |
| arrow-cast | `display`, `parse`, `pretty` and `base64` modules, and the helpers `num_cast`, `float_to_decimal`, `rescale_decimal`, `union_extract_by_type` and the like | text output, or parts of `cast` |
| arrow-row | `RowConverter`, `SortField`, `Rows`, `Row`, `OwnedRow`, `RowParser`, `encode_dictionary_values` | see below |

**arrow-row** turns each row of several columns into one string of bytes whose byte order is the rows'
order, so a sort on many columns compares bytes. `lexsort` comes first, comparing column by column;
the row format follows if measurement shows it pays. Its order rules match a5 and the null rules above.

## Where the code goes

One module per family under `compute/`, so a program compiles only what it imports, and none of
them changes `arrow/ipc.cinch`:

| Module | Holds |
| --- | --- |
| `compute/slots` | reading and building arrays: the part every other module uses |
| `compute/select` | filter, take, concat, slice, zip, nullif, interleave |
| `compute/compare` | the six comparisons, totalOrder |
| `compute/boolean` | and, or, not, their Kleene forms, is_null, is_not_null |
| `compute/aggregate` | sum, min, max, count |
| `compute/arith` | add, sub, mul, div, rem, neg |
| `compute/sort` | sort_to_indices, sort, lexsort, rank, partition |
| `compute/cast` | cast |
| `compute/text` | the string verbs |

These modules sit in `compute/`, beside `arrow/` and not under it, because compute is recorded as a part
of its own, `cinch-arrow/compute`, and neither part's results count for the other. Its speed and route
cases are named `compute/VERB...`, its conformance result is `conformance/compute/result.json`, and its
claims in `port.json` are named `compute:kernel/bounds` and so on, with its own `compute:trusted-base`.
What the verbs need from `arrow/buf` stays there, as part of the reader, and a change to it runs the
reader's own proofs and conformance again.

Three things in today's modules have to be settled in `slots` first:

b1. **An array has no starting bit.** arrow-rs keeps an offset beside each bitmap, so its `slice` copies
nothing. `ArrowArray` has none. Our `slice` will share values and offsets, and copy the bitmap when the
slice doesn't start on a byte: one bit per row. That leaves the type, and every module that reads it,
as it is.

b2. **The fast readers have to cover arrays in memory.** A verb's result is held in memory, so a second
verb on it must not take a slower path than the first. `with-base` in `arrow/buf` gives the address of a
buffer of either kind and holds it while its caller runs, and every view and kernel goes through it: one
loop serves both. `callgrind` counts the sum over each (`sum-*` and `sum-memory-*`), and the gold files'
`SUMS` mode compares every view with the checked accessors over both.

b3. **A 64-bit integer is signed or unsigned, and the view says which.** Kind 7 is uint64. `int-slot-of`
gives `None` for one above the largest int64 and `uint-slot-of` reads it whole. A comparison, a minimum,
a checked sum or a division picks its loop by kind. Decimals of 128 and 256 bits need kinds of their own.

### Writing a result

e1. **Count, then write.** A verb learns its result's row count first (filter counts the mask's set bits
a word at a time, take has the number of indexes) and allocates each buffer once at its final size. A
`BytesBuilder` would check its capacity at every push. Text needs a second count, of bytes, before its
data buffer.

e2. **A writer is a buffer and the count it was sized for.** The size is checked once; each write takes
the evidence that its slot is below that count, as a view's read does. A verb hands the writer a loop and
gets back a finished array, so no half-written buffer can be read.

e3. **The writer makes the validity bitmap and counts the nulls as it goes**, a word of 64 rows at a
time. It ignores the null count of its input. When no row is null the result has no bitmap.

e4. **Nothing is copied when nothing changes.** A filter that keeps every row returns its input's
buffers, once the null count has been checked.

e5. **A result keeps memory alive only for what it shares.** A filtered copy holds its own bytes, so the
file it came from can be unmapped. A slice shares, and holds the file.

## What each verb proves

A verb lands with its proof or with the gap written down here. None is proved yet. Tried so far, on
Cinch `dd48b4847`, 2026-12-25: filter's. **Its order and completeness, below, cannot be proved with this
Cinch.** They need induction over the rows, and Stage 3 does not carry a `case` into the goal of its
branches: the library's own proof that `and` commutes, copied into a program, is refused the same way.
The same holds for every claim here about a whole column: order, permutation and the fold.

So a verb is proved in two parts and tested in the third:

1. Every read and write is inside its buffer. These are facts of one step, in arithmetic, which the
   reader's proofs already use.
2. One step does what it should: a row kept adds that value and moves the place by one, a row dropped
   changes neither. A statement about one step needs no induction. Not tried yet.
3. That the steps add up to the whole column is tested against pyarrow and arrow-rs, and the README says
   it is tested and not proved.

| Claim | Said of | How |
| --- | --- | --- |
| every read is inside its buffer | all | as `kernel/bounds` now: each buffer's length checked once, each load's index proved under it |
| filter keeps exactly the rows whose mask is true and valid, in order | filter | parts 2 and 3; equal to a plain recursive filter once Cinch can check an induction |
| slot i of the result is the value at index i, and an index out of range is refused | take | the index's bound is a precondition of the load; the error path is tested |
| the result is a permutation of the input | sort_to_indices | each index appears once |
| the result is in order | sort_to_indices, lexsort | each slot is not after the next, under a5 |
| the sum equals the plain fold over valid slots, whatever the vector width | sum of integers | the wrapping addition's own laws; not true of floats |
| checked arithmetic never wraps silently | add, sub, mul, neg, sum | the result equals the exact integer, or is an error |

The step most likely to stay a gap is from bytes to values: a proof over a list of values says nothing
of the loop that reads them from memory until the two are shown equal. Where that isn't proved, the
table says "partly proved" and the comparison below covers it.

## How each verb is judged

**pyarrow.compute is the judge**, on generated arrays: it's written in C++ and shares no code with
arrow-rs. arrow-rs runs beside it. Each verb gets arrays that are empty, of one row, of lengths around 8
and 64, with no nulls, some, and only nulls, sliced at 0, 3 and 8, with each type's extremes, and for
floats both zeros, both infinities and NaNs of both signs.

Where the two differ we follow arrow-rs, and the runner holds the difference as a named case so that it
can't hide another. These are the ones we expect; the first run confirms or corrects them:

| Verb | arrow-rs, and ours | pyarrow, expected |
| --- | --- | --- |
| comparisons | a NaN equals itself; -0.0 is less than +0.0 | IEEE 754: a NaN equals nothing; the zeros are equal |
| min, max | a NaN takes part, by its sign | NaNs are skipped |
| sort | NaN by its sign; nulls first | NaN after the numbers; nulls last |
| sum of narrow integers | the column's own type, wrapping | widened to 64 bits |
| add, sub, mul | `add` is checked | `add` wraps, `add_checked` is checked |
| filter | a shorter mask is allowed | lengths must match |
| rank | equal values get the highest rank | the first by default; `max` matches ours |
| cast | a value that doesn't fit gives null | an error by default |

## Speed

Measured per verb once it's right, beside arrow-rs and pyarrow, on one core over the same arrays, at 0,
10 and 50 percent nulls, with filters keeping 1, 50 and 99 percent of the rows. A speed change lands
only if the verb's proof and comparison pass on the changed code.

## Splitting the work

It's more than one session's work. `slots`, with filter and take on top of it, comes first and from one
session, since every other module rests on it. After that the modules share no files:

c1. **First session:** selection, then order (`select`, `sort`), since a sort ends in a take.

c2. **Second session:** `compare`, `boolean`, `aggregate`, `arith`. `sort` needs only totalOrder from
these, so `compare` goes first.

c3. **Cast and strings** go to whichever finishes first. They depend on nothing in the other's modules
but `slots`.

A third session wouldn't help while the test machines are the limit: each verb needs several compiler
runs, and those already wait in line.

## Still to read

Read before the verb is written, and corrected here:

d1. How arrow-rs converts a float to an integer (we expect: the fraction is dropped, and NaN, infinity
and out of range don't fit), and reads `+5`, `NaN` and `inf` from text. The first is in the num-traits
crate, not arrow-rs.

d2. How `concat` and `interleave` merge dictionaries: when they drop repeated values and when they only
join the lists.
