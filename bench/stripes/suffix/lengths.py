"""Untimed histogram of entry lengths for the archived Plain 8 x86-64 build."""
import argparse
from collections import Counter
import csv
import hashlib
from pathlib import Path
import subprocess
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from series import run

# The argument registers and STEPS offset below depend on this executable.
PLAIN8 = "2f3eb5e3a54f6b5e34ecc09f6b07cfad49dde55d825baf6250c3df377befd698"
PART = 4096


def histogram(trace):
    if not trace or len(trace) % (PART+1):
        raise ValueError("missing or truncated parts")
    plain = trace[::PART+1]
    if set(plain) - {0, 1}:
        raise ValueError("invalid part flag")
    slots = b"".join(trace[i+1:i+PART+1] for i in range(0, len(trace), PART+1) if trace[i])
    counts = Counter(slots)
    if counts[1] or counts[2]:
        raise ValueError("unexpected ordinary match length")
    groups = Counter(max(slots[i:i+8]) for i in range(0, len(slots), 8))
    return [plain.count(0), plain.count(1), counts[0], *(counts[i] for i in range(3, 9)),
            sum(n for k, n in counts.items() if k > 8), groups[0],
            sum(n for k, n in groups.items() if k <= 7), sum(n for k, n in groups.items() if k <= 8)]


def sample(binary, folder, dims, pixels):
    (folder / "raw").write_bytes(pixels)
    (folder / "go").write_bytes(b"12")
    (folder / "probe").write_text(f"""set pagination off
set print thread-events off
set disable-randomization off
starti encode {" ".join(map(str, dims))} 8 {len(pixels)} raw 2 < go > /dev/null
break *'deflate::wide_plan::add_up'
python stream = open('trace', 'wb')
commands
 silent
 python
addr = int(gdb.parse_and_eval('$rdx')) + 1319 * 8
stream.write(bytes([int(gdb.parse_and_eval('$r8')) & 255]))
stream.write(gdb.selected_inferior().read_memory(addr, 8 * {PART}).tobytes()[::8])
 end
 continue
end
continue
python stream.close()
""")
    result = subprocess.run(["gdb", "-nx", "-q", "-batch", "-iex", "set debuginfod enabled off",
                             "-x", "probe", binary], cwd=folder, text=True,
                            stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    if result.returncode or "exited normally" not in result.stdout:
        raise RuntimeError(result.stdout)
    return histogram((folder / "trace").read_bytes())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--photos", required=True, type=Path)
    args = parser.parse_args()
    binary = run.BUILD / "stripes-plain8"
    if hashlib.sha256(binary.read_bytes()).hexdigest() != PLAIN8:
        parser.error("inspect add_up argument registers and STEPS offset for this build first")
    writer = csv.writer(sys.stdout, lineterminator="\n")
    writer.writerow(["image", "input_sha256", "marked", "plain", "miss", "len3", "len4", "len5",
                     "len6", "len7", "len8", "longer", "all_miss", "max7", "max8"])
    with tempfile.TemporaryDirectory() as folder:
        for group, name, dims, pixels in run.cases(False, args.photos):
            if group == "photos":
                writer.writerow([name, hashlib.sha256(pixels).hexdigest(), *sample(binary, Path(folder), dims, pixels)])


if __name__ == "__main__":
    main()
