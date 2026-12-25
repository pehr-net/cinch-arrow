//! `arrow-rs-check OURS GOLD [--show]`: arrow-rs reads OURS, a file cinch-arrow wrote, and
//! GOLD, the gold file of the same data, and they must be equal (when arrow-rs cannot read
//! GOLD, as with a big-endian or compressed one in this build, only OURS must read); then arrow-rs writes OURS's data itself,
//! and the FlatBuffers metadata of the two files is compared piece by piece. Prints one line,
//! `metadata: S of N pieces byte-identical (...)`, naming those that differ. Exit 0 when
//! arrow-rs read OURS as equal to GOLD; the metadata comparison informs and never fails.
//! `arrow-rs-check --read PATH` reads one file alone: exit 0 read, 1 refused.
//! `--show` prints each differing piece of both files in hex, ours first.

use std::io::Cursor;
use std::process::ExitCode;

use arrow_array::RecordBatch;
use arrow_ipc::reader::FileReader;
use arrow_ipc::writer::{FileWriter, IpcWriteOptions};
use arrow_ipc::MetadataVersion;

fn read_all(bytes: &[u8]) -> Result<(arrow_schema::SchemaRef, Vec<RecordBatch>), String> {
    let reader = FileReader::try_new(Cursor::new(bytes), None).map_err(|e| e.to_string())?;
    let schema = reader.schema();
    let batches = reader.collect::<Result<Vec<_>, _>>().map_err(|e| e.to_string())?;
    Ok((schema, batches))
}

fn le32(b: &[u8], at: usize) -> usize {
    u32::from_le_bytes(b[at..at + 4].try_into().unwrap()) as usize
}

/// The message metadata at `at` (an 8-byte prefix, then the flatbuffer and its padding).
fn message(b: &[u8], at: usize) -> &[u8] {
    let len = le32(b, at + 4);
    &b[at + 8..at + 8 + len]
}

/// Each piece of metadata, named: the schema message, each footer block's message, the footer.
fn pieces(b: &[u8]) -> Vec<(String, Vec<u8>)> {
    let n = b.len();
    let footer_len = le32(b, n - 10);
    let footer = &b[n - 10 - footer_len..n - 10];
    // The schema message follows the magic, after any padding a writer adds to it.
    let first = (8..n).step_by(8).find(|&at| le32(b, at) == 0xFFFF_FFFF).expect("schema message");
    let mut out = vec![("schema".to_string(), message(b, first).to_vec())];
    let f = arrow_ipc::root_as_footer(footer).expect("footer");
    for (kind, blocks) in [("dictionary", f.dictionaries()), ("batch", f.recordBatches())] {
        for (i, block) in blocks.into_iter().flatten().enumerate() {
            out.push((format!("{kind} {i}"), message(b, block.offset() as usize).to_vec()));
        }
    }
    out.push(("footer".to_string(), footer.to_vec()));
    out
}

fn hex(b: &[u8]) -> String {
    b.chunks(16)
        .enumerate()
        .map(|(i, c)| format!("{:5}: {}", i * 16, c.iter().map(|x| format!("{x:02x}")).collect::<Vec<_>>().join(" ")))
        .collect::<Vec<_>>()
        .join("\n")
}

fn main() -> ExitCode {
    let args: Vec<String> = std::env::args().collect();
    if args.len() == 3 && args[1] == "--read" {
        return match read_all(&std::fs::read(&args[2]).expect("PATH")) {
            Ok((_, batches)) => {
                println!("read, {} rows", batches.iter().map(|b| b.num_rows()).sum::<usize>());
                ExitCode::SUCCESS
            }
            Err(e) => {
                println!("refused: {e}");
                ExitCode::from(1)
            }
        };
    }
    let show = args.len() == 4 && args[3] == "--show";
    if args.len() != 3 && !show {
        eprintln!("usage: arrow-rs-check OURS GOLD [--show]");
        return ExitCode::from(2);
    }
    let ours = std::fs::read(&args[1]).expect("OURS");
    let gold = std::fs::read(&args[2]).expect("GOLD");
    let (schema, batches) = match read_all(&ours) {
        Ok(x) => x,
        Err(e) => {
            println!("arrow-rs cannot read our file: {e}");
            return ExitCode::from(1);
        }
    };
    // Columns and rows, not whole batches: a batch's schema carries field metadata a writer
    // may lay out differently without the data differing.
    let compared = match read_all(&gold) {
        Ok((_, gold_batches)) => {
            let same_data = batches.len() == gold_batches.len()
                && batches.iter().zip(&gold_batches).all(|(x, y)| x.num_rows() == y.num_rows() && x.columns() == y.columns());
            if !same_data {
                println!("arrow-rs reads our file as different from the gold file");
                return ExitCode::from(1);
            }
            ""
        }
        Err(_) => "arrow-rs reads ours, not the gold file; ",
    };
    let mut theirs = Vec::new();
    {
        // At cinch-arrow's alignment, 8, which the format allows; arrow-rs's own default, 64,
        // pads every message and buffer further and would hide the FlatBuffers behind padding.
        let options = IpcWriteOptions::try_new(8, false, MetadataVersion::V5).expect("options");
        let mut w = FileWriter::try_new_with_options(&mut theirs, &schema, options).expect("writer");
        for b in &batches {
            w.write(b).expect("write");
        }
        w.finish().expect("finish");
    }
    let (a, b) = (pieces(&ours), pieces(&theirs));
    let same = a.iter().zip(&b).filter(|(x, y)| x.1 == y.1).count();
    let differ: Vec<&str> = a.iter().zip(&b).filter(|(x, y)| x.1 != y.1).map(|(x, _)| x.0.as_str()).collect();
    let extra = if a.len() == b.len() { String::new() } else { format!(", arrow-rs wrote {} pieces", b.len()) };
    if show {
        for ((name, x), (_, y)) in a.iter().zip(&b).filter(|(x, y)| x.1 != y.1) {
            println!("{name}, ours, {} bytes:\n{}", x.len(), hex(x));
            println!("{name}, arrow-rs, {} bytes:\n{}", y.len(), hex(y));
        }
    }
    println!("{compared}metadata: {same} of {} pieces byte-identical{extra}{}", a.len(),
             if differ.is_empty() { String::new() } else { format!(" (differ: {})", differ.join(", ")) });
    ExitCode::SUCCESS
}
