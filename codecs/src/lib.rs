//! Decompression of Arrow IPC buffers, called from Cinch (`arrow/compress.cinch`)
//! through the C ABI.
//!
//! One function, [`cinch_arrow_decompress`], decodes one buffer of a compressed
//! Arrow body, an LZ4 frame or a Zstandard frame (BodyCompression's codecs),
//! into memory the caller allocated at exactly the uncompressed length the
//! buffer's prefix states. Any other decoded length is an error, so a caller
//! that gets 0 back holds a buffer whose every byte was written here.
//!
//! The codecs are the maintained pure-Rust crates, lz4_flex and ruzstd; the
//! code here is only the boundary: argument checks, exact-length decoding and
//! error codes. The crate is built with `panic = "abort"`, so nothing unwinds
//! into the caller.

use std::io::{ErrorKind, Read};

/// BodyCompression codec LZ4_FRAME.
pub const LZ4_FRAME: u32 = 0;
/// BodyCompression codec ZSTD.
pub const ZSTD: u32 = 1;

/// Decoded, and exactly `dst_len` bytes long.
pub const OK: i64 = 0;
/// A codec number other than the two above.
pub const UNKNOWN_CODEC: i64 = -1;
/// A negative length, or a null pointer with a nonzero length.
pub const BAD_ARGUMENT: i64 = -2;
/// The input is not a valid frame of the codec, or its checksum does not match.
pub const CORRUPT: i64 = -3;
/// The input decodes to fewer than `dst_len` bytes.
pub const TOO_SHORT: i64 = -4;
/// The input decodes to more than `dst_len` bytes.
pub const TOO_LONG: i64 = -5;

/// Decode `src_len` bytes at `src` with `codec` into exactly `dst_len` bytes
/// at `dst`. Returns [`OK`] or one of the negative codes above; on an error,
/// what `dst` holds is unspecified.
///
/// Lengths are `i64` and pointers machine words, as Cinch passes them.
///
/// # Safety
///
/// `src` must be readable for `src_len` bytes and `dst` writable for
/// `dst_len` bytes, the two must not overlap, and neither may change while
/// the call runs. Either pointer may be null when its length is zero.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn cinch_arrow_decompress(
    codec: u32,
    src: *const u8,
    src_len: i64,
    dst: *mut u8,
    dst_len: i64,
) -> i64 {
    let (Ok(src_len), Ok(dst_len)) = (usize::try_from(src_len), usize::try_from(dst_len)) else {
        return BAD_ARGUMENT;
    };
    if (src.is_null() && src_len != 0) || (dst.is_null() && dst_len != 0) {
        return BAD_ARGUMENT;
    }
    let input: &[u8] = if src_len == 0 {
        &[]
    } else {
        // SAFETY: non-null, and readable for src_len bytes by the contract.
        unsafe { std::slice::from_raw_parts(src, src_len) }
    };
    let output: &mut [u8] = if dst_len == 0 {
        &mut []
    } else {
        // SAFETY: non-null, writable for dst_len bytes and not aliased by the contract.
        unsafe { std::slice::from_raw_parts_mut(dst, dst_len) }
    };
    let decoded = match codec {
        LZ4_FRAME => lz4_frame(input, output),
        ZSTD => zstd(input, output),
        _ => Err(UNKNOWN_CODEC),
    };
    match decoded {
        Ok(()) => OK,
        Err(code) => code,
    }
}

/// Decode LZ4 frames (one or more, back to back) into exactly `output`. The
/// frame checksums lz4_flex verifies are verified by reading to the end.
pub fn lz4_frame(input: &[u8], output: &mut [u8]) -> Result<(), i64> {
    let mut decoder = lz4_flex::frame::FrameDecoder::new(input);
    let mut filled = 0;
    while filled < output.len() {
        match decoder.read(&mut output[filled..]) {
            Ok(0) => return Err(TOO_SHORT),
            Ok(n) => filled += n,
            Err(e) if e.kind() == ErrorKind::Interrupted => {}
            Err(_) => return Err(CORRUPT),
        }
    }
    let mut more = [0u8; 1];
    loop {
        match decoder.read(&mut more) {
            Ok(0) => return Ok(()),
            Ok(_) => return Err(TOO_LONG),
            Err(e) if e.kind() == ErrorKind::Interrupted => {}
            Err(_) => return Err(CORRUPT),
        }
    }
}

/// Decode Zstandard frames (one or more, back to back) into exactly `output`.
/// ruzstd computes the content checksum without comparing it; it is compared
/// here, for the last frame, which is the only frame Arrow writes.
pub fn zstd(input: &[u8], output: &mut [u8]) -> Result<(), i64> {
    use ruzstd::decoding::FrameDecoder;
    use ruzstd::decoding::errors::FrameDecoderError;
    let mut decoder = FrameDecoder::new();
    match decoder.decode_all(input, output) {
        Ok(n) if n == output.len() => {}
        Ok(_) => return Err(TOO_SHORT),
        Err(FrameDecoderError::TargetTooSmall) => return Err(TOO_LONG),
        Err(_) => return Err(CORRUPT),
    }
    match (decoder.get_checksum_from_data(), decoder.get_calculated_checksum()) {
        (Some(stored), Some(computed)) if stored != computed => Err(CORRUPT),
        _ => Ok(()),
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::io::Write;

    fn sample() -> Vec<u8> {
        (0..10_000u32).flat_map(|i| (i % 251).to_le_bytes()).collect()
    }

    fn lz4_of(data: &[u8]) -> Vec<u8> {
        let mut enc = lz4_flex::frame::FrameEncoder::new(Vec::new());
        enc.write_all(data).unwrap();
        enc.finish().unwrap()
    }

    fn zstd_of(data: &[u8]) -> Vec<u8> {
        ruzstd::encoding::compress_to_vec(data, ruzstd::encoding::CompressionLevel::Fastest)
    }

    fn call(codec: u32, src: &[u8], dst: &mut [u8]) -> i64 {
        unsafe { cinch_arrow_decompress(codec, src.as_ptr(), src.len() as i64, dst.as_mut_ptr(), dst.len() as i64) }
    }

    #[test]
    fn round_trips_exactly() {
        let data = sample();
        for (codec, packed) in [(LZ4_FRAME, lz4_of(&data)), (ZSTD, zstd_of(&data))] {
            let mut out = vec![0u8; data.len()];
            assert_eq!(call(codec, &packed, &mut out), OK);
            assert_eq!(out, data);
        }
    }

    #[test]
    fn refuses_any_other_length() {
        let data = sample();
        for (codec, packed) in [(LZ4_FRAME, lz4_of(&data)), (ZSTD, zstd_of(&data))] {
            let mut short = vec![0u8; data.len() - 1];
            assert_eq!(call(codec, &packed, &mut short), TOO_LONG);
            let mut long = vec![0u8; data.len() + 1];
            assert_eq!(call(codec, &packed, &mut long), TOO_SHORT);
        }
    }

    #[test]
    fn refuses_damaged_input() {
        let data = sample();
        for (codec, mut packed) in [(LZ4_FRAME, lz4_of(&data)), (ZSTD, zstd_of(&data))] {
            let mut out = vec![0u8; data.len()];
            packed.truncate(packed.len() / 2);
            assert!(call(codec, &packed, &mut out) < 0);
            assert_eq!(call(codec, b"not a frame", &mut out), CORRUPT);
        }
    }

    #[test]
    fn checks_arguments() {
        let mut out = [0u8; 4];
        assert_eq!(call(7, b"x", &mut out), UNKNOWN_CODEC);
        let r = unsafe { cinch_arrow_decompress(LZ4_FRAME, std::ptr::null(), 4, out.as_mut_ptr(), 4) };
        assert_eq!(r, BAD_ARGUMENT);
        let r = unsafe { cinch_arrow_decompress(LZ4_FRAME, b"x".as_ptr(), -1, out.as_mut_ptr(), 4) };
        assert_eq!(r, BAD_ARGUMENT);
    }
}
