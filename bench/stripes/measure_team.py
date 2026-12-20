"""Compare fresh calls and same-shape sequences on the Kodak corpus."""
import argparse
from collections import defaultdict
import csv
import os
from pathlib import Path
import random
import tempfile

from series import invoke, run
from compare import order

COLD = [("original", 1), ("rattle-png", 1)] + [("stripes-wide", n) for n in (1, 5, 6, 8, 12)]
WARM = [("series-original", 1), ("series-current", 1)] + [
    ("stripes-wide", n) for n in (1, 4, 5, 6, 8, 10, 12, 16)
]
STANDARD = {"cold": COLD, "warm": WARM}
MEMORY = {"memory": WARM[:2] + [
    (driver, n) for n in (6, 7, 8)
    for driver in ("stripes-wide", "recycle-wide", "stripes-compact", "recycle-compact")
]}
BALANCED = {"balanced": WARM[:2] + [
    (driver, n) for n in (5, 6, 7)
    for driver in ("recycle-wide", "recycle-compact", "recycle-balanced")
]}
KEYS = {"keys": WARM[:2] + [
    (driver, n) for n in (6, 7)
    for driver in ("recycle-balanced", "recycle-short", "recycle-residual")
]}
BUDGET = {"budget": WARM[:2] + [
    ("recycle-compact", 7), ("recycle-balanced", 6), ("recycle-residual", 6)
]}
INPLACE = {"inplace": WARM[:2] + [
    (f"{policy}-{profile}", n) for n in (6, 7)
    for profile in ("residual", "residual20") for policy in ("recycle", "inplace")
]}
HISTORY = {"history": WARM[:2] + [
    (f"inplace-history{k}", n) for n in (6, 7) for k in (0, 4, 8, 16, 32)
]}
MAJORITY = {"majority": WARM[:2] + [
    (f"inplace-{profile}{k}", 7) for k in (0, 4, 8) for profile in ("history", "majority")
]}
LANES = {"lanes": WARM[:2] + [
    ("inplace-majority4", 7), ("inplace-fixed", 7), ("inplace-eager", 7), ("inplace-selective", 7)
]}
POLICIES = {"stripes-fixed": 0, "stripes-eager": 1, "stripes-selective": 2}
GUARDED = {"guarded": LANES["lanes"] + [
    (f"inplace-guarded-{name.removeprefix('stripes-')}", 7) for name in POLICIES
]}
WORKSPACE = {"workspace": WARM[:2] + [("inplace-guarded-fixed", 7)] + [
    (f"inplace-workspace{mask}", 7) for mask in (0, 1, 2, 4, 8, 15)
]}
RESERVED = {"reserved": WARM[:2] + [("inplace-guarded-fixed", 7)] + [
    (f"inplace-{variant}{mask}", 7)
    for variant in ("workspace", "reserved") for mask in (0, 15)
]}
LEAN = {"lean": WARM[:2] + [
    (f"inplace-{profile}15", 7) for profile in ("workspace", "reserved", "direct", "lean")
]}
PROTOCOLS = {"barrier": 0, "handoff": 1}
PLACED = [(f"inplace-{protocol}-{layout}", 7)
          for protocol in PROTOCOLS for layout in ("free", "local", "split")]
PLACEMENT = {"placement": WARM[:2] + [("inplace-lean15", 7)] + PLACED}
HANDOFF = {"handoff": [v for v in PLACEMENT["placement"]
                       if v not in PLACED or v[0].endswith("-free")]}
COST_BINARIES = ("stripes-literal", "stripes-batch", "stripes-quads")
SUFFIX_BINARIES = ("stripes-quads", "stripes-ordered", "stripes-dual", "stripes-pair", "stripes-guards")
LAYOUT_BINARIES = ("stripes-quads", "stripes-guards", "stripes-shared", "stripes-fused", "stripes-packed")
LOOP_BINARIES = frozenset(COST_BINARIES + SUFFIX_BINARIES + LAYOUT_BINARIES)


def loop_study(names):
    return WARM[:2] + [("inplace-handoff-free", 7)] + [
        (name.replace("stripes-", "inplace-"), 7) for name in names
    ]


COST = {"cost": loop_study(COST_BINARIES)}
SUFFIX = {"suffix": loop_study(SUFFIX_BINARIES)}
LAYOUT = {"layout": loop_study(LAYOUT_BINARIES)}
INDEX = {"index": WARM[:2] + [
    (f"inplace-{variant}", n) for n in (7, 8) for variant in ("handoff-free", "packed", "smallindex")
]}
ALTERNATING = {"alternating": [
    pair for pair in INDEX["index"] if pair != ("inplace-smallindex", 7)
] + [("inplace-alternating", 8)]}
TUNING = {"tuning": WARM[:2] + [("inplace-alternating", 8)] + [
    ("inplace-stable", n) for n in (7, 8, 9)
]}
PROBE_BINARIES = ("stripes-stable", "stripes-narrow", "stripes-early", "stripes-word")
PROBES = {"probes": WARM[:2] + [(name.replace("stripes-", "inplace-"), 8) for name in PROBE_BINARIES]}
SHIFT_ROWS = (8, 12, 16)
SHIFT_CODES = {f"stripes-shift{rows}": rows // 4 for rows in SHIFT_ROWS}
SHIFTS = {"shifts": WARM[:2] + [("inplace-narrow", 8)] + [
    (f"inplace-shift{rows}", 8) for rows in SHIFT_ROWS
]}
DISPATCH_CODES = {f"stripes-split{k}": 100*k + SHIFT_CODES["stripes-shift8"] for k in (2, 4, 7)}
DISPATCH = {"dispatch": WARM[:2] + [("inplace-shift8", 8)] + [
    (name.replace("stripes-", "inplace-"), 8) for name in DISPATCH_CODES
]}
POOL_WIDTHS = {f"stripes-pool{k}": k for k in (2, 4, 8)}
POOLS = {"pools": WARM[:2] + [("inplace-shift8", 8)] + [
    (name.replace("stripes-", "inplace-"), 8) for name in POOL_WIDTHS
]}
# All four placements use the same eight-worker Plain 8 executable.
# Values give physical cores per set and whether their SMT siblings are eligible.
SIBLING_MASKS = {
    "stripes-plain8": (4, False), "stripes-plain8-pair": (2, False),
    "stripes-plain8-smt4": (4, True), "stripes-plain8-smt2": (2, True),
}
SIBLINGS = {"siblings": WARM[:2] + [
    (name.replace("stripes-", "inplace-"), 8) for name in SIBLING_MASKS
]}
SHORTEN_DRIVERS = ("stripes-pool4", "stripes-whole", "stripes-whole4", "stripes-smooth")
SHORTENING = {"shortening": WARM[:2] + [
    (name.replace("stripes-", "inplace-"), 8) for name in SHORTEN_DRIVERS
]}
RECOVERY_DRIVERS = ("stripes-pool4", "stripes-whole4", "stripes-shift4", "stripes-rebate")
RECOVERY = {"recovery": WARM[:2] + [
    (name.replace("stripes-", "inplace-"), 8) for name in RECOVERY_DRIVERS
]}
EMISSION_DRIVERS = ("stripes-pool4", "stripes-lead-fast", "stripes-lead-tail", "stripes-lead-both")
EMISSION = {"emission": WARM[:2] + [
    (name.replace("stripes-", "inplace-"), 8) for name in EMISSION_DRIVERS
]}
# Adjacent pairs differ only in leading literal emission.
COMBINED_DRIVERS = ("stripes-pool4", "stripes-lead-fast", "stripes-shift4", "stripes-lead-shift4",
                    "stripes-min4", "stripes-lead-min4")
COMBINED = {"combined": WARM[:2] + [
    (name.replace("stripes-", "inplace-"), 8) for name in COMBINED_DRIVERS
]}
CARRY_DRIVERS = ("stripes-lead-fast", "stripes-splitmin", "stripes-splitcmp", "stripes-carry32")
CARRY = {"carry": WARM[:2] + [
    (name.replace("stripes-", "inplace-"), 8) for name in CARRY_DRIVERS
]}
TOKEN_DRIVERS = ("stripes-lead-fast", "stripes-late", "stripes-late-limit", "stripes-late-early",
                 "stripes-late-both")
TOKENS = {"tokens": WARM[:2] + [
    (name.replace("stripes-", "inplace-"), 8) for name in TOKEN_DRIVERS
]}
WRITE_DRIVERS = ("stripes-lead-fast", "stripes-late-both", "stripes-delay", "stripes-group",
                 "stripes-groupcache", "stripes-singlewrite")
WRITES = {"writes": WARM[:2] + [
    (name.replace("stripes-", "inplace-"), 8) for name in WRITE_DRIVERS
]}
REACH_DRIVERS = ("stripes-singlewrite", "stripes-flags16", "stripes-reach4", "stripes-flags16-reach4")
REACH = {"reach": WARM[:2] + [
    (name.replace("stripes-", "inplace-"), 8) for name in REACH_DRIVERS
]}
SETTLE_DRIVERS = ("stripes-singlewrite", "stripes-roll8", "stripes-plain4", "stripes-plain8")
SETTLE = {"settle": WARM[:2] + [
    (name.replace("stripes-", "inplace-"), 8) for name in SETTLE_DRIVERS
]}
ADJACENT_DRIVERS = ("stripes-singlewrite", "stripes-plain8", "stripes-staged", "stripes-expanded")
ADJACENT = {"adjacent": WARM[:2] + [
    (name.replace("stripes-", "inplace-"), 8) for name in ADJACENT_DRIVERS
]}
REUSE_DRIVERS = ("stripes-singlewrite", "stripes-plain8", "stripes-ring256", "stripes-ring8")
REUSE = {"reuse": WARM[:2] + [
    (name.replace("stripes-", "inplace-"), 8) for name in REUSE_DRIVERS
]}
STEAL_CODES = {"stripes-collect": 2, "stripes-assist": 102, "stripes-scan": 202}
STEAL_DRIVERS = ("stripes-plain8", *STEAL_CODES)
STEAL = {"steal": WARM[:2] + [
    (name.replace("stripes-", "inplace-"), 8) for name in STEAL_DRIVERS
]}
STEAL_SMT = {"steal-smt": STEAL["steal"]}
BLANK_DRIVERS = ("stripes-assist", "stripes-blank")
LOOK_DRIVERS = (*BLANK_DRIVERS, "stripes-look")
GRAIN_CODES = {"stripes-paired16": 2, "stripes-take16": 102}
GRAIN_DRIVERS = ("stripes-plain8", "stripes-assist", *GRAIN_CODES)
GRAIN = {"grain": WARM[:2] + [
    (name.replace("stripes-", "inplace-"), 8) for name in GRAIN_DRIVERS
]}
GRAIN_SMT = {"grain-smt": GRAIN["grain"]}
SHIFT_IDENTICAL = frozenset((*EMISSION_DRIVERS, *COMBINED_DRIVERS, *CARRY_DRIVERS, *TOKEN_DRIVERS,
                             *WRITE_DRIVERS, *REACH_DRIVERS, *SETTLE_DRIVERS, *ADJACENT_DRIVERS, *REUSE_DRIVERS, *STEAL_DRIVERS, *LOOK_DRIVERS))
SHIFT_GROUPS = (SHORTEN_DRIVERS, RECOVERY_DRIVERS, EMISSION_DRIVERS, COMBINED_DRIVERS, CARRY_DRIVERS,
                TOKEN_DRIVERS, WRITE_DRIVERS, REACH_DRIVERS, SETTLE_DRIVERS, ADJACENT_DRIVERS, REUSE_DRIVERS, STEAL_DRIVERS, LOOK_DRIVERS)
SHIFT_BUILDS = frozenset(name for group in SHIFT_GROUPS for name in group)
CPU_STUDIES = {"grain": GRAIN, "grain-smt": GRAIN_SMT,
               "steal": STEAL, "steal-smt": STEAL_SMT,
               "siblings": SIBLINGS, "reuse": REUSE, "adjacent": ADJACENT, "settle": SETTLE, "reach": REACH, "writes": WRITES, "tokens": TOKENS, "carry": CARRY,
               "combined": COMBINED, "emission": EMISSION,
               "recovery": RECOVERY, "shortening": SHORTENING, "pools": POOLS, "dispatch": DISPATCH,
               "shifts": SHIFTS, "probes": PROBES, "tuning": TUNING,
               "workspace": WORKSPACE, "reserved": RESERVED, "lean": LEAN,
               "placement": PLACEMENT, "handoff": HANDOFF, "cost": COST, "suffix": SUFFIX,
               "layout": LAYOUT, "index": INDEX, "alternating": ALTERNATING}
WORKER_BINARIES = ("stripes-workspace", "stripes-reserved", "stripes-direct", "stripes-lean")
# Host-specific masks for the Ryzen AI Max+ 395 used in the key study.
# Verify topology with lscpu before interpreting these as cache groups.
MASKS = {"cpu0-15": range(16), "cpu0-7": range(8), "cpu8-15": range(8, 16),
         "cpu0-31": range(32)}
AFFINITY = {mode: WARM[:2] + [("recycle-balanced", 6), ("recycle-residual", 6)]
            for mode in MASKS}
FIELDS = ("mode", "driver", "threads", "round", "position", "image", "width", "height",
          "channels", "ns", "base_kib", "peak_kib", "bytes", "input_sha256", "output_sha256")
PHOTOS = {f"kodim{i:02}" for i in range(1, 25)}


def mode_uses_cpu(variants):
    return bool(variants) and variants.keys() <= CPU_STUDIES.keys()


def binary(driver):
    return driver.replace("recycle-", "stripes-").replace("inplace-", "stripes-")


def check_siblings(allowed, root=Path("/sys/devices/system/cpu")):
    """Require this study's 16 physical cores and two L3 groups."""
    if set(allowed) != set(range(32)):
        raise ValueError("use taskset -c 0-31 for the sibling study")
    for cpu in range(32):
        info = root / f"cpu{cpu}"
        core = cpu % 16
        siblings = (info / "topology/thread_siblings_list").read_text().strip()
        cache = (info / "cache/index3/shared_cpu_list").read_text().strip()
        expected = "0-7,16-23" if core < 8 else "8-15,24-31"
        if siblings != f"{core},{core+16}" or cache != expected:
            raise ValueError(f"unexpected SMT or L3 layout at CPU {cpu}")


def placement(driver, trial):
    """Rotate child thread placements on the two L3 groups of this 395."""
    name = binary(driver)
    if name in POOL_WIDTHS or name in SHIFT_BUILDS or name in SIBLING_MASKS or name in GRAIN_CODES:
        width, siblings = SIBLING_MASKS.get(name, (POOL_WIDTHS.get(name, 4), False))
        # Each set stays within one L3 domain. Adding SMT siblings keeps
        # the physical core assignment and worker count unchanged.
        offsets = (0, 16) if siblings else (0,)
        masks = [frozenset(c + offset for c in range(base, base + width) for offset in offsets)
                 for base in range(0, 16, width)]
        return tuple(masks[((i + trial) % 8) * 2 // width] for i in range(8))
    if (driver, 7) not in PLACED or driver.endswith("-free"):
        return None
    # Same caller CPU for both layouts. Over 16 rounds each CPU hosts the
    # caller once and each of the remaining thread positions once.
    start = trial % 16
    split = driver.endswith("-split")
    return tuple((start + j) % 8 + 8 * ((start // 8 + j * split) % 2) for j in range(7))


def command(name):
    if name in LOOK_DRIVERS[1:]:
        return name, (STEAL_CODES["stripes-assist"],)
    if name in GRAIN_CODES:
        return "stripes-grain", (GRAIN_CODES[name],)
    if name in STEAL_CODES:
        return "stripes-steal", (STEAL_CODES[name],)
    if name in SIBLING_MASKS:
        name = "stripes-plain8"
    if name in POOL_WIDTHS:
        name = "stripes-shift8"
    if name in SHIFT_BUILDS:
        return name, (SHIFT_CODES["stripes-shift8"],)
    if name in DISPATCH_CODES:
        return "stripes-dispatch", (DISPATCH_CODES[name],)
    if name in SHIFT_CODES:
        return "stripes-shift", (SHIFT_CODES[name],)
    if name in LOOP_BINARIES or name in PROBE_BINARIES or name in ("stripes-smallindex", "stripes-alternating"):
        return name, (PROTOCOLS["handoff"],)
    for protocol, code in PROTOCOLS.items():
        if name.startswith(f"stripes-{protocol}-"):
            return "stripes-handoff", (code,)
    for exe in WORKER_BINARIES:
        if name.startswith(exe):
            return exe, (int(name.removeprefix(exe)),)
    if name.startswith("stripes-guarded-"):
        return "stripes-guarded", (POLICIES[name.replace("guarded-", "")],)
    if name in POLICIES:
        return "stripes-lanes", (POLICIES[name],)
    for exe in ("stripes-history", "stripes-majority"):
        if name.startswith(exe):
            return exe, (int(name.removeprefix(exe)) * 1024,)
    return name, ()


def prepare(folder, photos, variants):
    controls = dict.fromkeys(COLD[:2] + [
        (binary(driver), n) for drivers in variants.values() for driver, n in drivers
        if not driver.startswith("series-")
    ])
    groups = defaultdict(list)
    sources, expected = {}, {}
    for g, name, dims, pixels in run.cases(False, photos):
        if g != "photos":
            continue
        if name in sources or name not in PHOTOS:
            raise ValueError(name)
        groups[dims].append(name)
        sources[name] = run.digest(pixels)
        raw = folder / name
        raw.write_bytes(pixels)
        rows = run.invoke("rattle-png", "filter", dims, 6, raw)[0]
        for driver, n in controls:
            arg = n if driver.startswith("stripes-") else 6
            exe, extra = command(driver)
            data = run.invoke(exe, "encode", dims, arg, raw, *extra)[0]
            if run.residuals(data, dims) != rows:
                raise ValueError((name, driver, n, "different Paeth rows"))
            png = folder / "check.png"
            png.write_bytes(data)
            if run.invoke("image-png", "decode", dims, 6, png)[0] != pixels:
                raise ValueError((name, driver, n, "wrong pixels"))
            expected[name, driver, n] = run.digest(data)
        expected[name, "series-original", 1] = expected[name, "original", 1]
        expected[name, "series-current", 1] = expected[name, "rattle-png", 1]
    if set(sources) != PHOTOS:
        raise ValueError("expected all 24 Kodak photos")
    return groups, sources, expected


def assignment(variants, driver, trial, offset=0):
    if variants in (SIBLINGS, STEAL_SMT, GRAIN_SMT):
        if driver.startswith("series-"):
            # Keep both warm serial controls on CPUs 0-15.
            return (frozenset(range(16)),)
        if variants in (STEAL_SMT, GRAIN_SMT):
            return placement("inplace-plain8-smt2", trial + offset)
        return placement(driver, trial + offset)
    if offset:
        raise ValueError("CPU set offsets require the sibling study")
    return placement(driver, trial)


def measure(folder, photos, rounds, writer, variants=STANDARD, seed=8194, waits=False, offset=0):
    groups, sources, expected = prepare(folder, photos, variants)
    rng = random.Random(seed)
    for i in range(rounds):
        print(f"round {i+1}/{rounds}", flush=True)
        for dims, names in order(list(groups.items()), i):
            rng.shuffle(names)
            # Prime every process with the same preceding image, distinct
            # from the first timed one. Never overlap two encodes.
            sequence = [names[-1], *names]
            cpu = mode_uses_cpu(variants)
            frames = sequence + [sequence[0]] if cpu else sequence
            batch = folder / "batch"
            with batch.open("wb") as f:
                for name in frames:
                    f.write((folder / name).read_bytes())
            for mode in order(list(variants), i):
                if mode in MASKS:
                    os.sched_setaffinity(0, MASKS[mode])
                    if os.sched_getaffinity(0) != set(MASKS[mode]):
                        raise ValueError(f"could not set {mode}")
                for driver, n in order(variants[mode], i):
                    name_of_binary = binary(driver)
                    arg = n if name_of_binary.startswith("stripes-") else 6
                    if mode != "cold":
                        exe, extra = command(name_of_binary)
                        cores = assignment(variants, driver, i, offset)
                        calls = invoke(exe, dims, arg, batch, len(frames), *extra,
                                       recycle=driver.startswith("recycle-"),
                                       inplace=driver.startswith("inplace-"), cpu=cpu,
                                       cores=cores, waits=waits)
                    else:
                        calls = (run.invoke(driver, "encode", dims, arg, folder / name)
                                 for name in names)
                    for pos, (name, result) in enumerate(zip(
                            sequence if mode != "cold" else names, calls, strict=True),
                            start=int(mode == "cold")):
                        png, ns, base, peak, *metrics = result
                        digest = run.digest(png)
                        if digest != expected[name, name_of_binary, n]:
                            raise ValueError((name, driver, n, "output changed"))
                        writer.writerow((mode, driver, n, i+1, pos, name, *dims, ns, base, peak,
                                         len(png), sources[name], digest, *metrics))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    study = parser.add_mutually_exclusive_group()
    study.add_argument("--grain", action="store_const", const=GRAIN, dest="variants",
                       help="compare eight and sixteen stripes on eight workers")
    study.add_argument("--grain-smt", action="store_const", const=GRAIN_SMT, dest="variants",
                       help="compare stripe counts with SMT on CPU pairs")
    study.add_argument("--steal", action="store_const", const=STEAL, dest="variants",
                       help="compare pending stripe takeover under four-core sets")
    study.add_argument("--steal-smt", action="store_const", const=STEAL_SMT, dest="variants",
                       help="compare the same policies with SMT on core pairs")
    study.add_argument("--siblings", action="store_const", const=SIBLINGS, dest="variants",
                       help="vary Plain 8 CPU set width and SMT eligibility")
    study.add_argument("--reuse", action="store_const", const=REUSE, dest="variants",
                       help="compare suffix price buffers with Plain 8 and Single Write")
    study.add_argument("--adjacent", action="store_const", const=ADJACENT, dest="variants",
                       help="compare adjacent suffix calculations with Plain 8 and Single Write")
    study.add_argument("--settle", action="store_const", const=SETTLE, dest="variants",
                       help="compare reverse loops with Single Write")
    study.add_argument("--reach", action="store_const", const=REACH, dest="variants",
                       help="compare long-match variants with Single Write")
    study.add_argument("--writes", action="store_const", const=WRITES, dest="variants",
                       help="compare grouped token writes with Late Both")
    study.add_argument("--tokens", action="store_const", const=TOKENS, dest="variants",
                       help="compare deferred token checks with Lead Fast")
    study.add_argument("--carry", action="store_const", const=CARRY, dest="variants",
                       help="compare suffix prices with Lead Fast")
    study.add_argument("--combined", action="store_const", const=COMBINED, dest="variants",
                       help="pair each reverse planner with and without leading literals")
    study.add_argument("--emission", action="store_const", const=EMISSION, dest="variants",
                       help="compare leading literals with two tasks per four cores")
    study.add_argument("--recovery", action="store_const", const=RECOVERY, dest="variants",
                       help="compare four-position cover checks and selective match pricing")
    study.add_argument("--shortening", action="store_const", const=SHORTENING, dest="variants",
                       help="compare optional shortening with two tasks per four cores")
    study.add_argument("--pools", action="store_const", const=POOLS, dest="variants",
                       help="compare Shift 8 on shared and partitioned CPU sets on the 395")
    study.add_argument("--dispatch", action="store_const", const=DISPATCH, dest="variants",
                       help="compare worker wakeup groups at the eight-row limit")
    study.add_argument("--shifts", action="store_const", const=SHIFTS, dest="variants",
                       help="shift two boundaries after a flat first stripe")
    study.add_argument("--probes", action="store_const", const=PROBES, dest="variants",
                       help="compare DEFLATE match probes with the same stripe prefixes")
    study.add_argument("--tuning", action="store_const", const=TUNING, dest="variants",
                       help="compare one prefix per stripe at seven to nine workers")
    study.add_argument("--alternating", action="store_const", const=ALTERNATING, dest="variants",
                       help="alternate index sizes on adjacent workers")
    study.add_argument("--index", action="store_const", const=INDEX, dest="variants",
                       help="compare 15- and 16-bit hash tables with seven or eight workers")
    study.add_argument("--layout", action="store_const", const=LAYOUT, dest="variants",
                       help="compare shared offsets and packed token costs")
    study.add_argument("--suffix", action="store_const", const=SUFFIX, dest="variants",
                       help="compare suffix recurrences and vectorized cover flags")
    study.add_argument("--cost", action="store_const", const=COST, dest="variants",
                       help="compare DEFLATE loop changes using alternating result slots")
    study.add_argument("--handoff", action="store_const", const=HANDOFF, dest="variants",
                       help="repeat just the unpinned completion comparisons")
    study.add_argument("--placement", action="store_const", const=PLACEMENT, dest="variants",
                       help="compare rotating per-thread CPU assignments and result handoff")
    study.add_argument("--lean", action="store_const", const=LEAN, dest="variants",
                       help="compare full reuse with reservation, direct links and smaller buffers")
    study.add_argument("--reserved", action="store_const", const=RESERVED, dest="variants",
                       help="pair workspace builds with and without a reserved destination")
    study.add_argument("--workspace", action="store_const", const=WORKSPACE, dest="variants",
                       help="pair worker-local storage variants and sample scheduled CPU time")
    study.add_argument("--guarded", action="store_const", const=GUARDED, dest="variants",
                       help="pair all three row schedules with the noise check")
    study.add_argument("--lanes", action="store_const", const=LANES, dest="variants",
                       help="compare bounded row transfers with the fixed schedule")
    study.add_argument("--majority", action="store_const", const=MAJORITY, dest="variants",
                       help="pair both match-key selectors with 0, 4 or 8 KiB of history")
    study.add_argument("--history", action="store_const", const=HISTORY, dest="variants",
                       help="measure several lengths of cross-stripe history")
    study.add_argument("--inplace", action="store_const", const=INPLACE, dest="variants",
                       help="compare in-place filtering and separate scratch at two token limits")
    study.add_argument("--budget", action="store_const", const=BUDGET, dest="variants",
                       help="pair the three candidate encoders under 8 MiB")
    study.add_argument("--affinity", action="store_const", const=AFFINITY, dest="variants",
                       help="interleave four CPU masks for the six-worker key study")
    study.add_argument("--keys", action="store_const", const=KEYS, dest="variants",
                       help="compare balanced, fixed short and sampled match keys")
    study.add_argument("--balanced", action="store_const", const=BALANCED, dest="variants",
                       help="trade some of the saved memory for a larger search table")
    study.add_argument("--memory", action="store_const", const=MEMORY, dest="variants",
                       help="pair compact and full planners with both buffer policies")
    parser.add_argument("--waits", action="store_true", help="record maximum run queue delay per frame")
    parser.add_argument("--sibling-offset", type=int, choices=range(8), default=0,
                        help="rotate CPU sets independently of build order in --siblings")
    parser.add_argument("--seed", type=int, default=8194, help="shuffle the photo order independently of driver rotation")
    parser.add_argument("--rounds", type=int, default=12)
    parser.add_argument("--photos", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    allowed = os.sched_getaffinity(0)
    if args.waits and not mode_uses_cpu(args.variants):
        parser.error("--waits requires a study with CPU timing")
    pinned = (POOLS, SHORTENING, RECOVERY, EMISSION, COMBINED, CARRY, TOKENS, WRITES, REACH, SETTLE, ADJACENT, REUSE, STEAL, GRAIN)
    if args.variants in pinned and allowed != set(range(16)):
        parser.error("use taskset -c 0-15 for the shared and partitioned CPU sets")
    if args.sibling_offset and args.variants not in (SIBLINGS, STEAL_SMT, GRAIN_SMT):
        parser.error("--sibling-offset requires --siblings, --steal-smt or --grain-smt")
    if args.variants in (SIBLINGS, STEAL_SMT, GRAIN_SMT):
        try:
            check_siblings(allowed)
        except (ValueError, OSError) as error:
            parser.error(str(error))
    if args.variants is AFFINITY and not set(range(32)) <= allowed:
        parser.error("the affinity study requires CPUs 0 through 31")
    if args.rounds < 1 or args.output.exists():
        parser.error("expected positive rounds and a new output path")
    with tempfile.TemporaryDirectory() as tmp, tempfile.NamedTemporaryFile(
            "w", dir=args.output.parent, newline="") as f:
        writer = csv.writer(f, lineterminator="\n")
        metrics = ("cpu_ns",) if mode_uses_cpu(args.variants) else ()
        writer.writerow(FIELDS + metrics + (("max_wait_ns",) if args.waits else ()))
        try:
            measure(Path(tmp), args.photos, args.rounds, writer, args.variants or STANDARD,
                    args.seed, args.waits, args.sibling_offset)
        finally:
            if args.variants is AFFINITY:
                os.sched_setaffinity(0, allowed)
        f.flush()
        os.link(f.name, args.output)


if __name__ == "__main__":
    main()
