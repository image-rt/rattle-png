#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
bazel_bin=${BAZEL:-bazel}
if [[ -z ${BAZEL:-} && -x ../rattle/rattle/build/bazel ]]; then
    bazel_bin=../rattle/rattle/build/bazel
fi
"$bazel_bin" test //png //png:png_test //pngcodec //pngcodec:pngcodec_test //cli:rpng
python3 -m unittest discover -s tests -v
