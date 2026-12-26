"""`judge.py [--result PATH] [--show] OURS ARROW_RS DIR`: cinch-arrow's compute verbs (verbs.cinch) against
arrow-rs's (conformance/arrow-rs/src/bin/verbs.rs) and pyarrow.compute's, over the same columns.

The columns are made here from a fixed seed, one for each type the verbs take, with nulls in
several patterns, extremes, both zeros, infinities and NaNs, and as many rows as sit on either
side of a byte and of a 64-bit word. Each case is cut from its file at some offset first. Ours is
run twice, over a mapping and over bytes in memory, and the two must be the same. It has a stack
of 2 MiB, a Rust thread's, and columns of 8,000,000 rows besides, so that a loop that kept stack
for each row, or for each word of a bitmap, would fail.

Where the two references differ, arrow-rs is the one followed: a mask shorter than its array drops
the rest (pyarrow refuses it), narrow sums wrap at their own width (pyarrow's widens), and least and
greatest go by totalOrder (pyarrow passes over NaNs). There pyarrow is asked only what it agrees on.

A comparison's floats have a judge here in place of pyarrow, which goes by IEEE 754's own rules: Python,
over the numbers' bits in totalOrder. A float64 sum must be arrow-rs's to the bit. pyarrow adds in another
order, so its sum and ours must each be within n units of 2^-53 of the sum of magnitudes from the exact
sum of the n numbers, the bound any order of adding keeps.

Exit status: 0 when every case agrees; 1 when one doesn't."""

import argparse
import datetime
import json
import math
import operator
import os
import random
import struct
import subprocess
import sys
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pyarrow as pa
import pyarrow.compute as pc
import pyarrow.ipc

RNG = random.Random(20261225)
ROWS = [0, 1, 7, 8, 9, 63, 64, 65, 127, 128, 129, 200, 1000]
INTS = [pa.int8(), pa.int16(), pa.int32(), pa.int64(), pa.uint8(), pa.uint16(), pa.uint32(), pa.uint64()]
TIMES = [pa.date32(), pa.date64(), pa.time32("ms"), pa.time64("us"), pa.timestamp("ns", "UTC"), pa.duration("s")]
FLOATS = [pa.float16(), pa.float32(), pa.float64()]
DAY_MS = 86_400_000
LONG = 8_000_000
COMPARE = {"eq": operator.eq, "neq": operator.ne, "lt": operator.lt, "lt_eq": operator.le, "gt": operator.gt, "gt_eq": operator.ge}
PYARROW = {"eq": "equal", "neq": "not_equal", "lt": "less", "lt_eq": "less_equal", "gt": "greater", "gt_eq": "greater_equal"}
LOGIC = {"and": pc.and_, "or": pc.or_, "and_kleene": pc.and_kleene, "or_kleene": pc.or_kleene}
STACK = ["prlimit", f"--stack={2 << 20}"]


def null_at(pattern, i, n):
    return {"none": False, "all": True, "some": RNG.random() < 0.2, "most": RNG.random() < 0.9,
            "words": (i // 64) % 2 == 1}[pattern]


def spread(t):
    """The least and greatest integer of a type, or of the values a time of day allows."""
    if t == pa.time32("ms"):
        return 0, DAY_MS - 1
    if t == pa.time64("us"):
        return 0, DAY_MS * 1000 - 1
    if pa.types.is_decimal(t):
        return 1 - 10**t.precision, 10**t.precision - 1
    bits = t.bit_width
    return (0, 2**bits - 1) if pa.types.is_unsigned_integer(t) else (-(2 ** (bits - 1)), 2 ** (bits - 1) - 1)


def integer(t, small):
    lo, hi = spread(t)
    if t == pa.date64():
        return RNG.randrange(-20000, 20000) * DAY_MS
    if small:
        return RNG.randrange(max(lo, -3), min(hi, 4))
    return RNG.choice([lo, hi, 0, RNG.randint(lo, hi), RNG.randint(lo, hi)])


def float_bits(t):
    """A number of the type as its bits: ordinary, a zero, an infinity, or a NaN of either sign."""
    form = {16: "<e", 32: "<f", 64: "<d"}[t.bit_width]
    sign = RNG.choice([1.0, -1.0])
    x = RNG.choice([RNG.uniform(-9, 9), RNG.uniform(-9, 9), 0.0 * sign, math.inf * sign, math.copysign(math.nan, sign)])
    return struct.pack(form, x)


def bitmap(flags):
    out = bytearray((len(flags) + 7) // 8)
    for i, on in enumerate(flags):
        out[i // 8] |= on << (i % 8)
    return pa.py_buffer(bytes(out))


def column(t, n, pattern, small=False):
    """A column whose null slots hold values too, which no verb may show or count."""
    valid = [not null_at(pattern, i, n) for i in range(n)]
    if pa.types.is_null(t):
        return pa.nulls(n)
    if pa.types.is_dictionary(t):
        rows = pa.array([RNG.randrange(4) if ok else None for ok in valid], t.index_type)
        return pa.DictionaryArray.from_arrays(rows, pa.array(["a", "bb", "", "dddd"]))
    if pa.types.is_boolean(t):
        data = bitmap([RNG.random() < 0.5 for _ in range(n)])
    elif pa.types.is_floating(t) and small:
        data = pa.py_buffer(b"".join(struct.pack("<d", RNG.uniform(-1, 1) * 10.0 ** RNG.randint(-6, 6)) for _ in range(n)))
    elif pa.types.is_floating(t):
        data = pa.py_buffer(b"".join(float_bits(t) for _ in range(n)))
    else:
        width, signed = t.bit_width // 8, not pa.types.is_unsigned_integer(t)
        data = pa.py_buffer(b"".join(integer(t, small).to_bytes(width, "little", signed=signed) for _ in range(n)))
    return pa.Array.from_buffers(t, n, [bitmap(valid) if not all(valid) else None, data])


def mask(n, kind):
    """A filter's mask: true, false and null in the proportions the kind says."""
    share = {"every": 1.0, "nothing": 0.0, "half": 0.5, "few": 0.03, "nulls": 0.5}[kind]
    on = [RNG.random() < share for _ in range(n)]
    if kind == "half":  # whole words kept and dropped too
        on = [True if (i // 64) % 4 == 1 else False if (i // 64) % 4 == 2 else x for i, x in enumerate(on)]
    valid = bitmap([RNG.random() < 0.7 for _ in range(n)]) if kind == "nulls" else None
    return pa.Array.from_buffers(pa.bool_(), n, [valid, bitmap(on)])


def places(t, count, n, nulls):
    """Row numbers below n; under a null any number at all, one no column has among them."""
    lo, hi = spread(t)
    valid = [bool(n) and not (nulls and RNG.random() < 0.3) for _ in range(count)]
    data = b"".join((RNG.randrange(min(n, hi + 1)) if ok else RNG.choice([lo, hi, 0])).to_bytes(
        t.bit_width // 8, "little", signed=lo < 0) for ok in valid)
    return pa.Array.from_buffers(t, count, [None if all(valid) else bitmap(valid), pa.py_buffer(data)])


def save(path, batch):
    with pa.ipc.new_file(path, batch.schema) as out:
        out.write_batch(batch)


def load(path):
    with pa.ipc.open_file(path) as f:
        return f.get_batch(0) if f.num_record_batches else pa.RecordBatch.from_pylist([], f.schema)


class Case:
    def __init__(self, name, verb, data, cut, other=None, other_cut=None):
        self.name, self.verb, self.data, self.cut = name, verb, data, cut
        self.other, self.other_cut = other, other_cut

    def words(self, out):
        rest = [] if self.other is None else [str(self.other), *map(str, self.other_cut)]
        return [self.verb, str(out), str(self.data), *map(str, self.cut), *rest]


def all_batches(path):
    with pa.ipc.open_file(path) as f:
        return [f.get_batch(i) for i in range(f.num_record_batches)]


def cuts(n):
    return sorted({(0, n), (min(3, n), n - min(3, n)), (min(8, n), n - min(8, n)), (min(67, n), max(0, n - 67) // 2)})


def logic(folder, n, pattern, at):
    """The comparisons, each of a column with one row beside it, and the boolean verbs."""
    types = [*INTS, *TIMES, *FLOATS, pa.decimal32(9, 2), pa.decimal64(18, 2)]
    few = [(t, True) for t in [*INTS, pa.float64()]]
    made = lambda rows, nulls: pa.record_batch([column(t, rows, nulls, small) for t, small in [*((t, False) for t in types), *few]],
                                               names=[str(i) for i in range(len(types) + len(few))])
    data, one, left, right = (folder / f"{x}-{n}-{pattern}.arrow" for x in ("numbers", "one", "left", "right"))
    save(data, made(n, pattern))
    save(one, made(3, "some"))
    flags = lambda rows: pa.record_batch([column(pa.bool_(), rows, p) for p in (pattern, "none", "some", pattern)], names=list("abcd"))
    save(left, flags(n))
    save(right, flags(n + 65))
    out = []
    for start, length in cuts(n):
        name = f"{n} rows, {pattern} null, {length} from {start}"
        out += [Case(f"{verb} {name}", verb, data, (start, length), one, (RNG.randrange(3), 1)) for verb in COMPARE]
        out += [Case(f"{verb} {name}", verb, left, (start, length), right, (RNG.choice([0, 3, 8, 65]), length)) for verb in LOGIC]
        out.append(Case(f"not {name}", "not", left, (start, length)))
    return out


def tables(folder):
    """Files of many batches, empty ones among them, filtered whole."""
    out = []
    low = folder / "low.arrow"
    save(low, pa.record_batch([pa.array([0, None, 127], pa.int8())], names=["x"]))
    wanted = folder / "wanted.arrow"
    save(wanted, pa.record_batch([pa.array([3, 0, 2, 1, 4, -1], pa.int64())], names=["places"]))
    chosen = [("3, 0", 0, 2), ("2", 2, 1), ("all, out of order", 0, 4), ("past the end", 1, 4), ("-1", 5, 1)]
    shapes = {"no batch": [], "one empty": [0], "a few": [3, 0, 200, 65, 0], "none valid": [70], "many": [7] * 3000, "large": [300_000, 1, 300_000]}
    for name, sizes in shapes.items():
        data = folder / f"table-{len(out)}.arrow"
        some = "all" if name == "none valid" else "some"
        batches = [pa.record_batch([column(pa.int8(), n, RNG.choice(["some", "none"])), column(pa.int32(), n, "some"), column(pa.bool_(), n, "words"),
                                    column(pa.float64(), n, RNG.choice([some, "none"]) if some == "some" else "all", small=True)], names=list("abcd")) for n in sizes]
        fields = pa.schema([("a", pa.int8()), ("b", pa.int32()), ("c", pa.bool_()), ("d", pa.float64())])
        with pa.ipc.new_file(data, fields) as f:
            for b in batches:
                f.write_batch(b)
        out += [Case(f"filter_table {name}, above row {row}", "filter_table", data, (0, 0), low, (row, 1)) for row in range(3)]
        out += [Case(f"project {name}, columns {some}", "project", data, (0, 0), wanted, (at, n)) for some, at, n in chosen]
    return out


def cases(folder):
    types = [*INTS, *TIMES, *FLOATS, pa.decimal32(9, 2), pa.decimal64(18, 2), pa.bool_(), pa.null(), pa.dictionary(pa.int8(), pa.string())]
    out = []
    for n in ROWS:
        for pattern in ["none", "all", "some", "most", "words"]:
            data = folder / f"data-{n}-{pattern}.arrow"
            # small values as well, whose checked sum fits
            cols = [column(t, n, pattern) for t in types] + [column(t, n, pattern, small=True) for t in [*INTS, pa.float64()]]
            save(data, pa.record_batch(cols, names=[f"{i} {c.type}" for i, c in enumerate(cols)]))
            for start, length in cuts(n):
                name = f"{n} rows, {pattern} null, {length} from {start}"
                out.append(Case(f"slice {name}", "slice", data, (start, length)))
                out.append(Case(f"aggregate {name}", "aggregate", data, (start, length)))
                kind = RNG.choice(["every", "nothing", "half", "few", "nulls"])
                for kind in dict.fromkeys([kind, "half", "nulls"]):  # in order, so that the seed decides every file
                    other = folder / f"mask-{len(out)}.arrow"
                    off = RNG.choice([0, 3, 8, 65])
                    save(other, pa.record_batch([mask(length + off, kind)], names=["mask"]))
                    out.append(Case(f"filter {name}, {kind}", "filter", data, (start, length), other, (off, length)))
                t = RNG.choice(INTS)
                other = folder / f"rows-{len(out)}.arrow"
                off, count = RNG.choice([0, 3, 8]), RNG.choice([0, 1, 64, 65, 150])
                save(other, pa.record_batch([places(t, count + off, length, RNG.random() < 0.6)], names=["rows"]))
                out.append(Case(f"take {name}, {count} by {t}", "take", data, (start, length), other, (off, count)))
            out += logic(folder, n, pattern, len(out))
    out += tables(folder)
    data = folder / "data-200-some.arrow"
    out += [Case(f"slice refused, {n} from {s}", "slice", data, (s, n)) for s, n in [(201, 0), (0, 201), (150, 51), (2**63 - 1, 1), (1, 2**63 - 1)]]
    out.append(Case("slice of nothing at the end", "slice", data, (200, 0)))
    for name, values, verb in [
        ("filter, a shorter mask", mask(130, "half"), "filter"),
        ("filter, an empty mask", mask(0, "half"), "filter"),
        ("filter refused, a longer mask", mask(201, "half"), "filter"),
        ("take refused, one past the end", pa.array([0, 200], pa.int32()), "take"),
        ("take refused, a negative row", pa.array([0, -1], pa.int64()), "take"),
        ("take refused, far past the end", pa.array([2**64 - 1], pa.uint64()), "take"),
        ("take, a bad row under a null", places(pa.int64(), 40, 200, True), "take"),
    ]:
        other = folder / f"edge-{len(out)}.arrow"
        save(other, pa.record_batch([values], names=["x"]))
        out.append(Case(name, verb, data, (0, 200), other, (0, len(values))))
    narrow, wide = folder / "narrow.arrow", folder / "wide.arrow"
    save(narrow, pa.record_batch([pa.array([1, 2, 3], pa.int32())], names=["x"]))
    save(wide, pa.record_batch([pa.array([1, 2, 3], pa.int64())], names=["x"]))
    out.append(Case("eq refused, an int32 with an int64", "eq", narrow, (0, 3), wide, (0, 1)))
    left, right = folder / "left-200-some.arrow", folder / "right-200-some.arrow"
    out.append(Case("and refused, two lengths", "and", left, (0, 200), right, (0, 199)))
    return out


def long_cases(folder):
    data, on, rows = (folder / f"long-{x}.arrow" for x in ("data", "mask", "rows"))
    bits = lambda: pa.py_buffer(RNG.randbytes(LONG // 8))
    made = lambda t, valid=None: pa.Array.from_buffers(t, LONG, [valid, bits() if t == pa.bool_() else pa.py_buffer(RNG.randbytes(LONG * t.bit_width // 8))])
    save(data, pa.record_batch([made(pa.int8()), made(pa.int32(), bits()), made(pa.bool_(), bits())], names=["a", "b", "c"]))
    save(on, pa.record_batch([made(pa.bool_(), bits())], names=["mask"]))
    ints = made(pa.int32(), bits())
    numbers, more = folder / "long-numbers.arrow", folder / "long-more.arrow"
    save(numbers, pa.record_batch([made(pa.int8()), ints, made(pa.int32()).cast(pa.float64()), ints.cast(pa.float64())], names=list("abcd")))
    save(more, pa.record_batch([made(pa.bool_(), bits())], names=["mask"]))
    # row numbers of 16 bits, each inside the column
    save(rows, pa.record_batch([made(pa.uint16(), bits())], names=["rows"]))
    return [Case(f"{LONG} rows, {verb}", verb, source, (3, LONG - 3), *rest) for verb, source, rest in (
        ("aggregate", numbers, ()), ("gt", numbers, (numbers, (5, 1))), ("and_kleene", on, (more, (0, LONG - 3))), ("not", on, ()),
        *((verb, data, rest) for verb, rest in (("slice", ()), ("aggregate", ()), ("filter", (on, (0, LONG - 3))), ("take", (rows, (0, LONG))))))]


REFUSED = "refused"


def run(program, words, out):
    done = subprocess.run([*program, *words], capture_output=True, text=True, timeout=120, check=False)
    if done.returncode == 1:
        return REFUSED
    if done.returncode != 0:
        return f"exit {done.returncode}: {(done.stdout + done.stderr)[-300:]}"
    if words[0] == "project":
        return all_batches(out)
    if words[0] == "filter_table":
        return done.stdout.split(), all_batches(out)
    return done.stdout.splitlines() if words[0] == "aggregate" else load(out)


def python(case):
    """pyarrow's answer, None where it has another rule."""
    if case.verb == "project":
        places = load(case.other).slice(*case.other_cut).column(0).to_pylist()
        batches = all_batches(case.data)
        if not all(0 <= i < len(pa.ipc.open_file(case.data).schema) for i in places):
            return REFUSED
        return [b.select(places) for b in batches]
    if case.verb == "filter_table":
        low = load(case.other).slice(*case.other_cut).column(0)[0]
        return [b.filter(pc.greater(b.column(0), low)) for b in all_batches(case.data)]
    batch, (start, length) = load(case.data), case.cut
    if start + length > batch.num_rows:
        return REFUSED
    batch = batch.slice(start, length)
    if case.verb == "slice":
        return batch
    if case.verb == "aggregate":
        return batch
    if case.verb == "not":
        return pa.record_batch([pc.invert(c) for c in batch.columns], names=batch.schema.names)
    if case.verb in COMPARE or case.verb in LOGIC:
        beside = load(case.other).slice(*case.other_cut)
        if beside.num_rows != (1 if case.verb in COMPARE else batch.num_rows):
            return REFUSED
        if any(a.type != b.type for a, b in zip(batch.columns, beside.columns)):
            return REFUSED
        answer = compared if case.verb in COMPARE else lambda verb, a, b: LOGIC[verb](a, b)
        return pa.record_batch([answer(case.verb, a, b) for a, b in zip(batch.columns, beside.columns)], names=batch.schema.names)
    other = load(case.other).column(0).slice(*case.other_cut)
    if case.verb == "filter" and len(other) != batch.num_rows:
        return None
    try:
        call = pc.filter if case.verb == "filter" else pc.take
        return pa.record_batch([call(c, other) for c in batch.columns], names=batch.schema.names)
    except (pa.ArrowInvalid, IndexError):
        return REFUSED


def in_order(c):
    """A float column's slots as integers in totalOrder, the order of its bits with those below the sign flipped
    where it is set; a null as None."""
    width, top = c.type.bit_width // 8, 1 << (c.type.bit_width - 1)
    data = c.buffers()[1].to_pybytes()[c.offset * width:] if len(c) else b""
    whole = [int.from_bytes(data[i * width:(i + 1) * width], "little") for i in range(len(c))]
    return [None if not ok else x if x < top else top - 1 - x for x, ok in zip(whole, c.is_valid().to_pylist(), strict=True)]


def compared(verb, a, b):
    if pa.types.is_floating(a.type) and len(a) <= 100_000:
        x = in_order(b)[0]
        return pa.array([None if y is None or x is None else COMPARE[verb](y, x) for y in in_order(a)], pa.bool_())
    if pa.types.is_decimal(a.type):
        x = b[0].as_py()
        return pa.array([None if y is None or x is None else COMPARE[verb](y, x) for y in a.to_pylist()], pa.bool_())
    return getattr(pc, PYARROW[verb])(a, b[0])


class Whole:
    """A long column of integers or booleans, compared as Arrow compares two."""

    def __init__(self, column):
        self.column = column

    def __eq__(self, other):
        return isinstance(other, Whole) and self.column.equals(other.column)

    __hash__ = None


def raw(c):
    """A column as its slots' bits, a null as None, so that NaNs and zeros compare too. pyarrow
    validates each first: its offsets, its null count and its lengths."""
    c.validate(full=True)
    if len(c) > 100_000:
        return c.type, c.null_count, Whole(c)
    if pa.types.is_dictionary(c.type) or pa.types.is_null(c.type) or pa.types.is_boolean(c.type):
        return c.type, c.null_count, c.to_pylist()
    width = c.type.bit_width // 8
    data = c.buffers()[1].to_pybytes()[c.offset * width:] if len(c) else b""
    valid = c.is_valid().to_pylist()
    return c.type, c.null_count, [data[i * width:(i + 1) * width] if ok else None for i, ok in enumerate(valid)]


def differs(a, b):
    """The first column where two answers differ, or None."""
    if isinstance(a, tuple) and isinstance(b, tuple):
        return f"{a[0]} against {b[0]}" if a[0] != b[0] else differs(a[1], b[1])
    if isinstance(a, tuple) and isinstance(b, list):
        last = pa.chunked_array([x.columns[-1] for x in b], pa.float64())
        if a[0][:2] != [str(len(last)), str(len(last) - last.null_count)]:
            return f"counts {a[0]}"
        return float_sum_differs(a[0][2] if pc.sum(last).as_py() is not None else "none", last) or differs(a[1], b)
    if isinstance(a, list) and isinstance(b, list):
        if len(a) != len(b):
            return f"{len(a)} batches against {len(b)}"
        return next((f"batch {i}: {wrong}" for i, (x, y) in enumerate(zip(a, b)) if (wrong := differs(x, y))), None)
    if isinstance(a, str) or isinstance(b, str):
        return None if isinstance(a, str) and a == b else f"{a if isinstance(a, str) else 'answered'} against {b if isinstance(b, str) else 'answered'}"
    if a.num_columns != b.num_columns:
        return "the number of columns"
    for i in range(a.num_columns):
        if raw(a.column(i)) != raw(b.column(i)):
            return f"column {i} {a.column(i).type}"
    return None


def double(word):
    return struct.unpack("<d", struct.pack("<q", int(word)))[0]


def same_double(x, y):
    a, b = double(x), double(y)
    return x == y or (math.isnan(a) and math.isnan(b) and math.copysign(1, a) == math.copysign(1, b))


def totals_differ(ours, theirs, batch):
    if isinstance(ours, str) or isinstance(theirs, str) or len(ours) != len(theirs):
        return f"{ours} against {theirs}"
    for mine, other in zip(ours, theirs, strict=True):
        a, b = mine.split(" "), other.split(" ")
        floating = pa.types.is_floating(batch.column(int(a[0])).type)
        words = {"none", REFUSED}
        nan_sum = floating and not words & {a[2], b[2]} and all(math.isnan(double(x)) for x in (a[2], b[2]))
        same = len(a) == len(b) and a[:2] == b[:2] and all(
            x == y or (floating and not words & {x, y} and same_double(x, y)) or (i == 0 and nan_sum)
            for i, (x, y) in enumerate(zip(a[2:], b[2:], strict=True)))
        if not same:
            return f"column {batch.schema.names[int(a[0])]}: {mine} against {other}"
    return None


def float_sum_differs(word, c):
    """What is wrong with our sum of a float64 column, given pyarrow's and the exact one, or None."""
    theirs = pc.sum(c).as_py()
    if theirs is None or word == "none":
        return None if theirs is None and word == "none" else f"{word} against {theirs}"
    mine = double(word)
    if not math.isfinite(theirs):
        return None if mine == theirs or (math.isnan(mine) and math.isnan(theirs)) else f"{mine} against {theirs}"
    xs = [x for x in c.to_pylist() if x is not None]
    exact, room = math.fsum(xs), len(xs) * 2.0**-53 * math.fsum(map(abs, xs)) * 1.01
    return None if abs(mine - exact) <= room and abs(theirs - exact) <= room else f"{mine} and pyarrow's {theirs} against {exact}, {room} allowed"


def python_totals_differ(ours, batch):
    """pyarrow's count of each column, its sum cut to the column's width, and its least and
    greatest where no NaN is."""
    for line in ours:
        words = line.split(" ")
        c = batch.column(int(words[0]))
        t, got = c.type, words[2:]
        want = [str(pc.count(c).as_py())]
        if pa.types.is_integer(t):
            total, bits = pc.sum(c).as_py(), t.bit_width
            low, high = (pc.min(c).as_py(), pc.max(c).as_py())
            signed = pa.types.is_signed_integer(t)
            wrap = lambda x, b, s: None if x is None else (x + 2 ** (b - 1)) % 2**b - 2 ** (b - 1) if s else x % 2**b
            as_i64 = lambda x: "none" if x is None else str(wrap(x, 64, True))
            exact = None if total is None else sum(x for x in c.to_pylist() if x is not None)
            answers = [as_i64(wrap(total, bits, signed)), got[1], as_i64(low), as_i64(high)]
            if total is not None and got[1] != REFUSED and got[1] != as_i64(exact):
                return f"checked sum of {t}: {got[1]} against {exact}"
            want += answers
        elif pa.types.is_floating(t):
            wrong = float_sum_differs(got[0], c) if t == pa.float64() else None if got[0] == REFUSED else f"{got[0]}, not refused"
            if wrong:
                return f"sum of {t}: {wrong}"
            want.append(got[0])
            got_two = got[1:]
            if len(c) and pc.any(pc.is_nan(c)).as_py():
                want += got_two
            else:
                mine = [None if x == "none" else double(x) for x in got_two]
                # pyarrow 23 has no least and greatest of half floats
                xs = [x for x in c.to_pylist() if x is not None] if t == pa.float16() else None
                ends = [pc.min(c).as_py(), pc.max(c).as_py()] if xs is None else [min(xs, default=None), max(xs, default=None)]
                want += got_two if mine == ends else ["another", "another"]
        else:
            want += got
        if [words[1], *got] != want:
            return f"column {t}: {words[1:]} against {want}"
    return None


def judged(case, i, args):
    """`judge`, with an exception as the case's fault, so that one does not end the run."""
    try:
        return judge(case, i, args)
    except Exception as e:
        return {"judge": f"{type(e).__name__}: {str(e)[:200]}"}


def judge(case, i, args):
    """Each check of a case: its name, and what went wrong or None; None for one not asked."""
    outs = [args.folder / f"{side}-{i}.arrow" for side in ("mapped", "memory", "rs")]
    mapped = run([*STACK, args.ours, "mapped"], case.words(outs[0]), outs[0])
    memory = run([*STACK, args.ours, "memory"], case.words(outs[1]), outs[1])
    rust = run([args.arrow_rs], case.words(outs[2]), outs[2])
    own = python(case)
    checks = {}
    if case.verb == "aggregate":
        checks["arrow-rs"] = totals_differ(mapped, rust, own)
        checks["memory"] = None if mapped == memory else "memory and mapping differ"
        checks["pyarrow"] = python_totals_differ(mapped, own) if isinstance(mapped, list) else str(mapped)
    else:
        checks["arrow-rs"] = differs(mapped, rust)
        checks["memory"] = differs(mapped, memory)
        if own is not None:
            checks["pyarrow"] = differs(mapped, own)
    for out in outs:
        out.unlink(missing_ok=True)
    return checks


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("ours")
    p.add_argument("arrow_rs")
    p.add_argument("folder", type=Path)
    p.add_argument("--result", type=Path)
    p.add_argument("--show", action="store_true", help="every case's name")
    args = p.parse_args()
    todo = cases(args.folder) + long_cases(args.folder)
    with ThreadPoolExecutor(max_workers=2) as pool:
        done = list(pool.map(lambda x: judged(x[1], x[0], args), enumerate(todo)))
    passed, total, shown = Counter(), Counter(), 0
    for case, checks in zip(todo, done, strict=True):
        if args.show:
            print(case.name)
        for against, wrong in checks.items():
            key = f"{case.verb}, {'mapping and memory alike' if against == 'memory' else 'against ' + against}"
            total[key] += 1
            passed[key] += wrong is None
            if wrong is not None and shown < 40:
                shown += 1
                print(f"WRONG {case.name}: {against}: {wrong}")
    for key in total:
        print(f"{key}: {passed[key]} of {total[key]}")
    if args.result:
        commit = os.environ.get("PORT_COMMIT")
        record = {"date": datetime.date.today().isoformat(), **({"port_commit": commit} if commit else {}), "suite": f"generated columns, judged by arrow-rs 60.2.0 and pyarrow {pa.__version__}",
                  "sections": {k: {"passed": passed[k], "total": total[k]} for k in total}}
        args.result.write_text(json.dumps(record, indent=1) + "\n")
    print(f"{sum(passed.values())} of {sum(total.values())} checks agree, {len(todo)} cases")
    return 0 if passed == total else 1


if __name__ == "__main__":
    sys.exit(main())
