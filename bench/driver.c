// Trusted benchmark fixtures only. Each process handles a single image.
#define _POSIX_C_SOURCE 200809L
#include <assert.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>

typedef struct {
    unsigned char *data;
    size_t size;
} buffer;

#ifdef USE_SPNG
#include <spng.h>

static void check(int code) {
    if (code) {
        fprintf(stderr, "%s\n", spng_strerror(code));
        exit(1);
    }
}

static buffer convert(int encode, unsigned w, unsigned h, unsigned c, int level, buffer in) {
    spng_ctx *ctx = spng_ctx_new(encode ? SPNG_CTX_ENCODER : 0);
    assert(ctx);
    struct spng_ihdr header = {w, h, 8, c == 3 ? 2 : 6, 0, 0, 0};
    buffer out;
    if (encode) {
        check(spng_set_ihdr(ctx, &header));
        check(spng_set_option(ctx, SPNG_ENCODE_TO_BUFFER, 1));
        check(spng_set_option(ctx, SPNG_IMG_COMPRESSION_LEVEL, level));
        check(spng_set_option(ctx, SPNG_FILTER_CHOICE, SPNG_FILTER_CHOICE_PAETH));
        check(spng_encode_image(ctx, in.data, in.size, SPNG_FMT_PNG, SPNG_ENCODE_FINALIZE));
        int error = 0;
        out.data = spng_get_png_buffer(ctx, &out.size, &error);
        check(error);
        assert(out.data);
    } else {
        check(spng_set_png_buffer(ctx, in.data, in.size));
        check(spng_get_ihdr(ctx, &header));
        assert(header.width == w && header.height == h && header.bit_depth == 8 &&
               header.color_type == (c == 3 ? 2 : 6));
        check(spng_decoded_image_size(ctx, SPNG_FMT_PNG, &out.size));
        out.data = malloc(out.size);
        assert(out.data);
        check(spng_decode_image(ctx, out.data, out.size, SPNG_FMT_PNG, 0));
        check(spng_decode_chunks(ctx));
    }
    spng_ctx_free(ctx);
    return out;
}
#else
#include <png.h>

typedef struct {
    buffer bytes;
    size_t capacity;
} sink;

static void append(png_structp png, png_bytep data, size_t n) {
    sink *s = png_get_io_ptr(png);
    assert(n <= SIZE_MAX - s->bytes.size);
    size_t end = s->bytes.size + n;
    if (end > s->capacity) {
        s->capacity = end < 8192 ? 8192 : end * 2;
        assert(s->capacity >= end);
        s->bytes.data = realloc(s->bytes.data, s->capacity);
        assert(s->bytes.data);
    }
    memcpy(s->bytes.data + s->bytes.size, data, n);
    s->bytes.size = end;
}

static void consume(png_structp png, png_bytep data, size_t n) {
    buffer *b = png_get_io_ptr(png);
    assert(n <= b->size);
    memcpy(data, b->data, n);
    b->data += n;
    b->size -= n;
}

static buffer convert(int encode, unsigned w, unsigned h, unsigned c, int level, buffer in) {
    int color = c == 3 ? PNG_COLOR_TYPE_RGB : PNG_COLOR_TYPE_RGBA;
    size_t stride = (size_t)w * c;
    png_structp png = encode ? png_create_write_struct(PNG_LIBPNG_VER_STRING, NULL, NULL, NULL)
                             : png_create_read_struct(PNG_LIBPNG_VER_STRING, NULL, NULL, NULL);
    assert(png);
    png_infop info = png_create_info_struct(png);
    assert(info);
    if (setjmp(png_jmpbuf(png))) exit(1);
    if (encode) {
        sink dst = {0};
        png_set_write_fn(png, &dst, append, NULL);
        png_set_IHDR(png, info, w, h, 8, color, 0, 0, 0);
        png_set_compression_level(png, level);
        png_set_filter(png, PNG_FILTER_TYPE_BASE, PNG_FILTER_PAETH);
        png_write_info(png, info);
        for (unsigned y = 0; y < h; ++y) png_write_row(png, in.data + y * stride);
        png_write_end(png, info);
        png_destroy_write_struct(&png, &info);
        return dst.bytes;
    }
    png_set_read_fn(png, &in, consume);
    png_read_info(png, info);
    assert(png_get_image_width(png, info) == w && png_get_image_height(png, info) == h &&
           png_get_bit_depth(png, info) == 8 && png_get_color_type(png, info) == color &&
           png_get_rowbytes(png, info) == stride);
    buffer out = {malloc(stride * h), stride * h};
    assert(out.data);
    for (unsigned y = 0; y < h; ++y) png_read_row(png, out.data + y * stride, NULL);
    png_read_end(png, info);
    png_destroy_read_struct(&png, &info, NULL);
    return out;
}
#endif

static uint64_t now(void) {
    struct timespec ts;
    if (clock_gettime(CLOCK_MONOTONIC, &ts)) exit(1);
    return ts.tv_sec * 1000000000ULL + ts.tv_nsec;
}

int main(int argc, char **argv) {
    assert(argc == 8);
    int encode = strcmp(argv[1], "encode") == 0;
    assert(encode || strcmp(argv[1], "decode") == 0);
    unsigned w = atoi(argv[2]), h = atoi(argv[3]), c = atoi(argv[4]);
    int level = atoi(argv[5]);
    size_t size = strtoull(argv[6], NULL, 10);
    assert(w && h && (c == 3 || c == 4) && SIZE_MAX / c / w >= h);
    if (encode) assert(size == (size_t)w * h * c);
    FILE *file = fopen(argv[7], "rb");
    buffer in = {malloc(size), size};
    if (!file || !in.data || fread(in.data, 1, size, file) != size) return 1;
    fclose(file);

    fprintf(stderr, "ready\n");
    if (getchar() == EOF) return 1;
    uint64_t start = now();
    buffer out = convert(encode, w, h, c, level, in);
    uint64_t elapsed = now() - start;
    fprintf(stderr, "%llu %zu\n", (unsigned long long)elapsed, out.size);
    if (getchar() == EOF || fwrite(out.data, 1, out.size, stdout) != out.size) return 1;
    free(in.data);
    free(out.data);
    return 0;
}
