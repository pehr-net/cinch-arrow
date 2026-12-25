//! `verbs VERB OUT DATA START LEN [OTHER START LEN]`: arrow-rs's answer to a case of
//! conformance/compute/judge.py, in the form verbs.cinch gives: `filter`, `take` and `slice` write
//! the columns to OUT, `aggregate` prints a line for each. Exit 0 answered, 1 refused.

use std::fs::File;
use std::process::ExitCode;
use std::sync::Arc;

use arrow_arith::aggregate::{max, min, sum, sum_checked};
use arrow_array::cast::AsArray;
use arrow_array::types::*;
use arrow_array::{downcast_integer_array, downcast_temporal_array, Array, ArrayRef, ArrowNativeTypeOp, ArrowNumericType, PrimitiveArray, RecordBatch};
use arrow_ipc::{reader::FileReader, writer::FileWriter};
use arrow_schema::{ArrowError, DataType, IntervalUnit, SchemaRef};
use arrow_select::take::TakeOptions;

fn open(name: &str, start: &str, len: &str) -> Result<RecordBatch, ArrowError> {
    let batch = FileReader::try_new(File::open(name).unwrap(), None)?.next().unwrap()?;
    let (start, len): (usize, usize) = (start.parse().unwrap(), len.parse().unwrap());
    if start.checked_add(len).is_none_or(|end| end > batch.num_rows()) {
        return Err(ArrowError::InvalidArgumentError("a slice past the end".into()));
    }
    Ok(batch.slice(start, len))
}

fn write(out: &str, schema: SchemaRef, columns: Vec<ArrayRef>) -> Result<(), ArrowError> {
    let batch = RecordBatch::try_new(schema.clone(), columns)?;
    let mut w = FileWriter::try_new(File::create(out).unwrap(), &schema)?;
    w.write(&batch)?;
    w.finish()
}

fn shown<N: ToString>(x: Option<N>) -> String {
    x.map_or("none".into(), |x| x.to_string())
}

/// A uint64's bits as an int64, as verbs.cinch prints them; every other integer as it is.
fn integers<T: ArrowNumericType>(a: &PrimitiveArray<T>) -> String
where
    T::Native: ArrowNativeTypeOp + Into<Wide>,
{
    let wide = |x: Option<T::Native>| shown(x.map(|x| x.into().0));
    let checked = sum_checked(a).map_or("refused".into(), wide);
    format!(" {} {} {} {}", wide(sum(a)), checked, wide(min(a)), wide(max(a)))
}

struct Wide(i64);
macro_rules! wide {
    ($($t:ty),*) => { $(impl From<$t> for Wide { fn from(x: $t) -> Wide { Wide(x as i64) } })* };
}
wide!(i8, i16, i32, i64, u8, u16, u32, u64);

fn floats<T: ArrowNumericType>(a: &PrimitiveArray<T>) -> String
where
    T::Native: Into<f64>,
{
    let bits = |x: Option<T::Native>| shown(x.map(|x| x.into().to_bits() as i64));
    format!(" {} {}", bits(min(a)), bits(max(a)))
}

fn totals(a: &dyn Array) -> String {
    downcast_integer_array!(
        a => integers(a),
        DataType::Float16 => floats(a.as_primitive::<Float16Type>()),
        DataType::Float32 => floats(a.as_primitive::<Float32Type>()),
        DataType::Float64 => floats(a.as_primitive::<Float64Type>()),
        DataType::Interval(IntervalUnit::YearMonth) => integers(a.as_primitive::<IntervalYearMonthType>()),
        t if t.is_temporal() => downcast_temporal_array!(
            a => integers(a),
            _ => String::new()
        ),
        _ => String::new()
    )
}

fn run(words: &[&str]) -> Result<(), ArrowError> {
    let (verb, out) = (words[0], words[1]);
    let batch = open(words[2], words[3], words[4])?;
    let schema = batch.schema();
    if verb == "aggregate" {
        for (i, a) in batch.columns().iter().enumerate() {
            println!("{i} {}{}", a.len() - a.logical_null_count(), totals(a));
        }
        return Ok(());
    }
    let columns = if verb == "slice" {
        batch.columns().to_vec()
    } else {
        let other: ArrayRef = Arc::clone(open(words[5], words[6], words[7])?.column(0));
        let answer = |a: &ArrayRef| match verb {
            "filter" => arrow_select::filter::filter(a, other.as_boolean()),
            _ => arrow_select::take::take(a, &other, Some(TakeOptions { check_bounds: true })),
        };
        batch.columns().iter().map(answer).collect::<Result<_, _>>()?
    };
    write(out, schema, columns)
}

fn main() -> ExitCode {
    let args: Vec<String> = std::env::args().skip(1).collect();
    match run(&args.iter().map(String::as_str).collect::<Vec<_>>()) {
        Ok(()) => ExitCode::SUCCESS,
        Err(e) => {
            println!("{e}");
            ExitCode::from(1)
        }
    }
}
