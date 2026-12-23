#!/usr/bin/env python3
"""Time bench.cinch as each compiler built it, against pyarrow, in one interleaved run.

The same program, `bench.cinch` at `--opt 2`, built by every compiler a user might reach
(the Rust seed at the pin, the seed with our parked speed patches, Stage 3 with the least of
the patch series that builds cinch-arrow, Stage 3 with the whole series), each its own
executable. Every round runs every implementation once per case, in an order rotated by one
each round, so drift on the VM falls on all of them alike. A compiler whose build failed is
recorded as not built, with the reason, and timed in nothing.

The files are run-bench.py's: COLUMNS columns of ROWS rows in batches of BATCH, every tenth
slot null, written by pyarrow, one file at a time (about 250 MiB) and removed after its
rounds. Cases, one column width each:

  start-up/int64   bench's `start`: process start-up, which every other Cinch case also pays
  sum/WIDTH        column-sum, the bulk kernel, nulls masked (int64, int8, uint16, int32);
                   pyarrow.compute.sum over the same columns
  slots/int64      column-sum-slots, slot by slot through `arr-int`
  reader/int64     column-sum-reader, slot by slot, each array's mappings entered once
  values/int64     the values buffers, one `rd-i64` per value, nulls not masked
  bulk/int64       the same through `buf-sum-i64`, one loop per buffer

A Cinch case's time is its process's wall time less that implementation's median start-up
(1 to 2 ms); pyarrow's is timed inside its process after its imports, as run-bench.py does.
ROUNDS rounds, the first a warm-up left out. Writes a portbench record (the maintainers' tooling's
portbench/README.md) whose implementations each name their own compiler.

Usage:
  compilers.py WORK --record PATH --machine M --port-commit C [--source NAME=COMMIT]... [--bench NAME]
      --cinch KEY LABEL TREE PATCHES EXE_OR_FAILED [--cinch ...] --main KEY
LABEL names the implementation (its column); a KEY beginning `seed` marks the Rust seed's build.
EXE_OR_FAILED is the executable, or `failed:LOG` naming the failed build's log. The
implementation --main names is the one the others are compared with; it carries no variant.
"""

import argparse
import importlib.util
import os
import statistics
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import record  # noqa: E402 - bench/record.py, beside this file; -I leaves the directory off sys.path

_spec = importlib.util.spec_from_file_location("run_bench", HERE / "run-bench.py")
rb = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(rb)

ROUNDS = 21
# Most CPUs, on average, that work other than this run may keep busy, before it and during it
# (portbench's reviewed method: a run is timed only on a quiet chatg).
QUIET_CPUS = 1.0
# Largest share of CPU time the hypervisor may steal, likewise.
QUIET_STEAL = 0.01
BUSY = ("user", "nice", "system", "irq", "softirq")
# Each file's cases: (case, bench mode, whether pyarrow does the same work).
FILES = {
    "int64": [("start-up", "start", False), ("sum", "sum", True), ("slots", "slots", False),
              ("reader", "reader", False), ("values", "values", False), ("bulk", "bulk", False)],
    **{kind: [("sum", "sum", True)] for kind in rb.NARROW},
}
PYARROW = "pyarrow"


def run(argv):
    """Wall nanoseconds and stdout of one run, or None and the reason when it failed."""
    began = time.perf_counter_ns()
    done = subprocess.run(argv, capture_output=True, text=True, check=False)
    wall = time.perf_counter_ns() - began
    if done.returncode:
        tail = (done.stderr or done.stdout).strip().splitlines()[-1:] or [""]
        return None, f"exit {done.returncode}: {tail[0][:200]}"
    return wall, done.stdout.split()


def cpu_ticks():
    """The machine's CPU ticks so far by kind, from /proc/stat's first line."""
    kinds = ("user", "nice", "system", "idle", "iowait", "irq", "softirq", "steal")
    line = Path("/proc/stat").read_text().splitlines()[0].split()[1:]
    return dict(zip(kinds, map(int, line), strict=False))


def busy_seconds():
    """The machine's busy CPU seconds so far."""
    t = cpu_ticks()
    return sum(t[k] for k in BUSY) / os.sysconf("SC_CLK_TCK")


def steal_share(t0):
    """Share of all CPU ticks since snapshot `t0` that the hypervisor stole."""
    t = cpu_ticks()
    total = sum(t.values()) - sum(t0.values())
    return (t["steal"] - t0["steal"]) / total if total else 0.0


def own_seconds():
    """CPU seconds this process and the children it waited for have used."""
    t = os.times()
    return t.user + t.system + t.children_user + t.children_system


def others_busy(began, busy0, own0):
    """CPUs kept busy on average since `began` by anything but this run."""
    return max(0.0, (busy_seconds() - busy0 - (own_seconds() - own0)) / (time.monotonic() - began))


def failure_reason(log):
    """The lines of a failed build's log that say why: its first error and what follows."""
    lines = Path(log).read_text(errors="replace").splitlines()
    first = next((i for i, line in enumerate(lines) if "error" in line.lower()), max(len(lines) - 6, 0))
    return " ".join(line.strip() for line in lines[first:first + 6] if line.strip())[:600]


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("work", type=Path)
    ap.add_argument("--record", required=True)
    ap.add_argument("--machine", required=True)
    ap.add_argument("--port-commit")
    ap.add_argument("--source", action="append", default=[], metavar="NAME=COMMIT")
    ap.add_argument("--cinch", action="append", nargs=5, required=True,
                    metavar=("KEY", "LABEL", "TREE", "PATCHES", "EXE_OR_FAILED"))
    ap.add_argument("--main", required=True, help="the implementation the others are compared with")
    ap.add_argument("--rounds", type=int, default=ROUNDS)
    ap.add_argument("--bench", default="compilers", help="the record's bench name (compilers, speed-patches)")
    ap.add_argument("--host", help="the physical machine the VM runs on, which the VM cannot see")
    args = ap.parse_args()

    # Each implementation is named by its label, which heads its column; NAME only says which is
    # the seed's (seed-*) and which is --main.
    impls, exes, main_name = {}, {}, None
    for key, name, tree, patches, exe in args.cinch:
        seed = key.startswith("seed")
        impl = {"role": "cinch", "package": "cinch-arrow", "via": "bench.cinch, its own process",
                "compiler": record.compiler(tree, patches if patches != "-" else None,
                                            name=f"Cinch {'Rust seed' if seed else 'Stage 3'}"),
                "build": {"opt_level": 2} if seed else {"opt_level": 2, "lto": "thin"}}
        if key == args.main:
            main_name = name
        else:
            impl["variant"] = name
        if exe.startswith("failed:"):
            impl["built"] = False
            impl["reason"] = failure_reason(exe.removeprefix("failed:"))
        else:
            exes[name] = exe
        impls[name] = impl
    if main_name not in exes:
        sys.exit(f"{args.main}, the implementation compared with, did not build")
    impls[PYARROW] = {"role": "python", "package": "pyarrow", "version": record.dist_version("pyarrow"),
                      "via": "pyarrow.compute.sum in its own process, timed after its imports"}

    began, busy0, own0, ticks0 = time.monotonic(), busy_seconds(), own_seconds(), cpu_ticks()
    time.sleep(10)
    before, steal_before = others_busy(began, busy0, own0), steal_share(ticks0)
    if before > QUIET_CPUS or steal_before >= QUIET_STEAL:
        sys.exit(f"not quiet: other work {before:.2f} CPUs (limit {QUIET_CPUS}), steal "
                 f"{steal_before:.2%} (under {QUIET_STEAL:.0%}); not timed")
    print(f"quiet: other work {before:.2f} CPUs, steal {steal_before:.2%} over 10 s", flush=True)
    began, busy0, own0, ticks0 = time.monotonic(), busy_seconds(), own_seconds(), cpu_ticks()
    # Made before the first timed round: record.write() reads the machine's CPU ticks and this
    # process's own CPU time from here to its writing, and judges the run by them.
    ctx = record.context(
        "cinch-arrow", args.machine, " ".join(sorted(set(exes.values()))), impls[main_name]["compiler"],
        {"opt": 2, "lto": "per implementation", "driver": "seed `cinch build --opt-level 2`; Stage 3 through cinch-project --opt 2 (ThinLTO)"},
        impls, 1, "time.perf_counter_ns around each process (Cinch, less its start-up); pyarrow inside its process",
        notes="Each compiler builds the same bench.cinch. Cinch times are process wall time less the "
              "implementation's median start-up. ",
        port_commit=args.port_commit, sources=dict(s.split("=", 1) for s in args.source), host=args.host,
        upstreams=record.upstreams(HERE.parent / "upstream.json"))
    ctx["bench"] = args.bench

    args.work.mkdir(parents=True, exist_ok=True)
    path = args.work / "bench.arrow"
    raw = []   # (case, impl, round, ns, answer)
    skipped = {}
    names = [*exes, PYARROW]
    try:
        for kind, cases in FILES.items():
            subprocess.run([sys.executable, "-I", str(HERE / "run-bench.py"), "--write", str(path),
                            *([] if kind == "int64" else [kind])], check=True)
            print(f"{kind}: {path.stat().st_size / 2**20:.0f} MiB, {args.rounds} rounds", flush=True)
            for r in range(args.rounds):
                order = names[r % len(names):] + names[:r % len(names)]
                for case, mode, py in cases:
                    for name in order:
                        if (f"{case}/{kind}", name) in skipped:
                            continue
                        if name == PYARROW:
                            if not py:
                                continue
                            ns, out = run([sys.executable, "-I", str(HERE / "run-bench.py"), "--pyarrow", mode, str(path)])
                            if ns is not None:
                                ns, out = round(float(out[2]) * 1e9), out[:2]
                        else:
                            ns, out = run([exes[name], mode, str(path)])
                        if ns is None:
                            skipped[(f"{case}/{kind}", name)] = out
                            print(f"  {case}/{kind} {name}: {out}; left out of this case", flush=True)
                            continue
                        # The answer is the sum (rows are the same in every case); start-up prints none.
                        raw.append((f"{case}/{kind}", name, r, ns, int(out[1]) if len(out) > 1 else 0))
            path.unlink()
    finally:
        path.unlink(missing_ok=True)

    during, steal_during = others_busy(began, busy0, own0), steal_share(ticks0)
    print(f"quiet: other work {during:.2f} CPUs, steal {steal_during:.2%} during the run", flush=True)
    # Each Cinch implementation's start-up, a median over the measured rounds, comes off its other cases.
    start = {n: statistics.median(ns for c, i, r, ns, _ in raw if c == "start-up/int64" and i == n and r > 0)
             for n in exes}
    # A case an implementation failed in any round is left out for it whole, so every case's
    # implementations have the same rounds.
    samples = [(c, i, r - 1, ns if i == PYARROW or c.startswith("start-up") else ns - start[i], a)
               for c, i, r, ns, a in raw if r > 0 and (c, i) not in skipped]
    # A round no longer than start-up says the case is too short to time this way: refuse rather
    # than write a time that is noise.
    if short := sorted({(c, i) for c, i, _, ns, _ in samples if ns <= 0}):
        sys.exit(f"cases no longer than start-up, not timed: {short}")
    for (case, name), why in skipped.items():
        print(f"not timed: {case} {name}: {why}")

    ctx["notes"] += "; ".join(f"{c} {n} not timed: {w}" for (c, n), w in skipped.items())
    ctx["quiet"] = {"limit_cpus": QUIET_CPUS, "others_cpus_before": round(before, 3),
                    "others_cpus_during": round(during, 3),
                    "steal_limit": QUIET_STEAL, "steal_before": round(steal_before, 4),
                    "steal_during": round(steal_during, 4),
                    "held": during <= QUIET_CPUS and steal_during < QUIET_STEAL}
    record.write(args.record, ctx, samples, args.rounds - 1)
    print(f"record: {args.record}; start-up medians: " + ", ".join(f"{n} {v / 1e6:.2f} ms" for n, v in start.items()))


if __name__ == "__main__":
    main()
