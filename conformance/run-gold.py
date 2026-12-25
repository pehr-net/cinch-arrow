#!/usr/bin/env python3
"""Run the Cinch Arrow driver against Arrow's gold integration files.

This is the gold-file half of `archery integration`, done without archery,
which has no Cinch tester. For every case in every gold directory of an
arrow-testing checkout (data/arrow-ipc-stream/integration/<dir>/), it:

  1. VALIDATE: the driver maps generated_<case>.arrow_file, written by an
     Arrow release, and compares it with generated_<case>.json.gz; then the
     same for generated_<case>.stream, the stream format of the same data.
     SUMS then requires every integer column's sum through the bulk kernel to
     equal its sum slot by slot. The gold files hold zero under every null
     slot, so this checks widths and signs, not masking.
  2. Round trip: JSON_TO_ARROW writes our own file from that JSON, then
     VALIDATE reads it back, and SUMS checks the kernel on it: our writer
     keeps the JSON's values under null slots, which tests the masking.
  3. Cross-check, when pyarrow imports: pyarrow (Arrow C++) reads our file
     and must find it equal to the gold file. With --arrow-rs CHECK, arrow-rs
     reads it too (conformance/arrow-rs, built on the VM), verifying its
     FlatBuffers, and must find it equal; CHECK then has arrow-rs write the
     same data and reports which pieces of metadata are byte-identical.
  4. With --writer OLD, another build of the driver (an earlier release's)
     writes the case's file from the JSON too, and this driver must read it
     back equal to the JSON: a file an earlier writer made stays readable.

VALUES then reads the gold file, its stream and our own file with every array's values checked, and
must answer as pyarrow's `validate(full=True)` does. Eight gold files hold dates that are not whole
days or decimals past their precision, which both refuse; reading them unchecked is step 1.

The gold files' batches hold at most 20 rows, fewer than the 64 slots of one
validity word, so they never reach the kernel's word loop. When pyarrow imports,
one more file does: every integer type in batches of 1,000 and 333 rows, the
values random over each type's whole range and kept under the null slots, one
column of each type with nulls and one without, and SUMS must hold on it.

The driver exits 3 for a case using something the package does not support;
such a case is reported as not covered, not as a failure. The runner exits 1
when any case fails.

Usage: run-gold.py [--writer OLD] [--arrow-rs CHECK [--show]] ARROW_TESTING_DIR DRIVER [DIR ...]
  DIR defaults to every gold directory under the checkout.
"""

import argparse
import datetime
import gzip
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

NOT_COVERED = 3


def run(driver, mode, json_path, arrow_path):
    """The driver's exit status and its output, for one mode."""
    done = subprocess.run(
        [str(driver), "--integration", f"--json={json_path}", f"--arrow={arrow_path}", f"--mode={mode}"],
        capture_output=True,
        text=True,
        check=False,
    )
    return done.returncode, (done.stdout + done.stderr).strip()


def pyarrow_equal(ours, gold):
    """None when pyarrow is absent, else whether it reads the files as equal."""
    try:
        import pyarrow.ipc as ipc  # noqa: PLC0415 - optional, only for the cross-check
    except ImportError:
        return None
    with ipc.open_file(ours) as a, ipc.open_file(gold) as b:
        return a.read_all().equals(b.read_all())


def pyarrow_valid(path):
    """None when pyarrow is absent, else whether it finds every value of the file or stream sound."""
    try:
        import pyarrow as pa  # noqa: PLC0415 - optional, as above
        import pyarrow.ipc as ipc  # noqa: PLC0415
    except ImportError:
        return None
    with (ipc.open_stream if path.suffix == ".stream" else ipc.open_file)(path) as f:
        table = f.read_all()
    try:
        table.validate(full=True)
    except pa.ArrowInvalid:
        return False
    return True


def run_case(driver, gold_dir, case, work, writer=None, arrow_rs=None, show=False):
    """One case: ('pass' | 'not covered' | 'FAIL', detail)."""
    json_path = work / f"{gold_dir.name}_{case}.json"
    with gzip.open(gold_dir / f"generated_{case}.json.gz") as src, json_path.open("wb") as dst:
        shutil.copyfileobj(src, dst)
    gold_arrow = gold_dir / f"generated_{case}.arrow_file"
    ours = work / f"{gold_dir.name}_{case}.arrow"

    status, out = run(driver, "VALIDATE", json_path, gold_arrow)
    if status == NOT_COVERED:
        return "not covered", out
    if status != 0:
        return "FAIL", f"gold VALIDATE: {out}"
    gold_stream = gold_dir / f"generated_{case}.stream"
    if gold_stream.exists():
        status, out = run(driver, "VALIDATE", json_path, gold_stream)
        if status != 0:
            return "FAIL", f"gold stream VALIDATE: {out}"
    status, out = run(driver, "SUMS", json_path, gold_arrow)
    if status != 0:
        return "FAIL", f"gold SUMS: {out}"
    status, out = run(driver, "JSON_TO_ARROW", json_path, ours)
    if status != 0:
        return "FAIL", f"JSON_TO_ARROW: {out}"
    status, out = run(driver, "VALIDATE", json_path, ours)
    if status != 0:
        return "FAIL", f"round-trip VALIDATE: {out}"
    status, out = run(driver, "SUMS", json_path, ours)
    if status != 0:
        return "FAIL", f"round-trip SUMS: {out}"
    same = pyarrow_equal(ours, gold_arrow)
    if same is False:
        return "FAIL", "pyarrow reads our file as different from the gold file"
    notes = [] if same else ["(no pyarrow: cross-check skipped)"]
    for path in (gold_arrow, gold_stream, ours) if same else ():
        if not path.exists():
            continue
        status, out = run(driver, "VALUES", json_path, path)
        if status not in (0, 2) or (status == 0) != pyarrow_valid(path):
            return "FAIL", f"VALUES of {path.name}: exit {status} {out}; pyarrow {'takes' if pyarrow_valid(path) else 'refuses'} it"
        if status and path == gold_arrow:
            notes.append(f"values refused, as by pyarrow: {out}")
    if arrow_rs:
        done = subprocess.run([str(arrow_rs), str(ours), str(gold_arrow), *(["--show"] if show else [])],
                              capture_output=True, text=True, check=False)
        if done.returncode != 0:
            return "FAIL", f"arrow-rs: {(done.stdout + done.stderr).strip()}"
        notes.append(done.stdout.strip())
    if writer:
        older = work / f"{gold_dir.name}_{case}.older.arrow"
        status, out = run(writer, "JSON_TO_ARROW", json_path, older)
        if status != 0:
            return "FAIL", f"--writer JSON_TO_ARROW: {out}"
        status, out = run(driver, "VALIDATE", json_path, older)
        if status != 0:
            return "FAIL", f"--writer's file VALIDATE: {out}"
    return "pass", "  ".join(notes)


def kernel_words(driver, work):
    """None without pyarrow, else SUMS on a file whose batches fill validity words:
    ('pass' | 'FAIL', detail)."""
    try:
        import numpy as np  # noqa: PLC0415 - optional, as pyarrow is
        import pyarrow as pa  # noqa: PLC0415
        import pyarrow.ipc as ipc  # noqa: PLC0415
    except ImportError:
        return None
    rng = np.random.default_rng(20261222)
    kinds = ["int8", "uint8", "int16", "uint16", "int32", "uint32", "int64", "uint64"]
    path = work / "kernel-words.arrow"
    batches = []
    for rows in (1000, 333):
        columns = []
        for kind in kinds:
            info = np.iinfo(kind)
            values = rng.integers(info.min, info.max, size=rows, dtype=kind, endpoint=True)
            values[:4] = [info.min, info.max, info.min, info.max]
            columns.append(pa.array(values, mask=rng.random(rows) < 0.3))
            columns.append(pa.array(values))
        batches.append(pa.record_batch(columns, names=[f"{k}-{n}" for k in kinds for n in ("nulls", "full")]))
    with ipc.new_file(str(path), batches[0].schema) as w:
        for batch in batches:
            w.write_batch(batch)
    status, out = run(driver, "SUMS", path, path)
    return ("pass", "") if status == 0 else ("FAIL", f"SUMS: {out}")


def main():
    ap = argparse.ArgumentParser(usage=__doc__.split("Usage: ")[1].split("\n")[0])
    ap.add_argument("--writer", type=Path, help="another driver build, whose files this one must read")
    ap.add_argument("--arrow-rs", type=Path, help="conformance/arrow-rs's program")
    ap.add_argument("--show", action="store_true", help="--arrow-rs prints each differing piece of metadata in hex")
    ap.add_argument("--result", type=Path, help="write the counts there, as conformance/result.json holds them")
    ap.add_argument("testing", type=Path)
    ap.add_argument("driver", type=Path)
    ap.add_argument("dirs", nargs="*")
    args = ap.parse_args()
    root = args.testing / "data/arrow-ipc-stream/integration"
    driver = args.driver.resolve()
    writer = args.writer and args.writer.resolve()
    arrow_rs = args.arrow_rs and args.arrow_rs.resolve()
    dirs = [root / d for d in args.dirs] or sorted(p for p in root.iterdir() if p.is_dir())
    counts = {"pass": 0, "not covered": 0, "FAIL": 0}
    sections = {}
    with tempfile.TemporaryDirectory(prefix="cinch-arrow-gold-") as tmp:
        for gold_dir in dirs:
            cases = sorted(p.name[len("generated_"):-len(".json.gz")] for p in gold_dir.glob("generated_*.json.gz"))
            for case in cases:
                if not (gold_dir / f"generated_{case}.arrow_file").exists():
                    continue
                verdict, detail = run_case(driver, gold_dir, case, Path(tmp), writer, arrow_rs, args.show)
                counts[verdict] += 1
                part = sections.setdefault(gold_dir.name, {"passed": 0, "total": 0})
                part["passed"] += verdict == "pass"
                part["total"] += 1
                print(f"{verdict:12} {gold_dir.name}/{case}  {detail}".rstrip())
        words = kernel_words(driver, Path(tmp))
    if words:
        print(f"{words[0]:12} kernel words  {words[1]}".rstrip())
    print(f"\n{counts['pass']} passed, {counts['not covered']} not covered, {counts['FAIL']} failed")
    if args.result:
        # the code the cases ran on; left out where the step was not given it
        commit = os.environ.get("PORT_COMMIT")
        args.result.write_text(json.dumps({
            "suite": "arrow-testing's gold integration files", "passed": counts["pass"], "total": sum(counts.values()),
            "date": datetime.date.today().isoformat(), **({"port_commit": commit} if commit else {}),
            "sections": sections}, indent=1) + "\n")
    sys.exit(1 if counts["FAIL"] or (words and words[0] == "FAIL") else 0)


if __name__ == "__main__":
    main()
