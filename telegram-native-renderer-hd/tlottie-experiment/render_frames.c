/* Independent offline smoke harness for upstream tlottie C API. MIT. */
#define _POSIX_C_SOURCE 200809L
#include <errno.h>
#include <inttypes.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <time.h>
#include "tlottie.h"

static double millis(void) {
    struct timespec t;
    if (clock_gettime(CLOCK_MONOTONIC, &t)) return 0;
    return t.tv_sec * 1000.0 + t.tv_nsec / 1000000.0;
}
static int number(const char *text, uint32_t *value) {
    char *end = NULL;
    errno = 0;
    unsigned long n = strtoul(text, &end, 10);
    if (errno || end == text || *end || n == 0 || n > 2048) return -1;
    *value = (uint32_t)n;
    return 0;
}
int main(int argc, char **argv) {
    if (argc != 5) {
        fprintf(stderr, "usage: %s fixture.json width height output.rgba\n", argv[0]);
        return 2;
    }
    uint32_t w, h;
    if (number(argv[2], &w) || number(argv[3], &h)) {
        fprintf(stderr, "dimensions must be 1..2048\n"); return 2;
    }
    FILE *f = fopen(argv[1], "rb");
    if (!f) {perror(argv[1]); return 1;}
    if (fseek(f, 0, SEEK_END)) {perror("fseek"); fclose(f); return 1;}
    long size = ftell(f);
    if (size <= 0 || size > 16*1024*1024 || fseek(f, 0, SEEK_SET)) {
        fprintf(stderr, "invalid JSON size\n"); fclose(f); return 1;
    }
    uint8_t *json = malloc((size_t)size);
    if (!json || fread(json, 1, (size_t)size, f) != (size_t)size) {
        perror("read JSON"); free(json); fclose(f); return 1;
    }
    fclose(f);
    double start = millis();
    TLottieInstance *renderer = tlottie_new_with_options(json, (size_t)size, 0, NULL, 0, NULL, 0, TLOTTIE_CHANNEL_RGBA);
    double parse_ms = millis() - start;
    free(json);
    if (!renderer) {fprintf(stderr, "tlottie parse failed\n"); return 1;}
    uint32_t frames = tlottie_frame_count(renderer);
    float fps = tlottie_frame_rate(renderer);
    if (!frames || frames > 1800 || !(fps > 0) || fps > 240) {
        fprintf(stderr, "unsupported timeline\n"); tlottie_drop(renderer); return 1;
    }
    FILE *out = fopen(argv[4], "wb");
    uint32_t *pixels = calloc((size_t)w*h, sizeof *pixels);
    int rc = 1;
    if (!out || !pixels) {perror("output setup"); goto done;}
    double render_ms = 0, peak = 0;
    for (uint32_t i = 0; i < frames; ++i) {
        start = millis();
        int32_t status = tlottie_render(renderer, (float)i, w, h, pixels, (size_t)w*h, 1);
        double elapsed = millis() - start;
        if (status != TLOTTIE_OK) {fprintf(stderr, "frame %" PRIu32 ": %" PRId32 "\n", i, status); goto done;}
        render_ms += elapsed; if (elapsed > peak) peak = elapsed;
        if (fwrite(pixels, sizeof *pixels, (size_t)w*h, out) != (size_t)w*h) {perror("write pixels"); goto done;}
    }
    if (fflush(out)) {perror("flush pixels"); goto done;}
    printf("{\"width\":%" PRIu32 ",\"height\":%" PRIu32 ",\"frames\":%" PRIu32 ",\"fps\":%.6g,\"parse_ms\":%.3f,\"render_total_ms\":%.3f,\"mean_frame_ms\":%.3f,\"max_frame_ms\":%.3f}\n", w, h, frames, fps, parse_ms, render_ms, render_ms/frames, peak);
    rc = 0;
done:
    if (out && fclose(out) && !rc) rc = 1;
    free(pixels);
    tlottie_drop(renderer);
    return rc;
}
