//! arrow-rs's side of compare.cinch, called through cinch-project's `crates` route: map the Arrow
//! IPC file at a path, read its record batches in place, and return the sum of every integer
//! column, null slots counting as zero, in wrapping 64-bit arithmetic. [`arrow_rs_sum`] reads as
//! arrow-rs does by default, every value checked; [`arrow_rs_sum_skip_validation`] turns that off.
//! pyarrow needs nothing here but [`cmp_python_start`], which starts the interpreter and imports
//! it, so a caller can leave that out of what it times. The crate is built with
//! `panic = "abort"`, so nothing unwinds into the caller.

// The clocks compare.cinch reads around each call: wall, thread CPU, process CPU.
pub mod clocks;

use std::sync::Arc;

use arrow_array::cast::AsArray;
use arrow_array::types::{Int8Type, Int16Type, Int32Type, Int64Type, UInt8Type, UInt16Type, UInt32Type, UInt64Type};
use arrow_array::{Array, ArrowPrimitiveType, PrimitiveArray};
use arrow_buffer::Buffer;
use arrow_ipc::convert::try_fb_to_schema;
use arrow_ipc::reader::{FileDecoder, read_footer_length};
use arrow_ipc::root_as_footer;
use arrow_schema::DataType;
use pyo3::prelude::*;

/// What a call returns when it cannot do its work.
pub const FAILED: i64 = i64::MIN;

/// Nanoseconds on the monotonic clock: the small Rust function that cinch-bindings' routes/calls.cinch times a call of.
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

/// The sum as a Rust program gets it from arrow-rs as it comes: `FileDecoder` checks every value.
pub fn arrow_rs_sum(path: &str) -> Result<i64, Box<dyn std::error::Error>> {
    sum_file(path, false)
}

/// The same with `with_skip_validation(true)`, for a file its reader trusts.
pub fn arrow_rs_sum_skip_validation(path: &str) -> Result<i64, Box<dyn std::error::Error>> {
    sum_file(path, true)
}

/// The file mapped, its batches decoded in place, each column summed.
fn sum_file(path: &str, skip_validation: bool) -> Result<i64, Box<dyn std::error::Error>> {
    let file = std::fs::File::open(path)?;
    // SAFETY: the file is not written while it is mapped, as for every reader here.
    let mmap = unsafe { memmap2::Mmap::map(&file)? };
    let buffer = Buffer::from(bytes::Bytes::from_owner(mmap));
    let trailer = buffer.len().checked_sub(10).ok_or("file too short")?;
    let footer_len = read_footer_length(buffer[trailer..].try_into()?)?;
    let footer = root_as_footer(&buffer[trailer - footer_len..trailer]).map_err(|e| e.to_string())?;
    let schema = try_fb_to_schema(footer.schema().ok_or("no schema")?)?;
    // SAFETY: compare.py wrote the file with pyarrow, and the checked run of the same file passed.
    let mut decoder = unsafe { FileDecoder::new(Arc::new(schema), footer.version()).with_skip_validation(skip_validation) };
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

/// Start CPython and import what compare.cinch calls of pyarrow. 0, or [`FAILED`] when it cannot be imported.
#[unsafe(no_mangle)]
pub extern "C" fn cmp_python_start() -> i64 {
    Python::attach(|py| {
        let found = ["pyarrow", "pyarrow.compute", "pyarrow.ipc"].iter().all(|m| py.import(*m).is_ok());
        if found { 0 } else { FAILED }
    })
}
