"""Cuts: whether two clips are the same clip, one a copy or a cut of the other, and not only alike, told from
hashes of their frames. A shorter clip's opening seconds are looked for early in the longer clip (past a studio's
intro), then the two are checked again further in, inside any black bars, as they are or mirrored left to right.
The duplicates mode (stashnet_duplicates) asks it of the pairs that look alike.
"""

import collections
import functools
import subprocess
import tempfile

import stashnet_core as core
import stashnet_frames

DUPLICATE_BITS = 10  # most differing bits (of 64) for two frames to count as the same
DUPLICATE_RATE = 4  # frames per second read from a clip
DUPLICATE_WINDOW = 10  # seconds read from the start of each clip: a cut must start within this much of the longer
DUPLICATE_CUT_SECONDS = 3  # the opening a shorter clip must share with the longer one; shorter clips never count
DUPLICATE_SHARE = 0.8  # share of those opening frames that must match
DUPLICATE_MIDDLE = (0.35, 0.75)  # where in the shorter clip a cut is checked again against the longer one
DUPLICATE_MIDDLE_SECONDS = 2  # read at each of those points, with 1 s of slack either side in the longer clip
DUPLICATE_MIDDLE_BITS = 9  # most differing bits there, on average, for the cut to hold
DUPLICATE_BARS = 0.8  # a clip whose picture fills less of its width or height than this has black bars
DUPLICATE_CHECK = 3  # version of middle_matches(): saved verdicts of another version are checked again
DUPLICATE_FLAT = 8  # a frame hash with fewer bits set (or more than 64 minus this) is a flat picture: black, a fade
DUPLICATE_COMMON = 10  # an item that opens like more items than this has an intro (a studio's), so look past it


def dhash_rows(raw):
    """64-bit difference hashes of the 9x8 grey frames in `raw`: the same clip at another resolution or bitrate
    hashes alike."""
    px = core.np.frombuffer(raw, core.np.uint8)
    px = px[:px.size // 72 * 72].reshape(-1, 8, 9).astype(int)
    return [int("".join("1" if d else "0" for d in (f[:, 1:] > f[:, :-1]).ravel()), 2) for f in px]


# a frame's hash mirrored left to right, a byte at a time: each byte is a row of the 9x8 frame, and mirroring a row
# reverses its bits and turns every "brighter than the pixel on its left" around
_MIRROR = None


def mirror(hashes):
    """The hashes of the same frames mirrored left to right, worked out from the hashes: nothing is read again."""
    global _MIRROR
    if _MIRROR is None:
        _MIRROR = core.np.array([~int(f"{v:08b}"[::-1], 2) & 0xFF for v in range(256)], core.np.uint8)
    return _MIRROR[core.np.asarray(hashes, core.np.uint64).astype(">u8").view(core.np.uint8)].view(">u8").astype(core.np.uint64)


def hashes_at(path, at, seconds):
    """Hashes of `seconds` of the clip from `at` seconds in, DUPLICATE_RATE a second. Frames no other frame refers to
    aren't decoded: 1.46x faster on 12 clips, with hashes within 7 bits of every frame decoded (0.4 on average), so
    hashes saved either way still compare."""
    with stashnet_frames.on_disk(path) as local:
        r = subprocess.run(["ffmpeg", "-v", "quiet", "-threads", "1", "-skip_loop_filter", "all", "-skip_frame",
                            "noref", *(["-ss", f"{at:.2f}"] if at > 0 else []), "-i", local, "-t", str(seconds),
                            "-vf", f"fps={DUPLICATE_RATE},scale=9:8,format=gray", "-f", "rawvideo", "-"],
                           capture_output=True, timeout=120)
    return core.np.array(dhash_rows(r.stdout), core.np.uint64)


def frame_hashes(path):
    """{"seq": hex hashes of the clip's first DUPLICATE_WINDOW seconds, 16 digits each}."""
    return {"seq": _seq_text(hashes_at(path, 0, DUPLICATE_WINDOW))}


def _seq_text(hashes):
    return "".join(f"{int(h):016x}" for h in hashes)


@functools.lru_cache(maxsize=None)
def _parse_seq(text):
    """The hashes in a saved "seq": parsed once per clip, as a duplicates call compares each clip in many pairs."""
    return core.np.frombuffer(bytes.fromhex(text), ">u8").astype(core.np.uint64)


def _seq(h):
    return _parse_seq(h["seq"])


def _distances(short, long):
    """Differing bits of each of `short`'s frames against `long` shifted by each possible offset:
    [offset, frame]."""
    n = len(short)
    if len(long) < n:
        return core.np.zeros((0, n), core.np.int64)
    diff = core.np.lib.stride_tricks.sliding_window_view(long, n) ^ short  # [offset, frame]
    if hasattr(core.np, "bitwise_count"):  # numpy 2
        return core.np.bitwise_count(diff).astype(core.np.int64)
    return core.np.unpackbits(diff.view(core.np.uint8), axis=-1).reshape(diff.shape + (64,)).sum(-1)


def cut_start(short, long, after=0):
    """Seconds into the longer clip where the shorter one's opening DUPLICATE_CUT_SECONDS turn up (within its first
    DUPLICATE_WINDOW seconds, DUPLICATE_SHARE of the frames matching), None if they don't. Cheap, from cached
    hashes, but clips that only share an opening pass too: middle_matches() tells them apart. The shorter clip's
    opening is looked for from `after` frames in (see _opening()); None when it has no picture there."""
    opening, skipped = _opening(short["seq"], after)
    long = _seq(long)
    n = DUPLICATE_CUT_SECONDS * DUPLICATE_RATE
    if len(opening) < n or len(long) < n:
        return None
    d = _distances(opening, long)
    if not ((d <= DUPLICATE_BITS).mean(1) >= DUPLICATE_SHARE).any():  # a copy mirrored left to right
        d = _distances(mirror(opening), long)
    ok = (d <= DUPLICATE_BITS).mean(1) >= DUPLICATE_SHARE
    if not ok.any():
        return None
    start = int(core.np.where(ok, d.mean(1), core.np.inf).argmin()) - skipped
    return max(start, 0) / DUPLICATE_RATE if start > -DUPLICATE_RATE else None


@functools.lru_cache(maxsize=None)
def _opening(text, after=0):
    """(hashes, frames skipped) of the shorter item's opening that cut_start() looks for: the first
    DUPLICATE_CUT_SECONDS of its saved seconds, from `after` frames in, where the picture isn't flat and changes.
    Many scenes open with their studio's logo or a fade from black, the same in every scene of that studio; looking
    past it, scenes that only share the intro don't open alike. Without such a stretch, the first one that isn't
    flat; none (no hashes) when it's all flat, as a black opening is no clue."""
    seq = _parse_seq(text)
    n = DUPLICATE_CUT_SECONDS * DUPLICATE_RATE
    if len(seq) < n:
        return seq, 0
    bits = _bit_counts(seq)
    flat = (bits < DUPLICATE_FLAT) | (bits > 64 - DUPLICATE_FLAT)
    starts = core.np.arange(after, len(seq) - n + 1)
    if not len(starts):
        return seq[:0], 0
    plain = core.np.convolve(flat, core.np.ones(n, core.np.int64), "valid")[starts] * 4 <= n
    # changed[a, b]: frame b differs from frame a; summed from a over the window by a running total
    changed = (_bit_counts((seq[:, None] ^ seq[None, :]).ravel()).reshape(len(seq), len(seq)) > DUPLICATE_BITS)
    total = core.np.concatenate([core.np.zeros((len(seq), 1), core.np.int64), core.np.cumsum(changed, axis=1)], axis=1)
    lively = plain & ((total[starts, starts + n] - total[starts, starts]) * 4 >= n)
    if not plain.any():
        return seq[:0], 0
    s = int(starts[core.np.argmax(lively)] if lively.any() else starts[core.np.argmax(plain)])
    return seq[s:s + n], s


def _bit_counts(x):
    """Bits set in each of the uint64 hashes `x`."""
    if hasattr(core.np, "bitwise_count"):  # numpy 2
        return core.np.bitwise_count(x).astype(core.np.int64)
    return core.np.unpackbits(x.view(core.np.uint8)).reshape(len(x), 64).sum(-1)


def unboxed_hashes_at(path, at, seconds):
    """(hashes, has bars) like hashes_at(), but of the picture inside the black bars around it, if any: in a clip
    that's mostly bars, the 9x8 hash of the whole frame is mostly the bars, so different clips hash alike."""
    with stashnet_frames.on_disk(path) as local:
        r = subprocess.run(["ffmpeg", "-v", "quiet", "-threads", "1", "-skip_loop_filter", "all", "-skip_frame",
                            "noref", *(["-ss", f"{at:.2f}"] if at > 0 else []), "-i", local, "-t", str(seconds),
                            "-vf", f"fps={DUPLICATE_RATE},scale=64:48,format=gray", "-f", "rawvideo", "-"],
                           capture_output=True, timeout=120)
    px = core.np.frombuffer(r.stdout, core.np.uint8)
    px = px[:px.size // 3072 * 3072].reshape(-1, 48, 64).astype(float)
    if not len(px):
        return core.np.zeros(0, core.np.uint64), False
    lit = px.max(0) > 24
    rows, cols = core.np.flatnonzero(lit.any(1)), core.np.flatnonzero(lit.any(0))
    bars = len(rows) >= 8 and len(cols) >= 9 and (rows[-1] - rows[0] + 1 < DUPLICATE_BARS * 48
                                                  or cols[-1] - cols[0] + 1 < DUPLICATE_BARS * 64)
    if bars:
        px = px[:, rows[0]:rows[-1] + 1, cols[0]:cols[-1] + 1]
    grid = core.np.stack([core.np.stack([c.mean((1, 2)) for c in core.np.array_split(band, 9, axis=2)], -1)
                     for band in core.np.array_split(px, 8, axis=1)], 1)  # each frame shrunk to 9x8
    bits = (grid[:, :, 1:] > grid[:, :, :-1]).reshape(len(px), 64)
    return core.np.packbits(bits, axis=1).view(">u8").ravel().astype(core.np.uint64), bars


def _close(a, b):
    """Two seconds `a` turn up in `b`, as they are or mirrored, allowing the slack `b` has: DUPLICATE_MIDDLE_BITS on
    average at the best offset."""
    return len(a) >= DUPLICATE_RATE and len(b) >= len(a) and min(
        _distances(a, b).mean(1).min(), _distances(mirror(a), b).mean(1).min()) <= DUPLICATE_MIDDLE_BITS


def middle_matches(short, long, start):
    """The shorter item still matches the longer one, `start` seconds into it, at DUPLICATE_MIDDLE of its length:
    rules out clips that share only an opening, like a compilation or another cut from the same shoot. A point
    that matches is checked again inside the black bars when either item has them: different clips with the same
    bars (and an ad spliced in) otherwise match. Clips without bars need no second read. An item's `offset` is
    where it starts in its file (a marker's start in its scene)."""
    for frac in DUPLICATE_MIDDLE:
        at = max(0.0, min(frac * short["duration"], short["duration"] - DUPLICATE_MIDDLE_SECONDS))
        spans = ((short["path"], short.get("offset", 0) + at, DUPLICATE_MIDDLE_SECONDS),
                 (long["path"], long.get("offset", 0) + start + at - 1, DUPLICATE_MIDDLE_SECONDS + 2))
        if not _close(*(hashes_at(*span) for span in spans)):
            return False
        (a, bars_a), (b, bars_b) = (unboxed_hashes_at(*span) for span in spans)
        if (bars_a or bars_b) and not _close(a, b):
            return False
    return True


def mirrored_match(cache, keys, short, long):
    """True when the shorter item's opening turns up in the longer one only mirrored left to right: from the hashes
    frames.json keeps, nothing is read. False when it turns up as it is, or can't be told (no saved hashes)."""
    a, b = cache.get(keys.get(short)) or {}, cache.get(keys.get(long)) or {}
    if "seq" not in a or "seq" not in b:
        return False
    opening, long_seq = _opening(a["seq"])[0], _seq(b)
    n = DUPLICATE_CUT_SECONDS * DUPLICATE_RATE
    if len(opening) < n or len(long_seq) < n:
        return False
    found = lambda o: bool(((_distances(o, long_seq) <= DUPLICATE_BITS).mean(1) >= DUPLICATE_SHARE).any())
    return not found(opening) and found(mirror(opening))


def opening_starts(pairs, openings, unlike=frozenset(), found_unlike=None):
    """{(shorter, longer): seconds into the longer where the shorter starts, or None} of `pairs`, from the saved
    `openings`. An item that opens like more than DUPLICATE_COMMON others opens with an intro (a studio's animated
    logo): where it's the shorter one, it's looked for again further in, until its saved seconds run out. Pairs in
    `unlike` are known not to open alike from their start (an earlier run), so their openings aren't compared
    again; found_unlike, a set, gets every pair that doesn't."""
    after = {}
    starts = {pair: None if pair in unlike else _cut_start(openings[pair[0]], openings[pair[1]]) for pair in pairs}
    if found_unlike is not None:
        found_unlike.update(pair for pair, start in starts.items() if start is None)
    for _ in range(DUPLICATE_WINDOW // DUPLICATE_CUT_SECONDS):
        common = collections.Counter(c for pair, start in starts.items() if start is not None for c in pair)
        again = {c for c, n in common.items() if n > DUPLICATE_COMMON}
        if not again:
            break
        for c in again:
            opening, skipped = _opening(openings[c]["seq"], after.get(c, 0))
            after[c] = skipped + len(opening)
        for (short, long) in starts:
            if short in again:
                starts[short, long] = _cut_start(openings[short], openings[long], after[short])
    return starts


def _cut_start(short, long, after=0):
    """cut_start(), once per pair of openings per prepare_duplicates: its combinations of types share most pairs."""
    if core._RUN is None:
        return cut_start(short, long, after)
    memo = core._RUN.setdefault("cuts", {})
    k = (short["seq"], long["seq"], after)
    if k not in memo:
        memo[k] = cut_start(short, long, after)
    return memo[k]


def opening_hashes(stash, item):
    """{"seq": ...} of the item's opening, as frame_hashes(). A marker's is read from its start for DUPLICATE_WINDOW
    seconds (at most its length): from its preview when Stash made one (small, so cheap to decode), else from the
    scene's file."""
    if item["type"] != "marker":
        return frame_hashes(item["path"])
    seconds = min(DUPLICATE_WINDOW, item["duration"])
    hashes = []
    if item.get("preview"):
        try:
            with tempfile.NamedTemporaryFile(suffix=".mp4") as f:
                f.write(stash.get(item["preview"]))
                f.flush()
                hashes = hashes_at(f.name, 0, seconds)
        except Exception as e:
            core.log("d", f"duplicates: marker {item['id']}: no usable preview ({e}), reading the scene instead")
    if len(hashes) < DUPLICATE_RATE:
        hashes = hashes_at(item["path"], item["offset"], seconds)
    return {"seq": _seq_text(hashes)}
