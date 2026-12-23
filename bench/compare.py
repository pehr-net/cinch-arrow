#!/usr/bin/env python3
"""Run compare.cinch's executable on bench files, report each library's median, and write the record.

The program times cinch-arrow, arrow-rs and pyarrow in its own process, each around one
sum that maps a file, reads its table and sums every column (compare.cinch); arrow-rs and
pyarrow twice, through cinch-project's routes and through competitors' hand-written shims
(`-shim`). This writes the files, run-bench.py's int64 file and one per narrower type, runs
the program on each, drops its first round as warm-up, and prints every library's median
time beside cinch-arrow's, and its ratio to it; for each shim, what the route costs beyond
it. Every sum must agree, or the run fails.

With --record, it also writes the run's record (portbench/README.md): the context and every
measured round of every library, one case per file, `sum/<type>`. portbench/render.py makes
the report and the README's speed section from it.

Usage: compare.py COMPARE_EXE WORK_DIR [--record PATH --machine NAME --compiler-tree DIR
                                         [--patches DIR] [--port-commit C] [--source REPO=C]...
                                         --opt N --lto KIND]
The files are written under WORK_DIR and removed when the run ends.
"""

import argparse
import importlib.util
import statistics
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))  # python3 -I leaves the script's directory off sys.path
import record  # noqa: E402 - bench/record.py, a copy of portbench/record.py

LIBRARIES = ["cinch-arrow", "arrow-rs", "pyarrow", "arrow-rs-shim", "pyarrow-shim"]
WARMUP = 1


def implementations():
    """What each name in LIBRARIES is, for the record."""
    arrow = record.crate_version(HERE.parent / "routes" / "crates" / "Cargo.lock", "arrow-ipc")
    pyarrow = record.dist_version("pyarrow")
    return {
        "cinch-arrow": {"role": "cinch", "package": "cinch-arrow", "version": None, "via": "column-sum, the bulk kernel"},
        "arrow-rs": {"role": "rust", "package": "arrow-ipc", "version": arrow,
                     "via": "cinch-project's crates route to competitors' arrow_rs_sum"},
        "pyarrow": {"role": "python", "package": "pyarrow", "version": pyarrow,
                    "via": "cinch-project's pypi route: memory_map, ipc.open_file, read_all, compute.sum"},
        "arrow-rs-shim": {"role": "rust", "package": "arrow-ipc", "version": arrow, "variant": "C-ABI shim",
                          "via": "competitors' hand-written cmp_arrow_rs_sum"},
        "pyarrow-shim": {"role": "python", "package": "pyarrow", "version": pyarrow, "variant": "C-ABI shim",
                         "via": "competitors' cmp_pyarrow_sum, CPython embedded by pyo3"},
    }


def bench_module():
    spec = importlib.util.spec_from_file_location("run_bench", HERE / "run-bench.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def compare(exe, path, case):
    """Medians in ms per library, the one sum they agree on, and the measured samples."""
    out = subprocess.run([exe, str(path)], capture_output=True, text=True, check=False)
    if out.returncode:
        sys.exit(f"{exe} exited {out.returncode}: {out.stderr.strip()[-400:]}")
    times, sums, samples = {n: [] for n in LIBRARIES}, set(), []
    for i, line in enumerate(out.stdout.split("\n")):
        if not line:
            continue
        name, ns, total = line.split()
        sums.add(int(total))
        rnd = i // len(LIBRARIES) - WARMUP
        if rnd >= 0:  # the first round warms up
            times[name].append(int(ns) / 1e6)
            samples.append((case, name, rnd, int(ns), int(total)))
    if len(sums) != 1:
        sys.exit(f"the libraries disagree on {path.name}: {out.stdout}")
    return {n: statistics.median(t) for n, t in times.items()}, sums.pop(), samples


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("exe")
    ap.add_argument("work", type=Path)
    ap.add_argument("--record", type=Path, help="write the run's record here")
    ap.add_argument("--machine", help="the VM's name, as conf.HOST_GROUPS gives it")
    ap.add_argument("--compiler-tree", help="the Stage 3 tree compare.cinch was built with")
    ap.add_argument("--patches", help="the directory of patches that tree was built with")
    ap.add_argument("--port-commit", help="the port's commit, as the workstation read it")
    ap.add_argument("--source", action="append", default=[], metavar="REPO=COMMIT",
                    help="another repository the build read and its commit (repeatable)")
    ap.add_argument("--opt", type=int, default=2)
    ap.add_argument("--lto", default="thin")
    args = ap.parse_args()
    args.work.mkdir(parents=True, exist_ok=True)
    bench = bench_module()
    if args.record:
        ctx = record.context(
            "cinch-arrow", args.machine, args.exe, record.compiler(args.compiler_tree, args.patches),
            {"opt": args.opt, "lto": args.lto, "driver": "cinch-project"}, implementations(), WARMUP,
            "the Cinch runtime's monotonic clock (cinch_clock_monotonic_ns) around one call",
            port_commit=args.port_commit, sources=dict(s.split("=", 1) for s in args.source),
            upstreams=record.upstreams(HERE.parent / "upstream.json"),
            notes=(f"Each case maps an Arrow IPC file of {bench.COLUMNS} columns of {bench.ROWS:,} rows "
                   f"in batches of {bench.BATCH:,}, a tenth null, reads its table in place and sums "
                   f"every column, nulls as zero. The answer is that sum."))
    print(f"{'file':8} {'library':13} {'median ms':>10} {'x cinch-arrow':>14}  sum")
    samples, rounds = [], 0
    for kind in ["int64", *bench.NARROW]:
        path = args.work / f"compare-{kind}.arrow"
        try:
            bench.write_file(path, kind)
            medians, total, got = compare(args.exe, path, f"sum/{kind}")
        finally:
            path.unlink(missing_ok=True)
        samples += got
        rounds = max(rounds, 1 + max(r for _, _, r, _, _ in got))
        for name in LIBRARIES:
            ratio = medians[name] / medians["cinch-arrow"]
            print(f"{kind:8} {name:13} {medians[name]:10.3f} {ratio:14.2f}  {total}", flush=True)
        for name in LIBRARIES:
            if name.endswith("-shim"):
                route = name.removesuffix("-shim")
                print(f"{kind:8} {route} route - shim: {medians[route] - medians[name]:+.3f} ms", flush=True)
    if args.record:
        record.write(args.record, ctx, samples, rounds)
        print(f"record: {args.record}", flush=True)


if __name__ == "__main__":
    main()
