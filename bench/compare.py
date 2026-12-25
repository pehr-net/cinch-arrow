#!/usr/bin/env python3
"""Run compare.cinch's executable on bench files, report each library's median, and write the record.

The program times cinch-arrow, arrow-rs and pyarrow in its own process, each around one
sum that maps a file, reads its table and sums every column (compare.cinch), all three
checking the file as far as `--read` says:

  checked          every value: cinch-arrow's ipc-read-buf, arrow-rs as it comes, pyarrow with
                   validate(full=True). The headline; its record is the bench `compare`.
  skip-validation  no values: cinch-arrow's ipc-read-skip-validation, arrow-rs with with_skip_validation(true),
                   pyarrow as it comes. Its record is the bench `compare-skip-validation`.

This writes the files, run-bench.py's int64 file and one per narrower type, runs the program on
each, drops its first round as warm-up, and prints every library's median time beside
cinch-arrow's, and its ratio to it. Every sum must agree, or the run fails.

With --record, it also writes the run's record (portbench/README.md): the context and every
measured round of every library, one case per file, `checked/sum-<type>` or `skip-validation/sum-<type>`,
and what each library checks (checks.json). portbench/render.py makes
the report and the README's speed section from it.

Usage: compare.py COMPARE_EXE WORK_DIR [--read checked|skip-validation] [--rounds N]
                  [--record PATH --machine NAME [--host NAME] --compiler-tree DIR [--patches DIR]
                   [--port-commit C] [--source REPO=C]... --opt N --lto KIND]
The files are written under WORK_DIR and removed when the run ends.
"""

import argparse
import importlib.util
import os
import statistics
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))  # python3 -I leaves the script's directory off sys.path
import record  # noqa: E402 - bench/record.py, a copy of portbench/record.py

LIBRARIES = ["cinch-arrow", "arrow-rs", "pyarrow"]
WARMUP = 1
# Separate launches of the program are the method's independent unit (portbench/README.md, "Integrity").
LAUNCHES = 10


def implementations(read):
    """What each name in LIBRARIES is, for the record."""
    checked = read == "checked"
    # arrow-rs builds in the profile of the crates route's manifest. pyarrow is the distribution's package
    # (python3-pyarrow), whose build flags we have not read.
    crates = HERE.parent / "routes" / "crates"
    return {
        "cinch-arrow": {"role": "cinch", "package": "cinch-arrow", "version": None,
                        "via": f"{'ipc-read-buf' if checked else 'ipc-read-skip-validation'}, then column-sum, the bulk kernel",
                        "build": {"opt_level": 2, "lto": "thin"}},
        "arrow-rs": {"role": "rust", "package": "arrow-ipc", "version": record.crate_version(crates / "Cargo.lock", "arrow-ipc"),
                     "build": record.cargo_profile(crates / "Cargo.toml"),
                     "via": "cinch-project's crates route: FileDecoder"
                            f"{', every value checked, its default' if checked else ' with with_skip_validation(true)'}"},
        "pyarrow": {"role": "python", "package": "pyarrow", "version": record.dist_version("pyarrow"),
                    "via": "cinch-project's pypi route: memory_map, ipc.open_file, read_all, "
                           f"{'validate(full=True), ' if checked else ''}compute.sum"},
    }


def bench_module():
    spec = importlib.util.spec_from_file_location("run_bench", HERE / "run-bench.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def compare(exe, read, path, case, rounds=None, launch=0):
    """The one sum the libraries agree on, and the measured samples of one launch of the
    program, each named as portbench's record.py takes them."""
    env = {**os.environ, **({"PORTBENCH_ROUNDS": str(rounds)} if rounds else {})}
    out = subprocess.run([exe, read, str(path)], capture_output=True, text=True, check=False, env=env)
    if out.returncode:
        sys.exit(f"{exe} exited {out.returncode}: {out.stderr.strip()[-400:]}")
    sums, samples = set(), []
    for i, line in enumerate(out.stdout.split("\n")):
        if not line:
            continue
        name, ns, thread, process, cpu0, cpu1, total = line.split()
        sums.add(int(total))
        rnd = i // len(LIBRARIES) - WARMUP
        if rnd >= 0:  # each launch's first round warms up
            samples.append({"case": case, "implementation": name, "round": rnd, "ns": int(ns), "answer": int(total),
                            "cpu_time": int(thread), "process_cpu_time": int(process),
                            "cpus": (int(cpu0), int(cpu1)), "launch": launch})
    if len(sums) != 1:
        sys.exit(f"the libraries disagree on {path.name}: {out.stdout}")
    return sums.pop(), samples


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("exe")
    ap.add_argument("work", type=Path)
    ap.add_argument("--read", choices=("checked", "skip-validation"), default="checked",
                    help="how far every library checks the file (default checked)")
    ap.add_argument("--record", type=Path, help="write the run's record here")
    ap.add_argument("--machine", help="the VM's name, as conf.HOST_GROUPS gives it")
    ap.add_argument("--host", help="the physical machine the VM runs on, which the VM cannot see")
    ap.add_argument("--launches", type=int, default=LAUNCHES,
                    help=f"times the program is launched on each file, cycling through them (default {LAUNCHES})")
    ap.add_argument("--rounds", type=int, help="rounds per file, the warm-up included (default: compare.cinch's 21)")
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
    kinds = ["int64", *bench.NARROW]
    paths = {kind: args.work / f"compare-{kind}.arrow" for kind in kinds}
    samples, totals = [], {}
    try:
        for kind, path in paths.items():
            bench.write_file(path, kind)
        # The context is made once the files are written, so the run it describes (its steal
        # and the machine's other work) is the launches alone.
        if args.record:
            ctx = record.context(
                "cinch-arrow", args.machine, args.exe, record.compiler(args.compiler_tree, args.patches),
                {"opt": args.opt, "lto": args.lto, "driver": "cinch-project"}, implementations(args.read), WARMUP,
                "portbench's clocks (clocks.rs) around one call: CLOCK_MONOTONIC as real_time, the calling "
                "thread's CPU time as cpu_time, the process's as process_cpu_time",
                port_commit=args.port_commit, sources=dict(s.split("=", 1) for s in args.source), host=args.host,
                upstreams=record.upstreams(HERE.parent / "upstream.json"),
                notes=(f"Each case maps an Arrow IPC file of {bench.COLUMNS} columns of {bench.ROWS:,} rows "
                       f"in batches of {bench.BATCH:,}, a tenth null, reads its table in place and sums "
                       f"every column, nulls as zero. The answer is that sum. "
                       f"{'Every library checks every value of the file first.' if args.read == 'checked' else 'No library checks the values of the file.'}"))
            if args.read != "checked":
                ctx["bench"] = "compare-skip-validation"
        # Launches cycle through the files, so a slow spell of the machine spreads over every case.
        for launch in range(args.launches):
            for kind, path in paths.items():
                totals[kind], got = compare(args.exe, args.read, path, f"{args.read}/sum-{kind}", args.rounds, launch)
                samples += got
    finally:
        for path in paths.values():
            path.unlink(missing_ok=True)
    rounds = 1 + max(s["round"] for s in samples)
    print(f"{'file':8} {'library':13} {'median ms':>10} {'x cinch-arrow':>14}  sum")
    for kind in kinds:
        medians = {n: statistics.median(s["ns"] / 1e6 for s in samples
                                        if s["case"] == f"{args.read}/sum-{kind}" and s["implementation"] == n) for n in LIBRARIES}
        for name in LIBRARIES:
            ratio = medians[name] / medians["cinch-arrow"]
            print(f"{kind:8} {name:13} {medians[name]:10.3f} {ratio:14.2f}  {totals[kind]}", flush=True)
    if args.record:
        inputs = {f"{args.read}/sum-{kind}": dict.fromkeys(LIBRARIES, "verified" if args.read == "checked" else "trusted") for kind in kinds}
        record.write(args.record, ctx, samples, rounds, inputs)
        print(f"record: {args.record}", flush=True)


if __name__ == "__main__":
    main()
