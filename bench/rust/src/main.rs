use png::{BitDepth, ColorType, Decoder, DeflateCompression, Encoder, Filter};
use std::io::{self, Cursor, Read, Write};
use std::time::Instant;

fn main() {
    let mut args = std::env::args().skip(1);
    let op = args.next().unwrap();
    let w: u32 = args.next().unwrap().parse().unwrap();
    let h: u32 = args.next().unwrap().parse().unwrap();
    let color = match args.next().unwrap().as_str() {
        "3" => ColorType::Rgb,
        "4" => ColorType::Rgba,
        _ => panic!(),
    };
    let level = args.next().unwrap().parse().unwrap();
    let size: usize = args.next().unwrap().parse().unwrap();
    let input = std::fs::read(args.next().unwrap()).unwrap();
    assert_eq!(input.len(), size);

    eprintln!("ready");
    io::stdin().read_exact(&mut [0]).unwrap();
    let start = Instant::now();
    let mut out = Vec::new();
    match op.as_str() {
        "encode" => {
            let mut encoder = Encoder::new(&mut out, w, h);
            encoder.set_color(color);
            encoder.set_depth(BitDepth::Eight);
            encoder.set_deflate_compression(DeflateCompression::Level(level));
            encoder.set_filter(Filter::Paeth);
            let mut writer = encoder.write_header().unwrap();
            writer.write_image_data(&input).unwrap();
            writer.finish().unwrap();
        }
        "decode" => {
            let mut decoder = Decoder::new(Cursor::new(&input));
            decoder.ignore_checksums(false);
            let mut reader = decoder.read_info().unwrap();
            out.resize(reader.output_buffer_size().unwrap(), 0);
            let frame = reader.next_frame(&mut out).unwrap();
            assert_eq!((frame.width, frame.height, frame.color_type), (w, h, color));
            reader.finish().unwrap();
        }
        _ => panic!(),
    }
    let elapsed = start.elapsed();
    eprintln!("{} {}", elapsed.as_nanos(), out.len());
    io::stdin().read_exact(&mut [0]).unwrap();
    io::stdout().write_all(&out).unwrap();
}
