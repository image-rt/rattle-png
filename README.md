# rattle-png

A standalone PNG codec project in Rattle and AnTT, targeting x86-64 Linux.
This is experimental software. It is independent of any host imaging pipeline.

## Build

Use a sibling checkout of [Rattle](https://github.com/anthropics/rattle)
at revision `3237c1496bb7566637d2bacf51c67d8c984d4e56`. Follow its build
instructions first. This module uses the compiler and libraries in
`../rattle/rattle`. Use Bazel 9.3.1.

```sh
bazel build //png
```

Run the native tests with `bazel test //png:png_test`.
