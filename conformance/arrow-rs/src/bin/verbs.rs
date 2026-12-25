//! `verbs VERB OUT DATA START LEN [OTHER START LEN]`: arrow-rs's answer to a case of
//! conformance/compute/judge.py, in the form verbs.cinch gives: `filter`, `take` and `slice` write
//! the columns to OUT, and so do the comparisons, of each column with the one row of OTHER's column
//! beside it, and the boolean verbs; `aggregate` prints a line for each; `filter_table` answers for
//! every batch of DATA. Exit 0 answered, 1 refused.

use std::fs::File;
use std::process::ExitCode;
use std::sync::Arc;

use arrow_arith::aggregate::{max, min, sum, sum_checked};
use arrow_arith::boolean;
use arrow_array::cast::AsArray;
use arrow_array::types::*;
use arrow_array::{downcast_integer_array, downcast_temporal_array, Array, ArrayRef, ArrowNativeTypeOp, ArrowNumericType, PrimitiveArray, RecordBatch, Scalar};
use arrow_ipc::{reader::FileReader, writer::FileWriter};
use arrow_ord::cmp;
use arrow_schema::{ArrowError, DataType, Field, IntervalUnit, Schema, SchemaRef, TimeUnit};
use arrow_select::take::TakeOptions;

fn open(name: &str, start: &str, len: &str) -> Result<RecordBatch, ArrowError> {
    let batch = FileReader::try_new(File::open(name).unwrap(), None)?.next().unwrap()?;
    let (start, len): (usize, usize) = (start.parse().unwrap(), len.parse().unwrap());
    if start.checked_add(len).is_none_or(|end| end > batch.num_rows()) {
        return Err(ArrowError::InvalidArgumentError("a slice past the end".into()));
    }
    Ok(batch.slice(start, len))
}

/// Every batch of DATA with the rows whose first column is above OTHER's one value; the rows kept, and
/// the last column's count and float64 sum, each batch's added in the file's order.
fn filter_table(out: &str, data: &str, low: &RecordBatch) -> Result<(), ArrowError> {
    let reader = FileReader::try_new(File::open(data).unwrap(), None)?;
    let schema = reader.schema();
    let mut w = FileWriter::try_new(File::create(out).unwrap(), &schema)?;
    let (mut rows, mut valid, mut total) = (0, 0, 0.0);
    for batch in reader {
        let batch = batch?;
        let mask = cmp::gt(batch.column(0), &Scalar::new(low.column(0).clone()))?;
        let kept = arrow_select::filter::filter_record_batch(&batch, &mask)?;
        let last = kept.columns().last().unwrap().as_primitive::<Float64Type>();
        rows += kept.num_rows();
        valid += last.len() - last.null_count();
        total += sum(last).unwrap_or(0.0);
        w.write(&kept)?;
    }
    println!("{rows} {valid} {}", total.to_bits() as i64);
    w.finish()
}

/// Every batch of DATA with the columns at the places OTHER lists.
fn project(out: &str, data: &str, places: &RecordBatch) -> Result<(), ArrowError> {
    let places: Vec<usize> = places.column(0).as_primitive::<Int64Type>().values().iter().map(|&i| i as usize).collect();
    let reader = FileReader::try_new(File::open(data).unwrap(), None)?;
    let mut w = FileWriter::try_new(File::create(out).unwrap(), &reader.schema().project(&places)?)?;
    for batch in reader {
        w.write(&batch?.project(&places)?)?;
    }
    w.finish()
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

/// The sum of a float64 alone, which is the one verbs.cinch has.
fn floats<T: ArrowNumericType>(a: &PrimitiveArray<T>) -> String
where
    T::Native: Into<f64>,
{
    let bits = |x: Option<T::Native>| shown(x.map(|x| x.into().to_bits() as i64));
    let total = if *a.data_type() == DataType::Float64 { bits(sum(a)) } else { "refused".into() };
    format!(" {total} {} {}", bits(min(a)), bits(max(a)))
}

fn totals(a: &dyn Array) -> String {
    downcast_integer_array!(
        a => integers(a),
        DataType::Float16 => floats(a.as_primitive::<Float16Type>()),
        DataType::Float32 => floats(a.as_primitive::<Float32Type>()),
        DataType::Float64 => floats(a.as_primitive::<Float64Type>()),
        DataType::Interval(IntervalUnit::YearMonth) => integers(a.as_primitive::<IntervalYearMonthType>()),
        DataType::Duration(TimeUnit::Second) => integers(a.as_primitive::<DurationSecondType>()),
        DataType::Duration(TimeUnit::Millisecond) => integers(a.as_primitive::<DurationMillisecondType>()),
        DataType::Duration(TimeUnit::Microsecond) => integers(a.as_primitive::<DurationMicrosecondType>()),
        DataType::Duration(TimeUnit::Nanosecond) => integers(a.as_primitive::<DurationNanosecondType>()),
        t if t.is_temporal() => downcast_temporal_array!(
            a => integers(a),
            _ => String::new()
        ),
        _ => String::new()
    )
}

fn run(words: &[&str]) -> Result<(), ArrowError> {
    let (verb, out) = (words[0], words[1]);
    if verb == "project" {
        return project(out, words[2], &open(words[5], words[6], words[7])?);
    }
    if verb == "filter_table" {
        return filter_table(out, words[2], &open(words[5], words[6], words[7])?);
    }
    let batch = open(words[2], words[3], words[4])?;
    let schema = batch.schema();
    if verb == "aggregate" {
        for (i, a) in batch.columns().iter().enumerate() {
            println!("{i} {}{}", a.len() - a.logical_null_count(), totals(a));
        }
        return Ok(());
    }
    let flags = |columns: Vec<ArrayRef>| {
        let fields: Vec<Field> = schema.fields().iter().map(|f| Field::new(f.name(), DataType::Boolean, true)).collect();
        write(out, Arc::new(Schema::new(fields)), columns)
    };
    if verb == "not" {
        return flags(batch.columns().iter().map(|a| Ok(Arc::new(boolean::not(a.as_boolean())?) as ArrayRef)).collect::<Result<_, ArrowError>>()?);
    }
    if !matches!(verb, "slice" | "filter" | "take") {
        let other = open(words[5], words[6], words[7])?;
        let answer = |(a, b): (&ArrayRef, &ArrayRef)| -> Result<ArrayRef, ArrowError> {
            let one = || Scalar::new(b.clone());
            Ok(Arc::new(match verb {
                "eq" => cmp::eq(a, &one())?,
                "neq" => cmp::neq(a, &one())?,
                "lt" => cmp::lt(a, &one())?,
                "lt_eq" => cmp::lt_eq(a, &one())?,
                "gt" => cmp::gt(a, &one())?,
                "gt_eq" => cmp::gt_eq(a, &one())?,
                "and" => boolean::and(a.as_boolean(), b.as_boolean())?,
                "or" => boolean::or(a.as_boolean(), b.as_boolean())?,
                "and_kleene" => boolean::and_kleene(a.as_boolean(), b.as_boolean())?,
                "or_kleene" => boolean::or_kleene(a.as_boolean(), b.as_boolean())?,
                _ => return Err(ArrowError::InvalidArgumentError("no such verb".into())),
            }))
        };
        return flags(batch.columns().iter().zip(other.columns()).map(answer).collect::<Result<_, _>>()?);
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
