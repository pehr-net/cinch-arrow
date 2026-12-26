"""The long route cases of cinch-arrow.cinch, written by pyarrow into conformance/routes: valid files of half a
million bytes and more, made of Arrow's smallest items, so that a step that keeps stack for each one shows.

    long-cases.py       writes the three files and prints what pyarrow makes of each integer column's sum
"""
import pathlib

import pyarrow as pa
import pyarrow.compute as pc

ROUTES = pathlib.Path(__file__).resolve().parent / 'routes'
OPTIONS = pa.ipc.IpcWriteOptions(compression=None)
ROWS, BATCHES, COLUMNS = 150_000, 3_000, 4_000

# Rows: a letter or a null, and a byte or a null, one row in ten null.
rows = pa.record_batch({'text': pa.array([None if i % 10 == 3 else chr(97 + i % 26) for i in range(ROWS)]),
                        'byte': pa.array([None if i % 10 == 7 else i % 251 - 125 for i in range(ROWS)], pa.int8())})
FILES = {
    'long-rows': [rows],
    'long-batches': [pa.record_batch({'x': pa.array([i % 100], pa.int8())}) for i in range(BATCHES)],
    'long-columns': [pa.record_batch([pa.array([i % 100], pa.int8()) for i in range(COLUMNS)], names=[str(i) for i in range(COLUMNS)])],
}
for name, batches in FILES.items():
    path = ROUTES / f'{name}.bin'
    with pa.OSFile(str(path), 'wb') as f, pa.ipc.new_file(f, batches[0].schema, options=OPTIONS) as w:
        for b in batches:
            w.write_batch(b)
    table = pa.ipc.open_file(path).read_all()
    table.validate(full=True)
    total = sum(pc.sum(c).as_py() or 0 for c in table.columns if pa.types.is_integer(c.type))
    print(f'{name}.bin: {path.stat().st_size} bytes, sum {total}, pyarrow {pa.__version__}')
