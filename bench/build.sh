#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
bazel_bin=${BAZEL:-bazel}
if [[ -z ${BAZEL:-} && -x ../rattle/rattle/build/bazel ]]; then
    bazel_bin=../rattle/rattle/build/bazel
fi
build=.work/bench
mkdir -p "$build"
"$bazel_bin" build //bench:driver
install -m 755 bazel-bin/bench/driver "$build/rattle-png"
cargo build --release --locked --manifest-path bench/rust/Cargo.toml --target-dir "$build/cargo"
install -m 755 "$build/cargo/release/image-png" "$build/image-png"

if [[ ! -f $build/spng.tar.gz ]]; then
    curl -fsSL https://codeload.github.com/randy408/libspng/tar.gz/refs/tags/v0.7.4 \
        -o "$build/spng.tar.gz.tmp"
    mv "$build/spng.tar.gz.tmp" "$build/spng.tar.gz"
fi
echo "47ec02be6c0a6323044600a9221b049f63e1953faf816903e7383d4dc4234487  $build/spng.tar.gz" | sha256sum -c -
tar xf "$build/spng.tar.gz" -C "$build"
src="$build/libspng-0.7.4/spng"
cc=${CC:-cc}
"$cc" -O3 -std=c11 -Wall -Wextra bench/driver.c $(pkg-config --cflags --libs libpng) -o "$build/libpng"
"$cc" -O3 -std=c11 -DUSE_SPNG -I"$src" bench/driver.c "$src/spng.c" \
    $(pkg-config --cflags --libs zlib) -lm -o "$build/libspng"
