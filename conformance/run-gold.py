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
     and must find it equal to the gold file. This is the one step in which
     another implementation judges what we wrote.

The driver exits 3 for a case using something the package does not support;
such a case is reported as not covered, not as a failure. The runner exits 1
when any case fails.

Usage: run-gold.py ARROW_TESTING_DIR DRIVER [DIR ...]
  DIR defaults to every gold directory under the checkout.
"""

import gzip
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


def run_case(driver, gold_dir, case, work):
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
    return "pass", "" if same else "(no pyarrow: cross-check skipped)"


def main():
    if len(sys.argv) < 3:
        sys.exit(__doc__)
    root = Path(sys.argv[1]) / "data/arrow-ipc-stream/integration"
    driver = Path(sys.argv[2]).resolve()
    dirs = [root / d for d in sys.argv[3:]] or sorted(p for p in root.iterdir() if p.is_dir())
    counts = {"pass": 0, "not covered": 0, "FAIL": 0}
    with tempfile.TemporaryDirectory(prefix="cinch-arrow-gold-") as tmp:
        for gold_dir in dirs:
            cases = sorted(p.name[len("generated_"):-len(".json.gz")] for p in gold_dir.glob("generated_*.json.gz"))
            for case in cases:
                if not (gold_dir / f"generated_{case}.arrow_file").exists():
                    continue
                verdict, detail = run_case(driver, gold_dir, case, Path(tmp))
                counts[verdict] += 1
                print(f"{verdict:12} {gold_dir.name}/{case}  {detail}".rstrip())
    print(f"\n{counts['pass']} passed, {counts['not covered']} not covered, {counts['FAIL']} failed")
    sys.exit(1 if counts["FAIL"] else 0)


if __name__ == "__main__":
    main()
