"""Build the stripe experiment against an isolated copy of two pinned Rattle crates."""
import argparse
import os
from pathlib import Path
import shutil
import subprocess
import tempfile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
RATTLE = ROOT.parent / "rattle"
REV = "3237c1496bb7566637d2bacf51c67d8c984d4e56"


def git(*args):
    return subprocess.check_output(["git", "-C", RATTLE, *args])


PROCESSOR = "x86-64-v4+vbmi2+vnni+vpopcntdq"


def prepare(folder, wide=False):
    archive = git("archive", REV + ":rattle/examples/zlib", "blocks", "deflate")
    subprocess.run(["tar", "-x", "-C", folder], input=archive, check=True)
    # Four implementation files are links to Rattle's third_party tree.
    for file in folder.rglob("*.rt"):
        if file.is_symlink():
            path = Path("rattle/examples/zlib") / file.relative_to(folder)
            target = os.path.normpath(path.parent / os.readlink(file))
            if not target.startswith("rattle/third_party/"):
                raise ValueError(target)
            file.unlink()
            file.write_bytes(git("show", REV + ":" + target))
    subprocess.run(["git", "apply", "--directory", folder, HERE / "fragment.patch"], check=True)
    for crate in ("blocks", "deflate"):
        build = folder / crate / "BUILD.bazel"
        text = "".join(line for line in build.read_text().splitlines(True) if "PROCESSOR" not in line)
        if wide:
            text = text.replace("rattle_library(\n", f'rattle_library(\n    processor = "{PROCESSOR}",\n')
        text = text.replace('"//', '"@rattle//')
        build.write_text(text.replace('"@rattle//examples/zlib/blocks"', f'"//{folder}/blocks"'))


def expand_search(folder, tokens=24, bits=16):
    """Trade some of the compact driver's memory savings for fewer hash collisions."""
    src = folder / "deflate/src"
    for file, marker, replacement, count in (
        ("lib.rt", "let waiting = 14 * STRETCH;", f"let waiting = {tokens - 2} * STRETCH;", 2),
        ("lib.rt", "16 Ki-token budget", f"{tokens} Ki-token budget", 2),
        ("links.rt", "_ => (15, 1 << 15),", f"_ => ({bits}, 1 << {bits}),", 1),
    ):
        path = src / file
        source = path.read_text()
        if source.count(marker) != count:
            raise ValueError(f"missing compact setting in {file}")
        path.write_text(source.replace(marker, replacement))


def select_keys(folder, sampled, majority=False):
    """Keep the balanced storage budget and change only level 6 match keys."""
    path = folder / "deflate/src/lib.rt"
    source = path.read_text()
    marker = "6 => Effort {\n            keys: (3, 5),"
    if source.count(marker) != 1:
        raise ValueError("expected the level 6 key pair")
    key = "residual_key(data)" if sampled else "3"
    source = source.replace(marker, marker.replace("3, 5", f"3, {key}"))
    if sampled:
        source += "\n" + (HERE / ("majority.rt" if majority else "residual.rt")).read_text()
    path.write_text(source)


def stable_keys(folder, mode):
    """Choose one prefix per stripe or force a constant for IDAT comparisons."""
    path = folder / "deflate/src/lib.rt"
    source = path.read_text()
    sampler = (HERE / "majority.rt").read_text()
    if source.count(sampler) != 1:
        raise ValueError("expected the majority sampler")
    if mode == "stable":
        source = source.replace(sampler, (HERE / "stable.rt").read_text())
    for arg in ("data", "&data[history..]"):
        marker = f"(3, residual_key({arg}))"
        if source.count(marker) != 1:
            raise ValueError("expected one key pair per entry point")
        keys = f"stripe_keys({arg})" if mode == "stable" else f"({mode[-1]}, {mode[-1]})"
        source = source.replace(marker, keys)
    path.write_text(source)


def check_final_flag(folder, bazel):
    """The open-prefix proof must reject a final stored block."""
    path = folder / "blocks/src/lib.rt"
    text = path.read_text()
    marker = "write_stored(input, input.len(), input.len(), false, &mut sink)"
    if text.count(marker) != 1:
        raise RuntimeError("missing unique sync block")
    path.write_text(text.replace(marker, marker.replace("false", "true")))
    result = subprocess.run([bazel, "build", f"//{folder}/blocks"], stdout=subprocess.PIPE,
                            stderr=subprocess.STDOUT, text=True)
    if result.returncode == 0 or f"{folder}/blocks/proofs/Blocks.antt:" not in result.stdout:
        raise RuntimeError(result.stdout)
    print("Rejected premature BFINAL in the stripe proof")


def check_writes(folder, bazel, flags):
    """A wrong slot can be in bounds. A wrong symbol can also be in range."""
    path = folder / "blocks/src/lib.rt"
    original = path.read_text()
    for function, marker, replacement, message in (
        ("put_group", "tokens[pos + more] = token;", "tokens[pos + 1] = token;",
         "Rejected leaving a phantom literal when the leading slot is unused"),
        ("tally", "(near.min(token as usize), (len >= 3) as u32)", "(near, (len >= 3) as u32)",
         "Rejected counting a literal as a match length"),
        ("tally", "(near.min(token as usize), (len >= 3) as u32)",
         "(near.min(token as usize), (len > 3) as u32)",
         "Rejected missing the distance count for a three-byte match"),
    ):
        if original.count(marker) != 1:
            raise RuntimeError("missing grouped write mutation target")
        path.write_text(original.replace(marker, replacement))
        try:
            result = subprocess.run([bazel, "build", *flags, f"//{folder}/blocks"],
                                    stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
            if result.returncode == 0 or f"error: `{function}` has goals" not in result.stdout:
                raise RuntimeError(result.stdout)
        finally:
            path.write_text(original)
        print(message)


def check_loop_bound(folder, bazel, flags, mode, *, deferred=False):
    """Mutate a selector or planner bound and require a failed proof."""
    if mode == "blank":
        path = folder / "deflate/src/links.rt"
        marker, replacement = "from + 71 ≤ length data.now", "from + 70 ≤ length data.now"
        function = "links-blank"
        message = "Rejected the last eight-byte zero probe with only seven bytes left"
    elif mode in ("packed", "paired"):
        path = folder / "deflate/src/wide_plan.rt"
        if mode == "packed":
            marker, replacement = "(here >> 32)", "(here >> 31)"
            function = "wide_plan-packed"
            message = "Rejected leaking a token bit into the shorter suffix price"
        else:
            marker, replacement = "(8 ≤ end) ×", "(7 ≤ end) ×"
            function = "wide_plan-paired"
            message = "Rejected a suffix group starting before the part"
    elif mode in ("adjacent", "prepend"):
        path = folder / "deflate/src/wide_plan.rt"
        if mode == "adjacent":
            marker, replacement = "(2 ≤ i) × (i ≤ 8)", "(1 ≤ i) × (i ≤ 8)"
            function = "wide_plan-adjacent"
            message = "Rejected an adjacent pair with no left position"
        else:
            marker, replacement = "(next & HIGH).wrapping_add(first)", "next.wrapping_add(first)"
            function = "wide_plan-prepend"
            message = "Rejected retaining the next token tag in a literal"
    elif mode in ("plain-back", "plain-front"):
        path = folder / "deflate/src/wide_plan.rt"
        function = "wide_plan-ordinary"
        if mode == "plain-back":
            marker, replacement = "behind < 16 &&", "behind <= 16 &&"
            message = "Rejected an ordinary step reaching sixteen bytes back"
        else:
            marker, replacement = "&& ahead < 240", "&& ahead <= 240"
            message = "Rejected an ordinary step reaching 240 bytes forward"
    elif mode == "flags16":
        path = folder / "deflate/src/wide_plan.rt"
        marker, replacement = "7 + 2 * group", "6 + 2 * group"
        function = "wide_plan-flag_offset"
        message = "Rejected shifting all long-match flags back one byte"
    elif mode == "reach4":
        path = folder / "deflate/src/wide_plan.rt"
        marker, replacement = "    behind >= 4", "    behind >= 5"
        function = "wide_plan-needs_tail"
        message = "Rejected skipping the first active lane four positions back"
    elif mode in ("late", "late-limit", "late-early"):
        path = folder / "deflate/src/planned.rt"
        function = "planned-hurry"
        cursor = "next" if deferred else "at"
        if mode == "late":
            marker, replacement = f"step = steps[{cursor} + len - from];", "step = steps[at - from];"
            message = "Rejected reusing a stale plan word after advancing"
        elif mode == "late-limit":
            marker, replacement = "let last = stop.saturating_sub(1);", "let last = stop;"
            message = "Rejected a two-token step at the final reserved byte"
        else:
            marker, replacement = f"if distance > {cursor} || !holds", "if !holds"
            message = "Rejected a match before the beginning of the input"
    elif mode == "carry32":
        path = folder / "deflate/src/wide_plan.rt"
        marker, replacement = "(best >> 32).min", "(best >> 33).min"
        function = "wide_plan-carry"
        message = "Rejected losing one bit of the winning match price"
    elif mode == "min4":
        path = folder / "deflate/src/wide_plan.rt"
        marker, replacement = "(a | b | c | d) & 0xff < 4", "(a | b | c | d) & 0xff < 5"
        function = "wide_plan-minimum"
        message = "Rejected skipping shortening for a four-byte match"
    elif mode in ("lead-fast", "lead-tail"):
        path = folder / "deflate/src/planned.rt"
        if mode == "lead-fast":
            marker, replacement = "if stop - at < 2 { break; }", "if stop - at < 1 { break; }"
            function = "planned-hurry"
        else:
            marker, replacement = "if stop - at >= 2 {", "if stop - at >= 1 {"
            function = "planned-follow"
        message = f"Rejected {mode} taking two steps with one byte left"
    elif mode in ("smooth", "rebate"):
        path = folder / "deflate/src/lib.rt"
        if mode == "rebate":
            marker, replacement = "7 * samples + 1", "11 * samples + 1"
        else:
            marker, replacement = "(key, sum < samples * 4)", "(key, sum < samples * 6)"
        function = "stripe_key"
        message = "Rejected full matches outside the five-byte prefix class"
    elif mode == "narrow":
        path = folder / "deflate/src/planned.rt"
        marker, replacement = "left >= 8 && match8(data", "left >= 7 && match8(data"
        function = "planned-checked"
        message = "Rejected an eight-byte match probe with only seven bytes left"
    elif mode == "stable":
        path = folder / "deflate/src/lib.rt"
        marker, replacement = "if sum < samples * 5 { 5 }", "if sum < samples * 5 { 6 }"
        function = "stripe_key"
        message = "Rejected a stripe prefix longer than five bytes"
    elif mode in ("fused", "fused-candidate"):
        path = folder / "deflate/src/wide_plan.rt"
        state = "now" if mode == "fused-candidate" else "old"
        marker, replacement = f"255 + i < length costs.{state}", f"254 + i < length costs.{state}"
        function = "wide_plan-candidate" if mode == "fused-candidate" else "wide_plan-settle"
        message = "Rejected a fused suffix lookup one word past the slice"
    elif mode == "pair":
        path = folder / "deflate/src/wide_plan.rt"
        marker, replacement = "(2 ≤ i) × (i ≤ types.links-PART)", "(1 ≤ i) × (i ≤ types.links-PART)"
        function = "wide_plan-pair"
        message = "Rejected a suffix pair with only one position left"
    else:
        path = folder / "deflate/src/planned.rt"
        marker, replacement = "if stop - at >= 4 &&", "if stop - at >= 3 &&"
        function = "planned-follow"
        message = "Rejected four literal writes with only three bytes left"
    source = path.read_text()
    if source.count(marker) != 1:
        raise RuntimeError("missing proof mutation target")
    path.write_text(source.replace(marker, replacement))
    try:
        result = subprocess.run([bazel, "build", *flags, f"//{folder}/deflate"],
                                stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        diagnostic = f"error: `{function}` has goals" in result.stdout
        if mode == "min4":
            diagnostic |= (f"{folder}/deflate/proofs/Plans.antt:" in result.stdout
                           and "wide_plan-minimum-returns-clause-lengths" in result.stdout)
        if result.returncode == 0 or not diagnostic:
            raise RuntimeError(result.stdout)
    finally:
        path.write_text(source)
    print(message)


def check_distance(folder, bazel, flags):
    """A distance minus one equal to REACH is outside the window."""
    path = folder / "deflate/src/planned.rt"
    source = path.read_text()
    marker = "if back < REACH { back } else { 0 }"
    if source.count(marker) != 1:
        raise RuntimeError("missing direct link bound")
    path.write_text(source.replace(marker, marker.replace("<", "<=")))
    try:
        result = subprocess.run([bazel, "build", *flags, f"//{folder}/deflate"],
                                stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        if result.returncode == 0 or "error: `planned-distance` has goals" not in result.stdout:
            raise RuntimeError(result.stdout)
    finally:
        path.write_text(source)
    print("Rejected direct link one byte beyond the DEFLATE window")


def check_lead_count(folder, bazel, flags):
    """An undersized table must fail the verified planner's preconditions."""
    path = folder / "deflate/src/planned.rt"
    source = path.read_text()
    marker = "let lead_count = if has_short { 4 * PART } else { 2 * PART };"
    if source.count(marker) != 1:
        raise RuntimeError("missing compact lead count")
    path.write_text(source.replace(marker, marker.replace("2 * PART", "PART")))
    result = subprocess.run([bazel, "build", *flags, f"//{folder}/deflate"],
                            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    if result.returncode == 0 or "error: `planned-search` has goals" not in result.stdout:
        raise RuntimeError(result.stdout)
    print("Rejected undersized lead storage in the compact planner")


def check_history(folder, bazel, flags):
    """The planner must resume exactly where the stored prefix ends."""
    path = folder / "deflate/src/lib.rt"
    source = path.read_text()
    marker = "planned::search(history, data,"
    if source.count(marker) != 1:
        raise RuntimeError("missing history offset")
    path.write_text(source.replace(marker, "planned::search(0, data,"))
    try:
        result = subprocess.run([bazel, "build", *flags, f"//{folder}/deflate"],
                                stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        if result.returncode == 0 or "seeded-search-requires-goal" not in result.stdout:
            raise RuntimeError(result.stdout)
    finally:
        path.write_text(source)
    print("Rejected search restarting before the end of the history")


def workspace_profile(folder):
    """Apply the isolated workspace changes after the guarded level 6 build."""
    src = HERE / "workspace"
    subprocess.run(["git", "apply", "--directory", folder,
                    src / "deflate.patch", src / "driver.patch"], check=True)
    for crate, extra in (("blocks", "writer.rt"), ("deflate", "search.rt")):
        path = folder / crate / "src/lib.rt"
        path.write_text(path.read_text() + (src / extra).read_text())


def check_tokens(folder, bazel, flags):
    """A nonempty saved token buffer may still have the wrong length."""
    path = folder / "blocks/src/lib.rt"
    source = path.read_text()
    marker = "if tokens.len() != capacity {"
    if source.count(marker) != 1:
        raise RuntimeError("missing token size check")
    path.write_text(source.replace(marker, "if tokens.is_empty() {"))
    try:
        result = subprocess.run([bazel, "build", *flags, f"//{folder}/blocks"],
                                stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        if result.returncode == 0 or "error: `impl-Writer-tokens` has goals" not in result.stdout:
            raise RuntimeError(result.stdout)
    finally:
        path.write_text(source)
    print("Rejected reuse of a token buffer with an unchecked length")


def check_target(driver, bazel, flags, grain=False):
    """Check the stripe walk even when it wraps within the array."""
    path = driver / "src/team.rt"
    source = path.read_text()
    if grain:
        marker, replacement = "let at = lane + 2 * step;", "let at = lane + step;"
    else:
        marker = "\n    (lane + distance) % n"
        replacement = marker.replace("distance", "distance + 1")
    if source.count(marker) != 1:
        raise RuntimeError("missing target calculation")
    path.write_text(source.replace(marker, replacement))
    try:
        result = subprocess.run([bazel, "build", *flags, f"//{driver}:stripes"],
                                stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        if result.returncode == 0 or "error: `team-target` has goals" not in result.stdout:
            raise RuntimeError(result.stdout)
    finally:
        path.write_text(source)
    print("Rejected a mixed-parity scan" if grain else "Rejected a scan starting on the next stripe")


def check_participants(driver, bazel, flags):
    """Omitting the caller would let a group start before routing finishes."""
    path = driver / "src/team.rt"
    source = path.read_text()
    marker = "\n    2 + (n - 2 - i) / groups"
    if source.count(marker) != 1:
        raise RuntimeError("missing participant count")
    path.write_text(source.replace(marker, marker.replace("2 +", "1 +")))
    try:
        result = subprocess.run([bazel, "build", *flags, f"//{driver}:stripes"],
                                stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        if result.returncode == 0 or "error: `team-participants` has goals" not in result.stdout:
            raise RuntimeError(result.stdout)
    finally:
        path.write_text(source)
    print("Rejected a dispatch group missing its caller")


def check_boundary(driver, bazel, flags, shift=False):
    """Moving past the reserved row margin must fail the postcondition."""
    path = driver / "src/team.rt"
    source = path.read_text()
    if shift:
        marker, changed, function = "120 { margin }", "120 { margin + 1 }", "team-transfer"
    else:
        marker, changed, function = "margin + step }", "margin + step + 1 }", "team-boundary"
    if source.count(marker) != 1:
        raise RuntimeError("missing boundary shift")
    path.write_text(source.replace(marker, changed))
    try:
        result = subprocess.run([bazel, "build", *flags, f"//{driver}:stripes"],
                                stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        if result.returncode == 0 or f"error: `{function}` has goals" not in result.stdout:
            raise RuntimeError(result.stdout)
    finally:
        path.write_text(source)
    print("Rejected a cut beyond the reserved margin")


def check_destination(driver, bazel, flags):
    """An in-bounds write one byte too early can destroy the preceding row."""
    path = driver / "src/team.rt"
    source = path.read_text()
    marker = "let dst = at + i - 1;"
    if source.count(marker) != 1:
        raise RuntimeError("missing in-place destination")
    path.write_text(source.replace(marker, "let dst = at + i - 2;"))
    result = subprocess.run([bazel, "build", *flags, f"//{driver}:stripes"],
                            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    if result.returncode == 0 or "error: `team-filter_backwards` has goals" not in result.stdout:
        raise RuntimeError(result.stdout)
    print("Rejected overwrite of the preceding raw row")


def adaptive_drivers(folder, driver):
    """Link the same framing and worker tree to level 1 and adaptive search."""
    photo = folder / "photo"
    for part in ("src", "proofs"):
        shutil.copytree(ROOT / "bench/photo" / part, photo / part)
    build = (ROOT / "bench/photo/BUILD.bazel").read_text()
    (photo / "BUILD.bazel").write_text(
        build.replace("@rattle//examples/zlib/blocks", f"//{folder}/blocks"))
    with (photo / "src/lib.rt").open("a") as lib:
        lib.write("\n" + (HERE / "fragment.rt").read_text())

    variants = {}
    marker = "6, Kernels::None, &mut stream"
    for name in ("one", "adaptive"):
        target = folder / name
        shutil.copytree(driver, target)
        path = target / "src/main.rt"
        text = path.read_text()
        if text.count(marker) != 2:
            raise ValueError("expected exactly two stripe compression calls")
        if name == "one":
            text = text.replace(marker, "1, Kernels::None, &mut stream")
            text = text.replace("[0x78, 0x9c]", "[0x78, 0x01]")
        else:
            text = text.replace("use deflate::Kernels;", "")
            text = text.replace(f"deflate::deflate(filtered, {marker})",
                                "photo::deflate(filtered, &mut stream, photo::Policy::Adaptive)")
            text = text.replace(f"deflate::fragment(filtered, {marker})",
                                "photo::fragment(filtered, &mut stream)")
            build = target / "BUILD.bazel"
            build.write_text(build.read_text().replace(f"//{folder}/deflate", f"//{photo}"))
        path.write_text(text)
        variants[f"stripes-{name}"] = target
    return variants


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check-target", action="store_true", help="check only the scan index mutation")
    parser.add_argument("--check-proof", action="store_true")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--avx512", action="store_true",
                      help="use Rattle's AVX-512 kernels in a separate level 6 driver")
    mode.add_argument("--compact", action="store_true",
                      help="build the smaller AVX-512 planner and token buffers")
    mode.add_argument("--balanced", action="store_true",
                      help="use a 24K token queue and 16-bit hashes in the compact planner")
    mode.add_argument("--short", action="store_true",
                      help="use three-byte keys throughout level 6 search")
    mode.add_argument("--residual", action="store_true",
                      help="select level 6 keys from sampled Paeth residuals")
    mode.add_argument("--residual20", action="store_true",
                      help="sample Paeth residuals with a 20 Ki-token queue")
    mode.add_argument("--handoff", action="store_true",
                      help="compare a completion barrier and alternating result slots")
    mode.add_argument("--layout", choices=("shared", "fused", "packed", "smallindex", "alternating",
                                            "stable", "fixed3", "fixed4", "fixed5"),
                      help="vary planner storage, hash widths and stripe prefix lengths")
    mode.add_argument("--reuse", choices=("ring256", "ring8"),
                      help="cache adjacent suffix prices in a circular buffer on Plain 8")
    mode.add_argument("--adjacent", choices=("staged", "expanded"),
                      help="stage both match prices or expand the scalar recurrence on Plain 8")
    mode.add_argument("--settle", choices=("roll8", "plain4", "plain8"),
                      help="vary the reverse loop width and cover checks on Single Write")
    mode.add_argument("--reach", choices=("flags16", "reach4", "flags16-reach4"),
                      help="vary long-match flags and masked stores on Single Write")
    mode.add_argument("--writes", choices=("delay", "group", "groupcache", "singlewrite"),
                      help="defer the leading literal and combine token writes on Late Both")
    mode.add_argument("--tokens", choices=("late", "late-limit", "late-early", "late-both"),
                      help="delay checking the next plan word in Lead Fast")
    mode.add_argument("--carry", choices=("splitmin", "splitcmp", "carry32"),
                      help="vary how Lead Fast carries the next suffix price")
    mode.add_argument("--combined", choices=("lead-shift4", "min4", "lead-min4"),
                      help="combine grouped planner checks with optional leading literals")
    mode.add_argument("--emission", choices=("lead-fast", "lead-tail", "lead-both"),
                      help="try a leading literal in one or both token loops")
    mode.add_argument("--shortening", choices=("smooth", "whole", "whole4", "shift4", "quarter", "rebate"),
                      help="vary when the reverse planner tries a match one byte shorter")
    mode.add_argument("--look", action="store_true",
                      help="sample before retrying zero-run linking in Assist")
    mode.add_argument("--blank", action="store_true",
                      help="batch links for zero runs in the Assist encoder")
    mode.add_argument("--grain", action="store_true",
                      help="compare fixed and stealable second stripes on each Plain 8 worker")
    mode.add_argument("--steal", action="store_true",
                      help="allow workers to take pending Plain 8 stripes")
    mode.add_argument("--dispatch", action="store_true",
                      help="release the Shift workers through separate start barriers")
    mode.add_argument("--shift", action="store_true",
                      help="move the first two cuts when a flat stripe precedes two busy stripes")
    mode.add_argument("--probe", choices=("early", "word", "narrow"),
                      help="vary planned match validation in the stable eight-worker build")
    mode.add_argument("--suffix", choices=("ordered", "dual", "pair", "guards"),
                      help="compare paired suffix costs and vectorized cover checks")
    mode.add_argument("--cost", choices=("literal", "batch", "quads"),
                      help="vary the DEFLATE token or suffix cost loop in the handoff driver")
    mode.add_argument("--lean", action="store_true",
                      help="omit unused secondary links and drain the bit writer at 2 KiB")
    mode.add_argument("--direct", action="store_true",
                      help="read scalar match candidates directly from the link ring")
    mode.add_argument("--reserved", action="store_true",
                      help="reserve the retry capacity in the workspace driver")
    mode.add_argument("--workspace", action="store_true",
                      help="reuse selected DEFLATE buffers on each fixed worker")
    mode.add_argument("--guarded", action="store_true",
                      help="skip the short output buffer for noise-like stripes")
    mode.add_argument("--lanes", action="store_true",
                      help="measure bounded shifts of the in-place stripe boundaries")
    mode.add_argument("--majority", action="store_true",
                      help="use the fraction of small residuals to select history search keys")
    mode.add_argument("--history", action="store_true",
                      help="seed each stripe with a suffix of the previous filtered rows")
    mode.add_argument("--adaptive", action="store_true",
                      help="also build level 1 and adaptive stripes")
    mode.add_argument("--single-idat", action="store_true",
                        help="build the original stripe framing control from git")
    args = parser.parse_args()
    if args.check_target and not (args.grain or args.steal):
        parser.error("--check-target requires --grain or --steal")
    os.chdir(ROOT)
    local = RATTLE / "rattle/build/bazel"
    bazel = os.environ.get("BAZEL") or (local if local.is_file() else "bazel")
    with tempfile.TemporaryDirectory(dir=ROOT, prefix="stripe_") as tmp:
        folder = Path(tmp).relative_to(ROOT)
        if args.look:
            args.blank = True
        if args.grain or args.blank:
            args.steal = True
        if args.adjacent or args.reuse or args.steal:
            args.settle = "plain8"
        if args.settle or args.reach:
            args.writes = "singlewrite"
        if args.writes:
            args.tokens = "late-both"
        if args.carry or args.tokens:
            args.emission = "lead-fast"
        minimum = args.combined in ("min4", "lead-min4")
        if args.combined:
            args.shortening = "shift4"
            if args.combined.startswith("lead-"):
                args.emission = "lead-fast"
        if args.dispatch or args.shortening or args.emission:
            args.shift = True
        if args.shift:
            args.probe = "narrow"
        if args.probe:
            args.layout = "stable"
        handoff = args.handoff or bool(args.cost or args.suffix or args.layout)
        lean = args.lean or handoff
        direct = args.direct or lean
        reserved = args.reserved or direct
        workspace = args.workspace or reserved
        guarded = args.guarded or workspace
        scheduling = args.lanes or guarded
        majority = args.majority or scheduling
        history = args.history or majority
        sampled = args.residual or args.residual20 or history
        balanced = args.balanced or args.short or sampled
        compact = args.compact or balanced
        wide = args.avx512 or compact
        prepare(folder, wide)
        if compact:
            subprocess.run(["git", "apply", "--directory", folder, HERE / "compact.patch"], check=True)
            if balanced:
                expand_search(folder, 20 if args.residual20 or history else 24,
                              bits=15 if args.layout == "smallindex" else 16)
            if args.short or sampled:
                select_keys(folder, sampled, majority)
        driver = folder / "driver"
        for name in ("src", "proofs"):
            shutil.copytree(HERE / name, driver / name)
        shutil.copy(ROOT / "pngcodec/src/frame.rt", driver / "src")
        if history:
            for base, patch, crate, extra in (
                (folder, "history.patch", folder / "deflate", "history.rt"),
                (driver, "history-driver.patch", driver, "overlap.rt"),
            ):
                subprocess.run(["git", "apply", "--directory", base, HERE / patch], check=True)
                path = crate / "src" / ("main.rt" if crate == driver else "lib.rt")
                path.write_text(path.read_text() + (HERE / extra).read_text())
        if scheduling:
            lanes = HERE / "lanes"
            subprocess.run(["git", "apply", "--directory", driver, lanes / "driver.patch"], check=True)
            team = driver / "src/team.rt"
            marker = "// The destination starts"
            original = team.read_text()
            filtering = original[original.index(marker):]
            team.write_text((lanes / "team.rt").read_text() + "\n" +
                            (lanes / "plan.rt").read_text() + "\n" + filtering)
            if guarded:
                main = driver / "src/main.rt"
                marker = "Vec::zeroed(skip + size - size / 8)"
                src = main.read_text()
                if src.count(marker) != 1:
                    raise ValueError("missing short destination")
                capacity = "if noisy(&data[history..]) { size + size / 64 + 4096 } else { size - size / 8 }"
                main.write_text(src.replace(marker, f"Vec::zeroed(skip + ({capacity}))") +
                                (lanes / "guard.rt").read_text())
        binary = "stripes"
        if args.single_idat:
            (driver / "src/team.rt").unlink()
            old = "15fabfd:bench/stripes/proofs/Invariants.antt"
            (driver / "proofs/Invariants.antt").write_bytes(subprocess.check_output(["git", "show", old]))
            binary = "single-idat"
            for path in ("bench/stripes/src/main.rt", "pngcodec/src/frame.rt"):
                content = subprocess.check_output(["git", "show", "15fabfd:" + path])
                (driver / "src" / Path(path).name).write_bytes(content)
        template = (HERE / "BUILD.template").read_text()
        if wide:
            profiles = ("compact", "balanced", "short", "residual", "residual20",
                        "history", "majority", "lanes", "guarded", "workspace", "reserved", "direct", "lean",
                        "handoff")
            profile = next((name for name in profiles if getattr(args, name)), "wide")
            binary = "stripes-" + profile
            path = driver / "src/main.rt"
            source = path.read_text()
            if source.count("Kernels::None") != 2:
                raise ValueError("expected both kernel choices")
            path.write_text(source.replace("Kernels::None", "Kernels::Avx512"))
            template = template.replace("    o3 = True,", f'    o3 = True,\n    processor = "{PROCESSOR}",')
        if workspace:
            workspace_profile(folder)
        for enabled, patch in ((reserved, "reserve"), (direct, "direct"), (lean, "lean")):
            if enabled:
                subprocess.run(["git", "apply", "--directory", folder,
                                HERE / "workspace" / f"{patch}.patch"], check=True)
        if handoff:
            subprocess.run(["git", "apply", "--directory", folder,
                            HERE / "lanes/handoff.patch"], check=True)
        if args.cost:
            subprocess.run(["git", "apply", "--directory", folder,
                            HERE / "cost" / f"{args.cost}.patch"], check=True)
            binary = "stripes-" + args.cost
        stable = args.layout in ("stable", "fixed3", "fixed4", "fixed5")
        if args.layout:
            both = stable or args.layout in ("packed", "smallindex", "alternating")
            patches = ("fused", "shared") if both else (args.layout,)
            if stable or args.layout == "alternating":
                patches += ("alternating",)
            if stable:
                stable_keys(folder, args.layout)
                patches += ("stable",)
            if args.probe:
                patches += ("early", "word") if args.probe == "word" else (args.probe,)
            for patch in patches:
                subprocess.run(["git", "apply", "--directory", folder,
                                HERE / "layout" / f"{patch}.patch"], check=True)
            binary = "stripes-" + (args.probe or args.layout)
        if args.shift:
            subprocess.run(["git", "apply", "--directory", folder, HERE / "lanes/shift.patch"], check=True)
            binary = "stripes-shift"
        if args.dispatch:
            subprocess.run(["git", "apply", "--directory", folder, HERE / "lanes/dispatch.patch"], check=True)
            binary = "stripes-dispatch"
        emission = ("lead-fast", "lead-tail") if args.emission == "lead-both" else (args.emission,)
        if args.emission:
            for change in emission:
                subprocess.run(["git", "apply", "--directory", folder,
                                HERE / "cost" / f"{change}.patch"], check=True)
            binary = "stripes-" + args.emission
        if args.tokens:
            token_patches = ["late"]
            if args.tokens in ("late-limit", "late-both"):
                token_patches.append("late-limit")
            if args.tokens in ("late-early", "late-both"):
                token_patches.append("late-early")
            for patch in token_patches:
                subprocess.run(["git", "apply", "--directory", folder,
                                HERE / "cost" / f"{patch}.patch"], check=True)
            binary = "stripes-" + args.tokens
        if args.writes:
            writes = ["delay"]
            if args.writes != "delay":
                writes.append("group")
            if args.writes in ("groupcache", "singlewrite"):
                writes.append(args.writes)
            for patch in writes:
                subprocess.run(["git", "apply", "--directory", folder,
                                HERE / "cost" / f"{patch}.patch"], check=True)
            binary = "stripes-" + args.writes
        if args.settle:
            patches = ("plain4", "plain8") if args.settle == "plain8" else (args.settle,)
            for patch in patches:
                subprocess.run(["git", "apply", "--directory", folder,
                                HERE / "layout" / f"{patch}.patch"], check=True)
            binary = "stripes-" + args.settle
        if args.steal:
            subprocess.run(["git", "apply", "--directory", folder, HERE / "lanes/steal.patch"], check=True)
            binary = "stripes-steal"
        if args.blank:
            subprocess.run(["git", "apply", "--directory", folder, HERE / "layout/blank.patch"], check=True)
            binary = "stripes-blank"
        if args.look:
            subprocess.run(["git", "apply", "--directory", folder, HERE / "layout/look.patch"], check=True)
            binary = "stripes-look"
        if args.grain:
            subprocess.run(["git", "apply", "--directory", folder, HERE / "lanes/grain.patch"], check=True)
            binary = "stripes-grain"
        if args.reuse:
            patches = ("ring256", "ring8") if args.reuse == "ring8" else ("ring256",)
            for patch in patches:
                subprocess.run(["git", "apply", "--directory", folder,
                                HERE / "layout" / f"{patch}.patch"], check=True)
            binary = "stripes-" + args.reuse
        if args.adjacent:
            patches = ("staged", "expanded") if args.adjacent == "expanded" else ("staged",)
            for patch in patches:
                subprocess.run(["git", "apply", "--directory", folder,
                                HERE / "layout" / f"{patch}.patch"], check=True)
            binary = "stripes-" + args.adjacent
        if args.reach:
            for patch in args.reach.split("-"):
                subprocess.run(["git", "apply", "--directory", folder,
                                HERE / "layout" / f"{patch}.patch"], check=True)
            binary = "stripes-" + args.reach
        if args.carry:
            subprocess.run(["git", "apply", "--directory", folder,
                            HERE / "layout" / f"{args.carry}.patch"], check=True)
            binary = "stripes-" + args.carry
        if args.shortening:
            changes = {
                "shift4": ("whole4",),  # Only combine the four cover checks.
                "whole4": ("whole", "whole4"),
                "quarter": ("whole", "whole4", "quarter"),
                "rebate": ("smooth", "rebate"),
            }.get(args.shortening, (args.shortening,))
            for change in changes:
                subprocess.run(["git", "apply", "--directory", folder,
                                HERE / "layout" / f"{change}.patch"], check=True)
            binary = "stripes-" + args.shortening
        if minimum:
            subprocess.run(["git", "apply", "--directory", folder, HERE / "layout/min4.patch"], check=True)
        if args.combined:
            binary = "stripes-" + args.combined
        if args.suffix:
            # Ordered moves the two independent match lookups ahead. Dual
            # expands the recurrence, then pair evaluates it with SIMD.
            chain = ("ordered", "dual", "pair")
            patches = ("guards",) if args.suffix == "guards" else chain[:chain.index(args.suffix)+1]
            for patch in patches:
                subprocess.run(["git", "apply", "--directory", folder,
                                HERE / "suffix" / f"{patch}.patch"], check=True)
            binary = "stripes-" + args.suffix
        (driver / "BUILD.bazel").write_text(template.replace("PREFIX", str(folder)))
        drivers = {binary: driver}
        if args.adaptive:
            drivers.update(adaptive_drivers(folder, driver))
        targets = [f"//{path}:stripes" for path in drivers.values()]
        flags = ["--define=variant=assembly"] if wide else []
        subprocess.run([bazel, "build", *flags, *targets, "//bench:driver"], check=True)
        output = ROOT / ".work/bench"
        output.mkdir(parents=True, exist_ok=True)
        binaries = {name: path / "stripes" for name, path in drivers.items()}
        binaries["serial-wide" if wide else "rattle-png"] = "bench/driver"
        for name, path in binaries.items():
            subprocess.run(["install", "-m", "755", Path("bazel-bin") / path, output / name],
                           check=True)
        if args.steal and (args.check_proof or args.check_target):
            check_target(driver, bazel, flags, args.grain)
        if args.check_proof:
            if args.blank:
                check_loop_bound(folder, bazel, flags, "blank")
            if args.reuse:
                for change in ("packed", "paired"):
                    check_loop_bound(folder, bazel, flags, change)
            if args.adjacent:
                for change in ("adjacent", "prepend"):
                    check_loop_bound(folder, bazel, flags, change)
            if args.settle in ("plain4", "plain8"):
                for change in ("plain-back", "plain-front"):
                    check_loop_bound(folder, bazel, flags, change)
            if args.reach:
                for change in args.reach.split("-"):
                    check_loop_bound(folder, bazel, flags, change)
            if args.carry == "carry32":
                check_loop_bound(folder, bazel, flags, "carry32")
            if minimum:
                check_loop_bound(folder, bazel, flags, "min4")
            if args.writes == "singlewrite":
                check_writes(folder, bazel, flags)
            if args.tokens:
                for change in token_patches:
                    check_loop_bound(folder, bazel, flags, change, deferred=bool(args.writes))
            if args.emission and args.tokens not in ("late-limit", "late-both"):
                for change in emission:
                    check_loop_bound(folder, bazel, flags, change)
            if args.shortening in ("smooth", "rebate"):
                check_loop_bound(folder, bazel, flags, args.shortening)
            if args.probe == "narrow":
                check_loop_bound(folder, bazel, flags, "narrow")
            if args.layout == "stable":
                check_loop_bound(folder, bazel, flags, "stable")
            if stable or args.layout in ("fused", "packed", "smallindex", "alternating"):
                check_loop_bound(folder, bazel, flags, "fused-candidate" if args.adjacent else "fused")
            if args.cost == "batch" or args.suffix in ("ordered", "dual", "pair"):
                check_loop_bound(folder, bazel, flags, "pair" if args.suffix else "batch")
            if workspace:
                check_tokens(folder, bazel, flags)
            if args.dispatch:
                check_participants(driver, bazel, flags)
            if scheduling:
                check_boundary(driver, bazel, flags, args.shift)
            if not args.single_idat:
                check_destination(driver, bazel, flags)
            if history:
                check_history(folder, bazel, flags)
            if direct:
                check_distance(folder, bazel, flags)
            elif compact:
                check_lead_count(folder, bazel, flags)
            check_final_flag(folder, bazel)


if __name__ == "__main__":
    main()
