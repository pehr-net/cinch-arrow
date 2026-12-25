"""Files whose sizes no writer should state, read by cinch-arrow, arrow-rs and pyarrow.

    malformed.py OURS ARROW_RS CASES

OURS is read-file.cinch built with the codecs, ARROW_RS conformance/arrow-rs's checker, CASES a
directory malformed.cinch wrote its files to, with their names in CASES/names. To those this adds
files pyarrow writes and one stated size in each then changed, near 2^63 or to where a product
wraps to the true size. Every reader runs in a process of its own, held to 4 GiB of address space.

Prints a line a file: what each reader did. `read` and `refused` are answers; `killed` is a
signal, a panic or an abort. Exit 1 when cinch-arrow reads a changed file or is killed, or does
not read an unchanged one. Compressed files are then read at limits on what they decode to: at
their true total, one byte under it, and, for a small file of 1.25 GiB, at the default. The other two readers are reported, not judged.
"""
import io
import resource
import struct
import subprocess
import sys
import tempfile
from pathlib import Path

ROWS = 4099     # a value that stands nowhere else in the metadata
TOP = 1 << 63
PYARROW = """
import sys, pyarrow as pa
try:
    t = pa.ipc.open_file(pa.memory_map(sys.argv[1])).read_all()
    try:
        t.validate(full=True)
    except pa.ArrowInvalid as e:
        print('read, then validate() refuses:', str(e).splitlines()[0]); sys.exit(3)
    print('read,', t.num_rows, 'rows')
except (pa.ArrowException, OSError, MemoryError) as e:
    print('refused:', str(e).splitlines()[0]); sys.exit(1)
"""


def written(compression=None):
    import pyarrow as pa  # noqa: PLC0415 - only the writer needs it

    out = io.BytesIO()
    batch = pa.record_batch([pa.array(range(ROWS), pa.int64())], names=['x'])
    options = pa.ipc.IpcWriteOptions(compression=compression)
    with pa.ipc.new_file(out, batch.schema, options=options) as w:
        w.write_batch(batch)
    return out.getvalue()


def block(file):
    """Where the footer's one record batch Block stands, and its offset, metadata and body lengths."""
    end = len(file) - 10
    start = end - struct.unpack_from('<i', file, end)[0]
    for at in range(start, end - 23, 4):
        off, meta, pad, body = struct.unpack_from('<qiiq', file, at)
        if pad == 0 and 8 <= off < start and 0 < meta < start and 0 < body < start and off + meta + body <= start \
                and file[off:off + 4] == b'\xff' * 4:
            return at, off, meta, body
    raise ValueError('no record batch block')


def put(file, at, fmt, value):
    whole = bytearray(file)
    struct.pack_into(fmt, whole, at, value)
    return bytes(whole)


def places(file, value, start, end):
    """Every 8-byte place in file[start:end] that holds `value`."""
    want = struct.pack('<q', value)
    return [i for i in range(start, end - 7, 4) if file[i:i + 8] == want]


def changed():
    """(name, file, whether it must be read), each changed file differing from one that reads. None
    where either answer is sound: a file states a body's length twice, and a reader may use one."""
    plain = written()
    yield 'as written', plain, True
    at, off, meta, body = block(plain)
    for what, where, fmt, values in (
            ('block offset', at, '<q', (TOP - 8, -8, -TOP, TOP - meta)),
            ('block metadata length', at + 8, '<i', ((1 << 31) - 8, -8)),
            ('block body length', at + 16, '<q', (TOP - 8, -8, TOP - off - meta))):
        for v in values:
            yield f'{what} {v}', put(plain, where, fmt, v), False
    lengths = places(plain, ROWS, off, off + meta)
    if len(lengths) != 2:
        raise ValueError(f'the row count stands in {len(lengths)} places')
    for v in (1 << 61, (1 << 61) + ROWS, TOP - 1, -1, ROWS + 1):
        both = plain
        for i in lengths:
            both = put(both, i, '<q', v)
        yield f'batch and column of {v}', both, False
        for k, i in enumerate(lengths):
            yield f'length {v} in place {k + 1} of 2', put(plain, i, '<q', v), False
    # The message's own body length, then the values Buffer's: its offset, 0, stands before it.
    stated = places(plain, 8 * ROWS, off, off + meta)
    if len(stated) != 2 or plain[stated[1] - 8:stated[1]] != bytes(8):
        raise ValueError(f'the body length stands in {len(stated)} places')
    for v in (TOP - 8, -8, 1 << 40):
        yield f'buffer length {v}', put(plain, stated[1], '<q', v), False
        yield f'buffer offset {v}', put(plain, stated[1] - 8, '<q', v), False
        yield f'message body length {v}, the block unchanged', put(plain, stated[0], '<q', v), None
    for codec in ('lz4', 'zstd'):
        packed = written(codec)
        yield f'{codec} as written', packed, True
        _, off, meta, body = block(packed)
        here = places(packed, 8 * ROWS, off + meta, off + meta + body)
        for v in (1 << 62, TOP - 1, 1 << 33, 8 * ROWS + 8, -2):
            yield f'{codec} buffer stated as {v} bytes', put(packed, here[0], '<q', v), False


def table(codec, columns):
    """A file of one batch of `columns`, named by their place."""
    import pyarrow as pa  # noqa: PLC0415 - only the writer needs it

    out = io.BytesIO()
    batch = pa.record_batch(columns, names=[f'c{i}' for i in range(len(columns))])
    with pa.ipc.new_file(out, batch.schema, options=pa.ipc.IpcWriteOptions(compression=codec)) as w:
        w.write_batch(batch)
    return out.getvalue()


def totals():
    """(name, file, limit or None, what read-file must print first)."""
    import pyarrow as pa  # noqa: PLC0415

    ints = pa.array([7] * ROWS, pa.int64())
    words = pa.DictionaryArray.from_arrays(pa.array(([0, 1] * ROWS)[:ROWS], pa.int32()),
                                           pa.array(['a' * 4096, 'b' * 4096], pa.binary(4096)))
    zeros = pa.Array.from_buffers(pa.int64(), 1 << 23, [None, pa.py_buffer(bytes(64 << 20))])
    for codec in ('lz4', 'zstd'):
        # three columns of 8 bytes a row; then a dictionary of two values and 4-byte indices
        for what, columns, total in (('three columns', [ints] * 3, 24 * ROWS),
                                     ('a dictionary', [words], 8192 + 4 * ROWS)):
            file = table(codec, columns)
            yield f'{codec} {what} at its total', file, total, 'read'
            yield f'{codec} {what} one byte under', file, total - 1, f'refused: decodes to more than {total - 1}'
            yield f'{codec} {what} at 0', file, 0, 'refused: decodes to more than 0'
        yield f'{codec} 1.25 GiB of zeros', table(codec, [zeros] * 20), None, f'refused: decodes to more than {1 << 30}'
    yield 'plain at 0', written(), 0, 'read'


def limited():
    resource.setrlimit(resource.RLIMIT_AS, (4 << 30, 4 << 30))
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))


def judged(argv, *args):
    try:
        ran = subprocess.run([*argv, *args], capture_output=True, text=True, errors='replace', timeout=60,
                             check=False, preexec_fn=limited)
    except subprocess.TimeoutExpired:
        return 'killed', 'no answer in 60 s'
    said = (ran.stdout.strip() or ran.stderr.strip() or '-').splitlines()[0][:110]
    how = {0: 'read', 1: 'refused', 3: 'read'}.get(ran.returncode, 'killed')
    return how, said if how != 'killed' else f'exit {ran.returncode}: {said}'


def main():
    ours, arrow_rs, cases = sys.argv[1:4]
    readers = {'cinch': [ours], 'arrow-rs': [arrow_rs, '--read'], 'pyarrow': [sys.executable, '-I', '-c', PYARROW]}
    files = [(name, (Path(cases) / f).read_bytes(), False)
             for f, name in (line.split(' ', 1) for line in (Path(cases) / 'names').read_text().splitlines())]
    files += changed()
    wrong = 0
    with tempfile.TemporaryDirectory(dir=cases) as tmp:
        for name, data, good in files:
            path = Path(tmp) / 'case.arrow'
            path.write_bytes(data)
            got = {who: judged(argv, str(path)) for who, argv in readers.items()}
            ok = got['cinch'][0] in (['read'] if good else ['refused'] if good is False else ['read', 'refused'])
            wrong += not ok
            differ = '' if len({how for how, _ in got.values()}) == 1 else '  DIFFER'
            print(f'{"ok   " if ok else "WRONG"} {name}{differ}')
            for who, (how, said) in got.items():
                print(f'        {who:8} {how:7} {said}')
        for name, data, limit, want in totals():
            path.write_bytes(data)
            how, said = judged([ours], str(path), *([] if limit is None else [str(limit)]))
            ok = said.startswith(want) and how == want.split(':')[0]
            wrong += not ok
            print(f'{"ok   " if ok else "WRONG"} {name}, a file of {len(data):,} bytes: {how} {said}')
    print(f'{len(files)} files and the limits, {wrong} wrong')
    return 1 if wrong else 0


if __name__ == '__main__':
    sys.exit(main())
