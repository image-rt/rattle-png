"""Exercise row transfers on related images with repeated scanlines."""
import argparse
import csv
from pathlib import Path
import sys
import tempfile

from history_study import images
from key_study import parts
from measure_team import SHIFT_ROWS, command
from series import invoke, run
from team_report import read


def repeated(dims, raw):
    """Repeat the first row over stripe one and groups of four in the next two."""
    w, h, c = dims
    pitch = w * c
    if h % 32 or h < 512 or pitch < 1024 or len(raw) != h * pitch:
        raise ValueError("expected eight full stripes with room for 16 shifted rows")
    rows = h // 8
    middle = b"".join(raw[y*pitch:(y+1)*pitch] * 4 for y in range(rows, 3*rows, 4))
    return raw[:pitch] * rows + middle + raw[3*rows*pitch:]


def should_move(pitch, frame):
    size = len(frame)//8
    fractions = []
    for i in range(3):
        stripe = frame[i*size:(i+1)*size]
        active = [abs(stripe[j]-stripe[j+pitch]) > 1 for j in range(0, size-pitch, 511)]
        fractions.append(sum(active)/len(active))
    return fractions[0] < 1/6 and all(1/6 <= f < 2/5 for f in fractions[1:])


def compare(folder, dims, raw, writer, group, name):
    batch, source, out = (folder / x for x in ("batch", "src", "out"))
    frame = repeated(dims, raw)
    w, h, c = dims
    move = should_move(w*c, frame)
    source.write_bytes(frame)
    batch.write_bytes(raw + frame + raw)
    original = run.invoke("original", "encode", dims, 6, source)[0]
    for limit in (0, *SHIFT_ROWS):
        driver = f"stripes-shift{limit}" if limit else "stripes-narrow"
        exe, (mode,) = command(driver)
        calls = invoke(exe, dims, 8, batch, 3, mode, inplace=True)
        encoded = calls[1][0]
        if calls[0][0] != calls[2][0] or encoded != run.invoke(exe, "encode", dims, 8, source, mode)[0]:
            raise ValueError("changed PNG after a cut transition")
        shift = limit if move else 0
        band = h//8
        heights = [len(data)//(w*c+1) for _, data in parts(encoded, dims)]
        if heights != [band+shift, band-shift//2, band-shift//2] + [band]*5:
            raise ValueError("unexpected stripe layout")
        out.write_bytes(encoded)
        if run.invoke("image-png", "decode", dims, 6, out)[0] != frame:
            raise ValueError("changed pixels")
        writer.writerow([group, name, run.digest(frame), limit, shift, len(original), len(encoded), run.digest(encoded)])


def report(rows):
    groups, controls = {}, {}
    for r in rows:
        k = r["group"], r["image"]
        limit, shift, ref, size = (int(r[f]) for f in ("limit", "shift", "original", "bytes"))
        item = groups.setdefault(k, {})
        source = r["input_sha256"], ref
        if (limit in item or limit not in (0, *SHIFT_ROWS) or shift not in (0, limit)
                or min(ref, size) <= 0 or controls.setdefault(k, source) != source):
            raise ValueError("invalid sample")
        item[limit] = shift, size, r["output_sha256"]
    if not groups or any(set(d) != {0, *SHIFT_ROWS} for d in groups.values()):
        raise ValueError("incomplete study")
    for d in groups.values():
        if (len({bool(d[n][0]) for n in SHIFT_ROWS}) != 1
                or any(d[n][0] == 0 and d[n] != d[0] for n in SHIFT_ROWS)):
            raise ValueError("inconsistent cut or changed fixed output")
    total = sum(size for _, size in controls.values())
    print("limit images moved within_1% growth worst_growth")
    for n in (0, *SHIFT_ROWS):
        moved = sum(d[n][0] > 0 for d in groups.values())
        within = sum(100*d[n][1] <= 101*controls[k][1] for k, d in groups.items())
        worst = max(d[n][1]/controls[k][1]-1 for k, d in groups.items())
        print(n, len(groups), moved, within, f"{sum(d[n][1] for d in groups.values())/total-1:+.3%}", f"{worst:+.3%}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--report")
    for arg in ("photos", "extra", "unseen"):
        parser.add_argument("--" + arg, type=Path)
    args = parser.parse_args()
    if args.report:
        report(read(args.report))
    elif args.photos:
        writer = csv.writer(sys.stdout, lineterminator="\n")
        writer.writerow(["group", "image", "input_sha256", "limit", "shift", "original", "bytes", "output_sha256"])
        with tempfile.TemporaryDirectory() as tmp:
            for group, name, dims, raw in images(args.photos, args.extra, args.unseen):
                compare(Path(tmp), dims, raw, writer, group, name)
    else:
        parser.error("provide --photos or --report")
