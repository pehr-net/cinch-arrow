#!/usr/bin/env python3
"""Run compare.cinch's executable on bench files and report each library's median.

The program times cinch-arrow, arrow-rs and pyarrow in its own process, each around one
sum that maps a file, reads its table and sums every column (compare.cinch); arrow-rs and
pyarrow twice, through cinch-project's routes and through competitors' hand-written shims
(`-shim`). This writes the files, run-bench.py's int64 file and one per narrower type, runs
the program on each, drops its first round as warm-up, and prints every library's median
time beside cinch-arrow's, and its ratio to it; for each shim, what the route costs beyond
it. Every sum must agree, or the run fails.

Reconnaissance, as run-bench.py's figures are: one machine, one shape of data.

Usage: compare.py COMPARE_EXE WORK_DIR
The files are written under WORK_DIR and removed when the run ends.
"""

import importlib.util
import statistics
import subprocess
import sys
from pathlib import Path

LIBRARIES = ["cinch-arrow", "arrow-rs", "pyarrow", "arrow-rs-shim", "pyarrow-shim"]


def bench_module():
    spec = importlib.util.spec_from_file_location("run_bench", Path(__file__).with_name("run-bench.py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def compare(exe, path):
    """Medians in ms per library, and the one sum they agree on."""
    out = subprocess.run([exe, str(path)], capture_output=True, text=True, check=False)
    if out.returncode:
        sys.exit(f"{exe} exited {out.returncode}: {out.stderr.strip()[-400:]}")
    times, sums = {n: [] for n in LIBRARIES}, set()
    for i, line in enumerate(out.stdout.split("\n")):
        if not line:
            continue
        name, ns, total = line.split()
        sums.add(int(total))
        if i >= len(LIBRARIES):  # the first round warms up
            times[name].append(int(ns) / 1e6)
    if len(sums) != 1:
        sys.exit(f"the libraries disagree on {path.name}: {out.stdout}")
    return {n: statistics.median(t) for n, t in times.items()}, sums.pop()


def main():
    exe, work = sys.argv[1], Path(sys.argv[2])
    work.mkdir(parents=True, exist_ok=True)
    bench = bench_module()
    print(f"{'file':8} {'library':13} {'median ms':>10} {'x cinch-arrow':>14}  sum")
    for kind in ["int64", *bench.NARROW]:
        path = work / f"compare-{kind}.arrow"
        try:
            bench.write_file(path, kind)
            medians, total = compare(exe, path)
        finally:
            path.unlink(missing_ok=True)
        for name in LIBRARIES:
            ratio = medians[name] / medians["cinch-arrow"]
            print(f"{kind:8} {name:13} {medians[name]:10.3f} {ratio:14.2f}  {total}", flush=True)
        for name in LIBRARIES:
            if name.endswith("-shim"):
                route = name.removesuffix("-shim")
                print(f"{kind:8} {route} route - shim: {medians[route] - medians[name]:+.3f} ms", flush=True)


if __name__ == "__main__":
    main()
