#!/usr/bin/env python3
"""Time cinch-arrow's mapped reader against Arrow C++ (pyarrow) on one file.

Reconnaissance, not a decision gate: it says how far Cinch's generated code is
from Arrow's own C++ on the same work, on one machine (the VM, 4 cores), for
one shape of data. Nothing chooses between them on this number yet.

The file: COLUMNS int64 columns of ROWS rows in batches of BATCH, every tenth
slot null, written uncompressed by pyarrow. Then, for each narrower type in
NARROW, a file of the same shape in that type, timed in the sum and slots modes
only: the kernel's per-width paths, signed and unsigned. Each side runs as its own process,
in these modes:

  scan   map the file and read its table in place, touching no values
  sum    scan, then add up every column, nulls as zero (Cinch: column-sum,
         the bulk kernel)
  slots  (Cinch) the same through column-sum-slots, slot by slot
  reader (Cinch) slot by slot through column-sum-reader, each array's mappings
         entered once
  values (Cinch) scan, then add up the values buffers, one checked read per
         value, nulls not masked
  bulk   (Cinch) the same, one loop of raw reads per buffer
  bulk64 (Cinch) as bulk, its loop counted in I64, not the Nat a
         termination proof needs

Cinch's time is its process's wall time less a `start` run's (1 to 2 ms).
pyarrow's is timed inside its process after its imports, which take some
150 ms and vary by more than the work itself. Each mode runs once to warm the
page cache, then REPEATS times; the median time and the peak resident memory
are reported. Both sides print the rows and the sum, which must agree.

Usage: run-bench.py CINCH_BENCH WORK_DIR
The file is written under WORK_DIR and removed when the run ends.
"""

import os
import statistics
import subprocess
import sys
import time
from pathlib import Path

# A batch is not a whole number of 64-slot validity words (999,999 = 15,624 x 64 + 63),
# so a kernel's word loop and its tail both run on every batch.
BATCH = 999_999
ROWS = 8 * BATCH
COLUMNS = 4
REPEATS = 7
# A narrower column type, and the values it holds: (i % modulus) - offset, so the
# signed types hold negatives and every value fits.
NARROW = {"int8": (200, 100), "uint16": (60_000, 0), "int32": (2_000_000, 1_000_000)}


def write_file(path, kind="int64"):
    import numpy as np  # noqa: PLC0415 - only the writer needs them
    import pyarrow as pa  # noqa: PLC0415
    import pyarrow.ipc as ipc  # noqa: PLC0415

    mask = np.arange(BATCH) % 10 == 9
    batches = [
        pa.record_batch(
            [column(np, pa, b, c, kind, mask) for c in range(COLUMNS)],
            names=[f"c{c}" for c in range(COLUMNS)],
        )
        for b in range(ROWS // BATCH)
    ]
    with ipc.new_file(str(path), batches[0].schema) as w:
        for batch in batches:
            w.write_batch(batch)


def column(np, pa, b, c, kind, mask):
    """Column `c` of batch `b`: int64 values below 1000, or a NARROW type's range."""
    i = np.arange(BATCH, dtype=np.int64) + b * BATCH + c
    if kind == "int64":
        return pa.array(i % 1000, mask=mask)
    modulus, offset = NARROW[kind]
    return pa.array(((i % modulus) - offset).astype(kind), mask=mask)


def pyarrow_side(mode, path):
    """The pyarrow half of a run: rows, sum and the seconds the work took."""
    import pyarrow as pa  # noqa: PLC0415
    import pyarrow.compute as pc  # noqa: PLC0415
    import pyarrow.ipc as ipc  # noqa: PLC0415

    began = time.perf_counter()
    with pa.memory_map(path) as source:
        table = ipc.open_file(source).read_all()
        total = sum(pc.sum(col).as_py() or 0 for col in table.columns) if mode == "sum" else 0
        print(table.num_rows, total, time.perf_counter() - began)


def timed(argv):
    """Wall seconds, peak RSS in MiB and output of one run."""
    began = time.perf_counter()
    child = subprocess.Popen(argv, stdout=subprocess.PIPE, text=True)
    out = child.stdout.read()
    _, status, usage = os.wait4(child.pid, 0)
    wall = time.perf_counter() - began
    if os.waitstatus_to_exitcode(status) != 0:
        sys.exit(f"{argv} exited {os.waitstatus_to_exitcode(status)}")
    return wall, usage.ru_maxrss / 1024, out.split()


def measure(argv, inner):
    """Median seconds, peak MiB and (rows, sum) over REPEATS runs; `inner`
    takes the time the run reports rather than its wall time."""
    timed(argv)
    runs = [timed(argv) for _ in range(REPEATS)]
    seconds = [float(r[2][2]) if inner else r[0] for r in runs]
    return statistics.median(seconds), max(r[1] for r in runs), tuple(runs[0][2][:2])


def main():
    if len(sys.argv) in (3, 4) and sys.argv[1] == "--write":
        write_file(sys.argv[2], *sys.argv[3:])
        return
    if len(sys.argv) == 4 and sys.argv[1] == "--pyarrow":
        pyarrow_side(sys.argv[2], sys.argv[3])
        return
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    cinch = sys.argv[1]
    path = Path(sys.argv[2]) / "bench.arrow"
    try:
        # Written by a child, so this process stays small: a child's peak RSS starts from its
        # parent's at the fork.
        subprocess.run([sys.executable, "-I", __file__, "--write", str(path)], check=True)
        size = path.stat().st_size / 2**20
        print(f"{COLUMNS} int64 columns x {ROWS:,} rows, {ROWS // BATCH} batches, 10% null: {size:.0f} MiB")
        start = measure([cinch, "start", str(path)], inner=False)[0]
        rows = []
        for mode in ("scan", "sum", "slots", "reader", "values", "bulk", "bulk64") + tuple(os.environ.get("LAB_MODES", "").split()):
            t, mib, out = measure([cinch, mode, str(path)], inner=False)
            rows.append(("cinch", mode, t - start, mib, out))
        for mode in ("scan", "sum"):
            t, mib, out = measure([sys.executable, "-I", __file__, "--pyarrow", mode, str(path)], inner=True)
            rows.append(("pyarrow", mode, t, mib, out))
        sums = {(side, mode): out for side, mode, _, _, out in rows}
        if not sums[("cinch", "sum")] == sums[("cinch", "slots")] == sums[("cinch", "reader")] == sums[("pyarrow", "sum")]:
            sys.exit(f"the sums disagree: cinch {sums[('cinch', 'sum')]}, cinch slots {sums[('cinch', 'slots')]}, "
                     f"cinch reader {sums[('cinch', 'reader')]}, pyarrow {sums[('pyarrow', 'sum')]}")
        print(f"cinch start-up {start * 1e3:.1f} ms; both sums read {sums[('cinch', 'sum')][0]} rows to "
              f"{sums[('cinch', 'sum')][1]}")
        print(f"{'side':8} {'mode':7} {'ms':>9} {'ns/slot':>8} {'peak MiB':>9}  sum")
        slots = ROWS * COLUMNS
        for side, mode, t, mib, out in rows:
            per = f"{t * 1e9 / slots:8.1f}" if mode != "scan" else f"{'':8}"
            print(f"{side:8} {mode:7} {t * 1e3:9.1f} {per} {mib:9.0f}  {out[1]}")
        ratio = {s: t for s, m, t, _, _ in rows if m == "sum"}
        print(f"sum, cinch / pyarrow: {ratio['cinch'] / ratio['pyarrow']:.0f}x")
        for kind in NARROW:
            narrow(cinch, path, kind, start)
    finally:
        path.unlink(missing_ok=True)


def narrow(cinch, path, kind, start):
    """Sum a file of `kind` columns: Cinch's kernel and slot reads against pyarrow."""
    subprocess.run([sys.executable, "-I", __file__, "--write", str(path), kind], check=True)
    t, _, out = measure([cinch, "sum", str(path)], inner=False)
    ts, _, outs = measure([cinch, "slots", str(path)], inner=False)
    tr, _, outr = measure([cinch, "reader", str(path)], inner=False)
    tp, _, outp = measure([sys.executable, "-I", __file__, "--pyarrow", "sum", str(path)], inner=True)
    if not out == outs == outr == outp:
        sys.exit(f"{kind}: the sums disagree: cinch {out}, cinch slots {outs}, cinch reader {outr}, pyarrow {outp}")
    slots = ROWS * COLUMNS
    print(f"{kind:8} sum to {out[1]}: cinch {(t - start) * 1e9 / slots:.1f} ns/slot, "
          f"slots {(ts - start) * 1e9 / slots:.1f}, reader {(tr - start) * 1e9 / slots:.1f}, pyarrow {tp * 1e9 / slots:.1f}")


if __name__ == "__main__":
    main()
