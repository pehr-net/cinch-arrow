//! The libraries cinch-arrow competes with, called from Cinch through the C ABI.
//!
//! Each workload is one C function, implemented once per library, with one contract
//! that cinch-arrow's own implementation keeps too:
//!
//! `*_sum(path, path_len) -> i64`: map the Arrow IPC file whose path is the `path_len`
//! bytes at `path`, read its record batches in place, and return the sum of every
//! integer column, null slots counting as zero, in wrapping 64-bit arithmetic. On any
//! failure, [`FAILED`].
//!
//! [`cmp_arrow_rs_sum`] is arrow-rs, [`cmp_pyarrow_sum`] pyarrow through CPython
//! embedded in the caller's process. These C-ABI functions are written by hand, one per
//! call; a Cinch program reaches the same libraries without them through cinch-project's
//! `crates` and `pypi` routes (compare.cinch times both ways), which call
//! [`arrow_rs_sum`] and pyarrow's own functions as declared. [`cmp_python_start`] starts the interpreter and
//! imports pyarrow, so a caller can leave that out of what it times; [`cmp_now_ns`] is
//! the clock every side is timed by. The crate is built with `panic = "abort"`, so
//! nothing unwinds into the caller.

// The clocks compare.cinch reads around each call: wall, thread CPU, process CPU.
pub mod clocks;

use std::ffi::CStr;
use std::sync::{Arc, OnceLock};

use arrow_array::cast::AsArray;
use arrow_array::types::{Int8Type, Int16Type, Int32Type, Int64Type, UInt8Type, UInt16Type, UInt32Type, UInt64Type};
use arrow_array::{Array, ArrowPrimitiveType, PrimitiveArray};
use arrow_buffer::Buffer;
use arrow_ipc::convert::try_fb_to_schema;
use arrow_ipc::reader::{FileDecoder, read_footer_length};
use arrow_ipc::root_as_footer;
use arrow_schema::DataType;
use pyo3::prelude::*;
use pyo3::types::PyModule;

/// What a `*_sum` returns when the file cannot be mapped or read.
pub const FAILED: i64 = i64::MIN;

/// Nanoseconds on the monotonic clock, the one each side is timed by.
#[unsafe(no_mangle)]
pub extern "C" fn cmp_now_ns() -> i64 {
    let mut t = std::mem::MaybeUninit::<libc_timespec>::uninit();
    // SAFETY: clock_gettime writes a timespec through a valid pointer.
    unsafe { clock_gettime(CLOCK_MONOTONIC, t.as_mut_ptr()) };
    // SAFETY: clock_gettime with CLOCK_MONOTONIC cannot fail on Linux.
    let t = unsafe { t.assume_init() };
    t.tv_sec * 1_000_000_000 + t.tv_nsec
}

#[repr(C)]
struct libc_timespec {
    tv_sec: i64,
    tv_nsec: i64,
}
const CLOCK_MONOTONIC: i32 = 1;
unsafe extern "C" {
    fn clock_gettime(clock: i32, t: *mut libc_timespec) -> i32;
}

/// The path a caller passed, or None when it is not a valid UTF-8 path.
fn path_arg(path: *const u8, len: i64) -> Option<String> {
    if path.is_null() || len < 0 {
        return None;
    }
    // SAFETY: the caller passes `len` readable bytes at `path`, held for the call.
    let bytes = unsafe { std::slice::from_raw_parts(path, len as usize) };
    std::str::from_utf8(bytes).ok().map(str::to_owned)
}

/// arrow-rs: the file mapped, its batches decoded in place, each column summed.
#[unsafe(no_mangle)]
pub extern "C" fn cmp_arrow_rs_sum(path: *const u8, path_len: i64) -> i64 {
    path_arg(path, path_len).and_then(|p| arrow_rs_sum(&p).ok()).unwrap_or(FAILED)
}

/// arrow-rs's sum as a Rust program calls it, the contract above with the error kept.
/// compare.cinch calls it through cinch-project's `crates` route, beside the C-ABI
/// [`cmp_arrow_rs_sum`] written by hand.
pub fn arrow_rs_sum(path: &str) -> Result<i64, Box<dyn std::error::Error>> {
    let file = std::fs::File::open(path)?;
    // SAFETY: the file is not written while it is mapped, as for every reader here.
    let mmap = unsafe { memmap2::Mmap::map(&file)? };
    let buffer = Buffer::from(bytes::Bytes::from_owner(mmap));
    let trailer = buffer.len().checked_sub(10).ok_or("file too short")?;
    let footer_len = read_footer_length(buffer[trailer..].try_into()?)?;
    let footer = root_as_footer(&buffer[trailer - footer_len..trailer]).map_err(|e| e.to_string())?;
    let schema = try_fb_to_schema(footer.schema().ok_or("no schema")?)?;
    let mut decoder = FileDecoder::new(Arc::new(schema), footer.version());
    for block in footer.dictionaries().iter().flatten() {
        let len = block.bodyLength() as usize + block.metaDataLength() as usize;
        decoder.read_dictionary(block, &buffer.slice_with_length(block.offset() as usize, len))?;
    }
    let mut total = 0i64;
    for block in footer.recordBatches().iter().flatten() {
        let len = block.bodyLength() as usize + block.metaDataLength() as usize;
        let batch = decoder
            .read_record_batch(block, &buffer.slice_with_length(block.offset() as usize, len))?
            .ok_or("missing batch")?;
        for column in batch.columns() {
            total = total.wrapping_add(column_sum(column.as_ref()));
        }
    }
    Ok(total)
}

/// One integer column's sum, nulls as zero. An int64 column goes through arrow-rs's
/// sum kernel, the call a user makes. A narrower one is widened first by arrow-rs's own
/// `unary`, into a new int64 array with the same nulls, since the kernel sums in the
/// column's own type and would overflow it.
fn column_sum(a: &dyn Array) -> i64 {
    fn widened<T: ArrowPrimitiveType>(a: &PrimitiveArray<T>) -> i64
    where
        T::Native: Into<i64>,
    {
        arrow_arith::aggregate::sum(&a.unary::<_, Int64Type>(|v| v.into())).unwrap_or(0)
    }
    match a.data_type() {
        DataType::Int64 => arrow_arith::aggregate::sum(a.as_primitive::<Int64Type>()).unwrap_or(0),
        DataType::Int8 => widened(a.as_primitive::<Int8Type>()),
        DataType::Int16 => widened(a.as_primitive::<Int16Type>()),
        DataType::Int32 => widened(a.as_primitive::<Int32Type>()),
        DataType::UInt8 => widened(a.as_primitive::<UInt8Type>()),
        DataType::UInt16 => widened(a.as_primitive::<UInt16Type>()),
        DataType::UInt32 => widened(a.as_primitive::<UInt32Type>()),
        DataType::UInt64 => arrow_arith::aggregate::sum(a.as_primitive::<UInt64Type>()).unwrap_or(0) as i64,
        _ => 0,
    }
}

/// The Python side: what a pyarrow user writes for the same workload.
const PYARROW: &CStr = cr#"
import pyarrow as pa
import pyarrow.compute as pc
import pyarrow.ipc as ipc

def sum_file(path):
    with pa.memory_map(path) as source:
        table = ipc.open_file(source).read_all()
        return sum(pc.sum(col).as_py() or 0 for col in table.columns)
"#;

static PYARROW_MODULE: OnceLock<Option<Py<PyModule>>> = OnceLock::new();

fn pyarrow_module(py: Python<'_>) -> Option<&'static Py<PyModule>> {
    PYARROW_MODULE
        .get_or_init(|| PyModule::from_code(py, PYARROW, c"cinch_arrow_pyarrow.py", c"cinch_arrow_pyarrow").ok().map(Bound::unbind))
        .as_ref()
}

/// Start CPython and import pyarrow. 0, or [`FAILED`] when pyarrow cannot be imported.
#[unsafe(no_mangle)]
pub extern "C" fn cmp_python_start() -> i64 {
    Python::attach(|py| if pyarrow_module(py).is_some() { 0 } else { FAILED })
}

/// pyarrow: `pa.memory_map`, `ipc.open_file(...).read_all()`, `pc.sum` per column.
#[unsafe(no_mangle)]
pub extern "C" fn cmp_pyarrow_sum(path: *const u8, path_len: i64) -> i64 {
    let Some(path) = path_arg(path, path_len) else { return FAILED };
    Python::attach(|py| {
        let module = pyarrow_module(py)?;
        let sum = module.bind(py).getattr("sum_file").ok()?.call1((path,)).ok()?;
        // Python's int is exact; the contract wraps, as Cinch's I64 does.
        sum.extract::<i128>().ok().map(|v| v as i64)
    })
    .unwrap_or(FAILED)
}
