"""Duplicates: the same video or picture in the library more than once, as a copy, a cut or a marker (the
duplicates mode and its find_duplicates job).
"""

import collections
import functools
import hashlib
import json
import os
import subprocess
import tempfile
import time

import people
import search

import stashnet_core as core
import stashnet_sources


def prepare_duplicates(conn):
    """Reads what the duplicates mode needs from new and changed clips (their openings, and the middles of pairs that
    open alike), so the call itself only compares saved hashes and answers in seconds: for clips against clips, and
    for each other combination a caller has asked for (duplicates.json). Part of Update search index,
    which reads every new clip anyway; a failure here doesn't fail the update, as the call then reads what's missing
    itself. Returns the number of groups, None after a failure."""
    started = time.time()
    core._RUN = {"items": {}}  # read once for every combination
    try:
        asked = [(of, against) for of, against in asked_duplicates(conn)
                 if set(of) <= set(core.SEARCH_TYPES) and set(against) <= set(core.SEARCH_TYPES)]
        images = "image" in core.SEARCH_TYPES
        core._RUN["types"] = {*(("image",) if images else ()), *(t for of, against in asked for t in (*of, *against))}
        try:
            duplicate_items(core.Stash(conn), core._RUN["types"])
            groups = typed_duplicates(conn, ("image",), ("image",)) if images else []
        except Exception as e:
            core.log("w", f"duplicates: not prepared ({e}); the duplicates call will read what it needs")
            return None
        for of, against in asked:
            try:
                typed_duplicates(conn, of, against)
            except Exception as e:
                core.log("w", f"duplicates {of} against {against}: not prepared ({e})")
    finally:
        core._RUN = None
    core.log("i", f"duplicates: {len(groups)} groups of clips, prepared in {time.time() - started:.0f} s")
    return len(groups)


DUPLICATE_LOOK = 0.92  # CLIP likeness above which two clips are compared frame by frame
DUPLICATE_BITS = 10  # most differing bits (of 64) for two frames to count as the same
DUPLICATE_LENGTH = 0.1  # clips within this much of each other's length count as equally long when picking the keeper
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
DUPLICATE_SAVE = 500  # checks further in between saves of frames.json, so a stopped run keeps most of its work


def _dhash_rows(raw):
    """64-bit difference hashes of the 9x8 grey frames in `raw`: the same clip at another resolution or bitrate
    hashes alike."""
    px = core.np.frombuffer(raw, core.np.uint8)
    px = px[:px.size // 72 * 72].reshape(-1, 8, 9).astype(int)
    return [int("".join("1" if d else "0" for d in (f[:, 1:] > f[:, :-1]).ravel()), 2) for f in px]


# a frame's hash mirrored left to right, a byte at a time: each byte is a row of the 9x8 frame, and mirroring a row
# reverses its bits and turns every "brighter than the pixel on its left" around
_MIRROR = None


def _mirror(hashes):
    """The hashes of the same frames mirrored left to right, worked out from the hashes: nothing is read again."""
    global _MIRROR
    if _MIRROR is None:
        _MIRROR = core.np.array([~int(f"{v:08b}"[::-1], 2) & 0xFF for v in range(256)], core.np.uint8)
    return _MIRROR[core.np.asarray(hashes, core.np.uint64).astype(">u8").view(core.np.uint8)].view(">u8").astype(core.np.uint64)


def hashes_at(path, at, seconds):
    """Hashes of `seconds` of the clip from `at` seconds in, DUPLICATE_RATE a second. Frames no other frame refers to
    aren't decoded: 1.46x faster on 12 clips, with hashes within 7 bits of every frame decoded (0.4 on average), so
    hashes saved either way still compare."""
    with core.on_disk(path) as local:
        r = subprocess.run(["ffmpeg", "-v", "quiet", "-threads", "1", "-skip_loop_filter", "all", "-skip_frame",
                            "noref", *(["-ss", f"{at:.2f}"] if at > 0 else []), "-i", local, "-t", str(seconds),
                            "-vf", f"fps={DUPLICATE_RATE},scale=9:8,format=gray", "-f", "rawvideo", "-"],
                           capture_output=True, timeout=120)
    return core.np.array(_dhash_rows(r.stdout), core.np.uint64)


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
        d = _distances(_mirror(opening), long)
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
    with core.on_disk(path) as local:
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
        _distances(a, b).mean(1).min(), _distances(_mirror(a), b).mean(1).min()) <= DUPLICATE_MIDDLE_BITS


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
    return not found(opening) and found(_mirror(opening))


def mirror_flags(conn, items):
    """mirrored(short, long) -> {"mirrored": True} or {}, from the search index's frames.json."""
    cache = frame_cache(os.path.join(core.run_index(conn).dir, "frames.json"))
    keys = item_cache_keys(items)
    return lambda short, long: {"mirrored": True} if mirrored_match(cache, keys, short, long) else {}


DUPLICATE_TYPES = ("image", "scene", "marker")
DUPLICATE_RANK = {"image": 0, "scene": 1}  # which file is kept when two are otherwise equal
VIDEO_FIELDS = "path duration width height bit_rate size mod_time"


def typed_duplicates(conn, of, against):
    """[{keep, copies, cuts: [{type, id, at}], markers}] of the items of the types `of` that are also in the library
    as items of the types `against`. A copy is within DUPLICATE_LENGTH of the length of `keep`, a cut is shorter and
    starts `at` seconds into it; markers are never kept, copies or cuts, and a group of only markers has no keep."""
    items, groups = duplicate_groups(conn, of, against)
    mirrored = mirror_flags(conn, items) if groups else None
    out = []
    for files, markers, pos in groups:
        keep = files[0] if files else None
        long_enough = (1 - DUPLICATE_LENGTH) * items[keep]["duration"] if keep else 0
        out.append({"keep": _ref(items, keep) if keep else None,
                    "copies": [{**_ref(items, c), **mirrored(c, keep)} for c in files[1:]
                               if items[c]["duration"] >= long_enough],
                    "cuts": [{**_ref(items, c), "at": round(pos.get(c, 0.0), 1), **mirrored(c, keep)} for c in files[1:]
                             if items[c]["duration"] < long_enough],
                    "markers": [_ref(items, c) for c in markers]})
    return sorted(out, key=lambda g: _order(*(g["keep"] or g["markers"][0]).values()))


def duplicate_groups(conn, of, against):
    """(items, [(files best first, markers, {member: seconds into the first where it starts})]) of the items of the
    types `of` that are in the library more than once, as items of the types `against`. Candidates are items that
    look alike in the search index. One counts as the other, or a cut of it, when its opening turns up early in the
    other and the two still match further in (same-length copies are cuts that start at 0). The first file is the
    longest (within 10 %), then the best copy (resolution, bitrate, size, length, a scene before an image, lowest
    id). Frame hashes and pair verdicts are kept between runs."""
    stash = core.Stash(conn)
    types = set(of) | set(against)
    items = duplicate_items(stash, types)
    index = core.run_index(conn)
    saved = os.path.join(index.dir, "lookalikes", f"{'+'.join(sorted(of))}-{'+'.join(sorted(against))}.json")
    found = same_items(stash, index, items, {k for k, v in items.items() if v["type"] in of},
                       {k for k, v in items.items() if v["type"] in against}, types, saved)
    found = found + marker_scenes(items, found)
    groups = []
    for members in same_clip_groups([(s, l) for s, l, _ in found]):
        files = keeper_order(items, members)
        markers = sorted((c for c in members if items[c]["type"] == "marker"), key=lambda c: _order(*c.split(":")))
        groups.append((files, markers, positions(found, files[0] if files else markers[0])))
    return items, groups


STILL_BITS = 6  # most differing bits (of 64) between two still images' picture hashes for them to be copies
STILL_SHAPE = 0.03  # most two copies' width:height may differ: a resize keeps it, a crop or a border doesn't
STILL_HASHES = "stills.json"  # in the search index's folder: {image key: [what was read, hash in hex]}
STILL_FIELDS = "paths { thumbnail } visual_files { ... on ImageFile { path width height size mod_time } }"


def still_items(stash):
    """{"image:12": item} of the still images (not videos): their file's fields plus type, id and thumbnail."""
    items = {}
    for rows in stash.pages("image", STILL_FIELDS):
        for i in rows:
            f = (i.get("visual_files") or [None])[0] or {}
            if f.get("path") and f.get("width") and f.get("height"):
                items[f"image:{i['id']}"] = {**f, "type": "image", "id": str(i["id"]),
                                             "thumbnail": (i.get("paths") or {}).get("thumbnail")}
    return items


def still_duplicates(conn, keys=None):
    """[{keep, copies, cuts: [], markers: []}] of the still images that are in the library more than once: they
    look alike in the search index, have the same shape and their pictures hash alike, as they are or mirrored left to
    right (a resized, re-saved or mirrored copy; a cropped one isn't found). The one with the most pixels is kept,
    then the biggest file. With `keys`, only the groups those images are in."""
    stash = core.Stash(conn)
    items = still_items(stash)
    index = core.run_index(conn)
    wanted = set(items) if keys is None else {k for k in keys if k in items}
    if len(items) < 2 or not wanted:
        return []
    saved = os.path.join(index.dir, "lookalikes", "stills.json")
    pairs = lookalike_pairs_of(index, items, wanted, set(items), saved if keys is None else None)
    hashes = still_hashes(stash, index.dir, items, {c for pair in pairs for c in pair})
    return still_groups(items, pairs, hashes)


def still_groups(items, pairs, hashes):
    """The groups of still_duplicates(), from the look-alike `pairs` and the pictures' `hashes` ({key: int})."""
    same = [(a, b) for a, b in pairs if a in hashes and b in hashes and same_still(items[a], items[b], hashes[a], hashes[b])]
    out = []
    for members in same_clip_groups(same):
        files = sorted(members, key=lambda c: (-items[c]["width"] * items[c]["height"], -(items[c].get("size") or 0),
                                               int(items[c]["id"])))
        out.append({"keep": _ref(items, files[0]), "cuts": [], "markers": [],
                    "copies": [{**_ref(items, c), **({"mirrored": True} if still_mirrored(hashes[c], hashes[files[0]]) else {})}
                               for c in files[1:]]})
    return sorted(out, key=lambda g: _order(*g["keep"].values()))


def same_still(a, b, hash_a, hash_b):
    """Two still images are copies: the same shape (STILL_SHAPE) and hashes within STILL_BITS, or mirrored."""
    shape_a, shape_b = a["width"] / a["height"], b["width"] / b["height"]
    if abs(shape_a - shape_b) > STILL_SHAPE * max(shape_a, shape_b):
        return False
    mirrored = int(_mirror([hash_a])[0])
    return min(bin(hash_a ^ hash_b).count("1"), bin(mirrored ^ hash_b).count("1")) <= STILL_BITS


def still_mirrored(hash_a, hash_b):
    """Two copies' pictures hash alike only mirrored left to right."""
    return bin(hash_a ^ hash_b).count("1") > STILL_BITS >= bin(int(_mirror([hash_a])[0]) ^ hash_b).count("1")


def still_hashes(stash, folder, items, keys):
    """{key: 64-bit difference hash of the still's picture} of `keys`, from its thumbnail (else its file). Each is
    read once and kept in STILL_HASHES until the file changes; one that can't be read is left out."""
    path = os.path.join(folder, STILL_HASHES)
    saved = people.read_json(path, {})
    out, changed = {}, False
    for key in sorted(keys):
        item = items[key]
        stamp = f"{item['path']}|{item.get('size')}|{item.get('mod_time')}"
        known = saved.get(key)
        if isinstance(known, list) and len(known) == 2 and known[0] == stamp:
            out[key] = int(known[1], 16)
            continue
        try:
            value = picture_hash(stash, item)
        except Exception as e:  # a missing or broken file: the image just isn't compared
            core.log("w", f"duplicates: can't read {key} ({e})")
            continue
        if value is not None:
            out[key], saved[key], changed = value, [stamp, f"{value:016x}"], True
    if changed:
        stashnet_sources.write_json_file(path, saved)
    return out


def picture_hash(stash, item):
    """The difference hash of a still's thumbnail (Stash's, else the file itself), None if ffmpeg reads nothing."""
    args = ["ffmpeg", "-v", "quiet", "-threads", "1"]
    vf = ["-vf", "scale=9:8,format=gray", "-frames:v", "1", "-f", "rawvideo", "-"]
    if item.get("thumbnail"):
        r = subprocess.run([*args, "-i", "-", *vf], input=stash.get(item["thumbnail"]), capture_output=True, timeout=60)
    else:
        with core.on_disk(item["path"]) as local:
            r = subprocess.run([*args, "-i", local, *vf], capture_output=True, timeout=60)
    rows = _dhash_rows(r.stdout)
    return rows[0] if rows else None


def marker_scenes(items, found):
    """[(marker, its scene, where it starts in it)] for the markers in `found` whose scene is in `items`: a clip cut
    from late in a scene matches a marker there, but not the scene itself (a cut is looked for in the first seconds of
    the longer item), so the marker links the clip to the scene, and the clip starts that much further in."""
    markers = {c for pair in found for c in pair[:2] if items[c]["type"] == "marker"}
    out = []
    for m in sorted(markers):
        scene = f"scene:{items[m].get('scene')}"
        if scene in items and items[scene]["duration"] > items[m]["duration"]:
            out.append((m, scene, items[m]["offset"]))
    return out


def duplicates_of(conn, item, against):
    """How the items of the types `against` relate to one item: {copies, cut_of, cuts, markers}. cut_of lists what
    it is a cut of, `at` seconds in; cuts what is a cut of it; markers the markers showing the same."""
    item = core.parse_item(item)
    kind, item_id = item.get("type"), str(item.get("id") or "")
    if kind not in DUPLICATE_TYPES or not item_id.isdigit():
        raise ValueError("duplicates needs an item: {type: image|scene|marker, id}")
    out = {"problem": None, "copies": [], "cut_of": [], "cuts": [], "markers": []}
    against = [t for t in against if t in core.SEARCH_TYPES]
    if kind not in core.SEARCH_TYPES or not against:
        return {**out, "problem": "type_not_indexed"}
    remember_duplicates(conn, [kind], against)
    stash = core.Stash(conn)
    types = {kind} | set(against)
    items = duplicate_items(stash, types)
    key = f"{kind}:{item_id}"
    if key not in items:
        if kind == "image" and "image" in against:  # a still image: its copies among the stills
            for group in still_duplicates(conn, [key]):
                members = [group["keep"], *group["copies"]]
                # mirrored as seen from this picture: flipped against the keep, or the keep flipped against it
                mine = next((bool(m.get("mirrored")) for m in members if (m["type"], m["id"]) == ("image", item_id)), False)
                out["copies"] = [{"type": m["type"], "id": m["id"], **({"mirrored": True} if bool(m.get("mirrored")) != mine else {})}
                                 for m in members if (m["type"], m["id"]) != ("image", item_id)]
            if out["copies"] or key in still_items(stash):
                return out
        return {**out, "problem": "not_video"}
    index = search.Index(core.np, core.data_dir(conn), core.CLIP_MODEL)
    if not index.item_vectors(kind, [(kind, item_id)])[0]:
        return {**out, "problem": "not_indexed" if len(index) else "index_empty"}
    found = same_items(stash, index, items, {key}, {k for k, v in items.items() if v["type"] in against}, types)
    mirrored = mirror_flags(conn, items) if found else None
    for short, long, at in found:
        file_duplicate(out, items, key, short, long, at, mirrored(short, long))
    # what it is a cut of through a marker: the marker's scene, from the marker's start on (marker_scenes)
    if items[key]["type"] != "marker":
        listed = {(r["type"], r["id"]) for r in out["cut_of"] + out["copies"]}
        for marker, scene, offset in marker_scenes(items, found):
            ref = _ref(items, scene)
            if (ref["type"], ref["id"]) in listed or scene == key or items[key]["duration"] >= items[scene]["duration"]:
                continue
            # the pair says where the shorter one starts in the longer: the clip in the marker, or the marker in it
            at = next(offset + a if short == key else offset - a for short, long, a in found if marker in (short, long))
            out["cut_of"].append({**ref, "at": round(at, 1)})
            listed.add((ref["type"], ref["id"]))
    for refs in list(out.values())[1:]:
        refs.sort(key=lambda r: _order(r["type"], r["id"]))
    return out


def _ref(items, c):
    return {"type": items[c]["type"], "id": items[c]["id"]}


def _order(kind, item_id):
    return kind, int(item_id)


@functools.lru_cache(maxsize=None)
def _key_order(key):
    """_order of an item key ("image:12"): sorting look-alike pairs asks for it a million times."""
    return _order(*key.split(":"))


def keeper_order(items, members):
    """The members that are files (not markers), the one to keep first."""
    files = [c for c in members if items[c]["type"] != "marker"]
    if not files:
        return []
    longest = max(items[c]["duration"] for c in files)

    def rank(c):
        quality = clip_quality(items[c]["id"], items[c])
        return (items[c]["duration"] >= (1 - DUPLICATE_LENGTH) * longest, quality[:-1],
                DUPLICATE_RANK[items[c]["type"]], quality[-1])
    return sorted(files, key=rank, reverse=True)


def positions(found, root):
    """{item: seconds into `root` where it starts}, following the pairs (shorter, longer, at) found to be the
    same."""
    steps = {}
    for short, long, at in found:
        steps.setdefault(short, []).append((long, -at))
        steps.setdefault(long, []).append((short, at))
    pos, todo = {root: 0.0}, [root]
    while todo:
        c = todo.pop()
        for other, step in steps.get(c, []):
            if other not in pos:
                pos[other] = pos[c] + step
                todo.append(other)
    return pos


def same_items(stash, index, items, of, against, types, saved=None):
    """[(shorter, longer, seconds into the longer where it starts)] of the look-alike pairs between the keys `of`
    and `against` that are the same clip; saved: where to keep the look-alike pairs between runs."""
    if core._RUN is not None and saved:  # prepare_duplicates: an unchanged combination answers from its saved answer
        table = run_pair_table(index)
        chosen = table.select(of, against)
        if table.ready(chosen):
            before = people.read_json(answer_file(saved), {})
            if before.get("inputs") == table.digest(chosen):
                return [tuple(p) for p in before.get("same") or []]
        pairs = table.pairs_of(chosen)
    else:
        pairs = lookalike_pairs(index, items, of, against, saved)
    return same_clip_pairs(stash, index.dir, items, pairs, types, saved) if pairs else []


def answer_file(saved):
    """Where same_clip_pairs keeps a combination's answer: next to its look-alike pairs (`saved`)."""
    return os.path.splitext(saved)[0] + ".same.json"


def run_pair_table(index):
    """The PairTable of every look-alike pair prepare_duplicates goes through, built once; its saved verdicts and
    openings are read again after a combination added some."""
    if "table" not in core._RUN:
        lookalike_pairs(index, {}, set(), set(), "union")  # fills _RUN["pairs"]
        every = {k: v for kind in core._RUN["types"] for k, v in (core._RUN["items"].get(kind) or {}).items()}
        core._RUN["table"] = PairTable(every, core._RUN["pairs"], item_cache_keys(every))
        core._RUN["frames_changed"] = True
    if core._RUN.pop("frames_changed", False):
        core._RUN["table"].refresh(frame_cache(os.path.join(index.dir, "frames.json")))
    return core._RUN["table"]


class PairTable:
    """Look-alike pairs as arrays, so each combination of types picks its own and fingerprints them (same_inputs())
    without going through 100,000s of pairs in Python."""

    def __init__(self, items, pairs, key):
        self.items, self.pairs, self.key = items, pairs, key
        self.names = list(dict.fromkeys(c for pair in pairs for c in pair))
        place = {c: n for n, c in enumerate(self.names)}
        self.a = core.np.array([place[a] for a, _ in pairs], core.np.int64)
        self.b = core.np.array([place[b] for _, b in pairs], core.np.int64)
        self.code = core.np.array([search.item_code(c) for c in self.names], core.np.int64)
        self.hash = core.np.array([key_hash(key[c]) for c in self.names], core.np.int64)
        self.checked = core.np.zeros(len(pairs), bool)
        self.read = core.np.zeros(len(self.names), bool)

    def refresh(self, cache):
        """Which pairs have a saved verdict and which items a saved opening, in frames.json (`cache`)."""
        self.checked = core.np.array([has_verdict(cache.get(pair_key)) for *_, pair_key
                                 in ordered_pairs(self.items, self.pairs, self.key)], bool)
        self.read = core.np.array(["seq" in (cache.get(self.key[c]) or []) for c in self.names], bool)

    def select(self, of, against):
        """Mask of the pairs with one item in `of` and the other in `against`."""
        in_of = core.np.array([c in of for c in self.names], bool)
        in_against = core.np.array([c in against for c in self.names], bool)
        return (in_of[self.a] & in_against[self.b]) | (in_against[self.a] & in_of[self.b])

    def ready(self, chosen):
        """Every item of the chosen pairs has its opening saved (else same_clip_pairs reads it)."""
        return bool(self.read[self.a[chosen]].all() and self.read[self.b[chosen]].all())

    def digest(self, chosen):
        return inputs_digest(core.np.stack([self.code[self.a[chosen]], self.code[self.b[chosen]]], axis=1),
                             core.np.stack([self.hash[self.a[chosen]], self.hash[self.b[chosen]]], axis=1),
                             self.checked[chosen])

    def pairs_of(self, chosen):
        return [self.pairs[n] for n in core.np.flatnonzero(chosen)]


def duplicates(conn, args):
    """The duplicates mode: {item, against?}, or {of?, against?} with clips against clips when neither is given."""
    of, against = _duplicate_types(args.get("of"), "of"), _duplicate_types(args.get("against"), "against")
    if args.get("item") is not None:
        item = core.parse_item(args["item"])
        return duplicates_of(conn, item, against or [item.get("type")])
    default = [t for t in DUPLICATE_TYPES if t in core.SEARCH_TYPES][:1]  # images when they're indexed
    of, against = of or against or default, against or of or default
    if not set(of) <= set(core.SEARCH_TYPES) or not set(against) <= set(core.SEARCH_TYPES):
        return {"problem": "type_not_indexed", "groups": []}
    if not len(search.Index(core.np, core.data_dir(conn), core.CLIP_MODEL)):
        return {"problem": "index_empty", "groups": []}
    remember_duplicates(conn, of, against)
    groups = typed_duplicates(conn, of, against)
    if "image" in of and "image" in against:  # still images are copies only of other still images
        groups = groups + still_duplicates(conn)
    return {"problem": None, "groups": groups}


def _duplicate_types(value, name):
    if value is None:
        return None
    given = value if isinstance(value, list) else [value]
    types = [t for t in DUPLICATE_TYPES if t in given]
    if not types or any(t not in DUPLICATE_TYPES for t in given):
        raise ValueError(f"duplicates: {name} takes image, scene and marker")
    return types


def find_duplicates(conn, args):
    """The find_duplicates mode, started as a plugin job (runPluginTask without a task name; it isn't in Stash's task
    list, since it is for plugins such as DeDuplicatorrr): compares what a duplicates call for `of` and `against` would, as a Stash task, so a
    caller can show its progress in Stash's task list, and saves the verdicts, so the duplicates call that follows
    answers in seconds. It changes nothing in the library."""
    answer = duplicates(conn, {k: args[k] for k in ("of", "against") if args.get(k) is not None})
    if answer["problem"]:
        raise RuntimeError(f"Find duplicates: {answer['problem']}")
    core.log("i", f"duplicates: {len(answer['groups'])} groups found")
    return {"groups": len(answer["groups"])}


def remember_duplicates(conn, of, against):
    """Keeps the types a caller asked to compare in duplicates.json, so Update search index prepares them too."""
    path = os.path.join(core.data_dir(conn), "search", "duplicates.json")
    asked = asked_duplicates(conn)
    pair = [sorted(of), sorted(against)]
    if pair in asked or pair == [["image"], ["image"]]:
        return
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path + ".tmp", "w") as f:
        json.dump({"asked": asked + [pair]}, f)
    os.replace(path + ".tmp", path)


def asked_duplicates(conn):
    """[[of, against]] that callers asked to compare, besides clips against clips."""
    asked = people.read_json(os.path.join(core.data_dir(conn), "search", "duplicates.json"), {}).get("asked")
    return [p for p in asked or [] if isinstance(p, list) and len(p) == 2]


def video_clips(stash):
    """{image id: video file} of every image that is a video clip."""
    clips = {}
    for rows in stash.pages("image", f"visual_files {{ ... on VideoFile {{ {VIDEO_FIELDS} }} }}", VIDEO_IMAGES):
        for i in rows:
            f = (i.get("visual_files") or [None])[0] or {}
            if f.get("duration") and f.get("path"):
                clips[i["id"]] = f
    return clips


VIDEO_IMAGES = {"files_filter": {"video_file_filter": {"duration": {"value": 0, "modifier": "GREATER_THAN"}}}}


def file_duplicate(out, items, key, short, long, at, flags=None):
    """Put the other item of a same-clip pair into out's markers, copies, cut_of or cuts, as seen from `key`;
    `flags`: {"mirrored": True} when it matched mirrored."""
    other, flags = long if short == key else short, flags or {}
    if items[other]["type"] == "marker":
        out["markers"].append(_ref(items, other))
    elif items[short]["duration"] >= (1 - DUPLICATE_LENGTH) * items[long]["duration"]:
        out["copies"].append({**_ref(items, other), **flags})
    else:
        out["cut_of" if short == key else "cuts"].append({**_ref(items, other), "at": round(at, 1), **flags})


def duplicate_items(stash, types):
    """{"image:12" / "scene:5" / "marker:7": item} of the videos of `types`: clips, scenes with a file and markers
    in one. An item is its file's fields plus type, id and offset (where it starts in the file); a marker also has
    its scene's id and preview (the url of the mp4 Stash makes of it), its length running to its end or for
    MARKER_LENGTH seconds."""
    kinds = [(kind, read) for kind, read in (("image", duplicate_clips), ("scene", duplicate_scenes),
                                             ("marker", duplicate_markers)) if kind in types]
    known = {} if core._RUN is None else core._RUN["items"]
    with core.ThreadPoolExecutor(3) as pool:  # Stash answers them side by side
        reading = {kind: pool.submit(read, stash) for kind, read in kinds if kind not in known}
        found = {kind: known[kind] if kind in known else reading[kind].result() for kind, _ in kinds}
    if core._RUN is not None:
        core._RUN["items"].update(found)
    return {k: v for kind, _ in kinds for k, v in found[kind].items()}


def duplicate_clips(stash):
    return {f"image:{i}": {**f, "type": "image", "id": str(i), "offset": 0} for i, f in video_clips(stash).items()}


def duplicate_scenes(stash):
    items = {}
    for s in (s for rows in stash.pages("scene", f"files {{ {VIDEO_FIELDS} }}") for s in rows):
        f = (s.get("files") or [None])[0] or {}
        if f.get("duration") and f.get("path"):
            items[f"scene:{s['id']}"] = {**f, "type": "scene", "id": str(s["id"]), "offset": 0}
    return items


def duplicate_markers(stash):
    items = {}
    for m in (m for rows in stash.pages("marker", f"seconds end_seconds stream scene {{ id files {{ {VIDEO_FIELDS} }} }}")
              for m in rows):
        scene = m.get("scene") or {}
        f = (scene.get("files") or [None])[0] or {}
        start = float(m.get("seconds") or 0)
        if f.get("path") and f.get("duration") and start < f["duration"]:
            items[f"marker:{m['id']}"] = {**f, "type": "marker", "id": str(m["id"]), "offset": start,
                                          "duration": core.marker_end(m, start, f["duration"]) - start,
                                          "scene": str(scene.get("id")), "preview": m.get("stream")}
    return items


def same_video(a, b):
    """A marker and its own scene, or two markers of one scene: they look alike but aren't copies."""
    if "marker" not in (a["type"], b["type"]):
        return False
    scene_a, scene_b = (x["id"] if x["type"] == "scene" else x.get("scene") for x in (a, b))
    return scene_a is not None and scene_a == scene_b


def lookalike_pairs(index, items, of, against, saved=None):
    """lookalike_pairs_of(), except while prepare_duplicates runs: then the pairs between every item of the types
    it prepares are found once (and kept in lookalikes/<types>.json), and each combination takes its own from
    them; it sees the same pairs, in the same order."""
    if core._RUN is None or not saved:
        return lookalike_pairs_of(index, items, of, against, saved)
    if "pairs" not in core._RUN:
        every = {k: v for kind in sorted(core._RUN["types"]) for k, v in (core._RUN["items"].get(kind) or {}).items()}
        path = os.path.join(index.dir, "lookalikes", f"{'+'.join(sorted(core._RUN['types']))}.json")
        core._RUN["pairs"] = lookalike_pairs_of(index, every, set(every), set(every), path)
    if saved == "union":
        return core._RUN["pairs"]
    return [(a, b) for a, b in core._RUN["pairs"] if (a in of and b in against) or (a in against and b in of)]


def lookalike_pairs_of(index, items, of, against, saved=None):
    """Pairs of items (keys of `items`), one in `of` and the other in `against`, whose search-index pictures
    (averaged over each item's frames) look alike (DUPLICATE_LOOK), each pair once, shorter first by key; [] when
    none of them is in the index. With `saved` (a file), the pairs are kept there with what the index read of each
    item, and the next run compares only new and changed items with the rest: a minute less per update on 16,000
    items, as comparing everything with everything is most of the work."""
    keys, vectors = indexed_vectors(index, items, of | against)
    rows_of = core.np.array([n for n, k in enumerate(keys) if k in of], core.np.int64)
    rows_against = core.np.array([n for n, k in enumerate(keys) if k in against], core.np.int64)
    if not len(rows_of) or not len(rows_against):
        return []
    look = Lookalikes(core.np.concatenate(vectors), keys, items)
    stamps = {k: known and known[0] for k, known in zip(keys, index.lookup(keys))} if saved else {}
    before = people.read_json(saved, {}) if saved else {}
    if before.get("look") == DUPLICATE_LOOK and isinstance(before.get("stamps"), dict):
        same = {k for k in keys if k in before["stamps"] and before["stamps"][k] == stamps[k]}
        new = core.np.array([n for n, k in enumerate(keys) if k not in same], core.np.int64)
        pairs = {(a, b) for a, b in before.get("pairs") or [] if a in same and b in same
                 and ((a in of and b in against) or (a in against and b in of))}
        pairs |= look.between(core.np.intersect1d(rows_of, new), rows_against)
        pairs |= look.between(rows_of, core.np.intersect1d(rows_against, new))
    else:
        pairs = look.between(rows_of, rows_against)
    place = {k: n for n, k in enumerate(look.by_rank)}  # key order as an int: sorting 100,000s of pairs
    pairs = sorted(pairs, key=lambda p: place[p[0]] * len(place) + place[p[1]])
    if saved:
        save_lookalikes(saved, before, stamps, pairs)
    return [tuple(p) for p in pairs]


def indexed_vectors(index, items, codes):
    """(keys, [vectors per type]) of the `items` that are in the search index, for the types in `codes`."""
    keys, vectors = [], []
    for kind in sorted({k.split(":")[0] for k in codes}):
        found, vecs = index.item_vectors(kind, [tuple(k.split(":", 1)) for k in items if k.startswith(f"{kind}:")])
        keys += [f"{t}:{i}" for t, i in found]
        vectors.append(vecs)
    return keys, vectors


def save_lookalikes(saved, before, stamps, pairs):
    """Saves lookalike_pairs' pairs and stamps, when they changed."""
    if (before.get("stamps") == stamps and before.get("pairs") == [list(p) for p in pairs]
            and before.get("look") == DUPLICATE_LOOK):
        return
    os.makedirs(os.path.dirname(saved), exist_ok=True)
    with open(saved + ".tmp", "w") as f:
        json.dump({"look": DUPLICATE_LOOK, "stamps": stamps, "pairs": pairs}, f)
    os.replace(saved + ".tmp", saved)


class Lookalikes:
    """Search-index vectors of items (`keys`), compared to find the pairs that look alike."""

    def __init__(self, vectors, keys, items):
        self.vectors, self.items = vectors, items
        order = sorted(range(len(keys)), key=lambda n: _key_order(keys[n]))
        self.rank = core.np.argsort(core.np.array(order))  # rank[row]: the row's place in key order
        self.by_rank = [keys[n] for n in order]
        self.marker = core.np.array([items[k]["type"] == "marker" for k in self.by_rank])

    def between(self, rows_a, rows_b):
        """{(key, key)} of rows in `rows_a` and `rows_b` that look alike, lower key first; a marker and the scene
        (or marker) of the same video don't count."""
        out = set()
        if not len(rows_a) or not len(rows_b):
            return out
        others = self.vectors[rows_b].T
        for start in range(0, len(rows_a), 2000):
            chunk = rows_a[start:start + 2000]
            a, b = core.np.nonzero(self.vectors[chunk] @ others > DUPLICATE_LOOK)
            ra, rb = self.rank[chunk[a]], self.rank[rows_b[b]]
            lo, hi = core.np.minimum(ra, rb), core.np.maximum(ra, rb)
            keep = lo != hi
            out.update(self.pairs(lo[keep].tolist(), hi[keep].tolist()))
        return out

    def pairs(self, lows, highs):
        for x, y in zip(lows, highs):
            first, second = self.by_rank[x], self.by_rank[y]
            if not ((self.marker[x] or self.marker[y]) and same_video(self.items[first], self.items[second])):
                yield first, second


def clip_cache_key(f):
    """The key of an item's hashes in frames.json: its file, for a scene and a marker with its type, for a marker
    with its span too, so a moved marker is read again (a clip's key is the one it always had)."""
    key = f"{f['path']}#{f.get('size')}#{f.get('mod_time')}"
    kind = f.get("type", "image")
    if kind == "marker":
        return f"marker:{key}#{f['offset']:g}-{f['offset'] + f['duration']:g}"
    return key if kind == "image" else f"{kind}:{key}"


def item_cache_keys(items):
    """{item: clip_cache_key} of `items`, worked out once per prepare_duplicates for each set of items."""
    if core._RUN is None:
        return {c: clip_cache_key(f) for c, f in items.items()}
    memo = core._RUN.setdefault("cache_keys", {})
    return {c: memo[c] if c in memo else memo.setdefault(c, clip_cache_key(f)) for c, f in items.items()}


def _cache_key_type(part):
    head = part.split(":", 1)[0]
    return head if head in ("scene", "marker") else "image"


def same_clip_pairs(stash, folder, items, pairs, types, saved=None):
    """[(shorter, longer, seconds into the longer where it starts)] of the look-alike pairs that are the same clip.
    Each item's opening is read once (cut_start()); only pairs whose openings match have their middles read
    (middle_matches()). Both are kept in frames.json between runs, for items that still exist (of `types`; those of
    other types are kept as they are); an item that can't be read is tried again next run. With `saved` (the
    look-alike pairs' file), the answer is kept next to it with a digest of what it came from, so a run where
    those are as before (all openings read, the same pairs, files and saved verdicts) answers without comparing."""
    cache_path = os.path.join(folder, "frames.json")
    cache = frame_cache(cache_path)
    keys = item_cache_keys(items)
    key = {c: keys[c] for pair in pairs for c in pair}
    todo = sorted({c for c in key if "seq" not in (cache.get(key[c]) or [])}, key=_key_order)
    live = set(keys.values())

    def save():
        alive = {k: v for k, v in cache.items()
                 if all(part in live or _cache_key_type(part) not in types for part in k.split("\n"))}
        with open(cache_path + ".tmp", "w") as f:
            json.dump(alive, f)
        os.replace(cache_path + ".tmp", cache_path)
        if len(alive) < len(cache):  # the next combination sees what it would read from the file
            for gone in cache.keys() - alive.keys():
                del cache[gone]
    core.log("i", f"duplicates: {len(pairs)} look-alike pairs, {len(todo)} items to read")
    answer_path = answer_file(saved) if saved else None
    found, starts = checked_pairs(items, pairs, key, cache)
    if answer_path and not todo and core._RUN is None:  # under prepare_duplicates, same_items has looked already
        before = people.read_json(answer_path, {})
        if before.get("inputs") == same_inputs(items, pairs, key, cache):
            return [tuple(p) for p in before.get("same") or []]
    with core.ThreadPoolExecutor(max(core.WORKERS, 8)) as pool:
        read_openings(pool, stash, items, todo, key, cache)
        if todo:
            save()
        openings = {c: cache.get(key[c], {"seq": ""}) for pair in starts for c in pair}
        unlike_path = os.path.join(folder, "lookalikes", f"unlike-{'+'.join(sorted(types))}.npy")
        digest = {pair: pair_digest(key[pair[0]] + "\n" + key[pair[1]]) for pair in starts}
        known, unlike = unlike_digests(unlike_path), set()
        starts = opening_starts(starts, openings, {pair for pair, d in digest.items() if d in known}, unlike)
        save_unlike(unlike_path, known, {digest[pair] for pair in unlike}, len(digest))
        pending = {pool.submit(middle_matches, items[short], items[long], start):
                   (short, long, key[short] + "\n" + key[long], start)
                   for (short, long), start in starts.items() if start is not None}
        core.log("i", f"duplicates: {len(pending)} new pairs open alike, checking further in")
        failed = False
        for n, (future, (short, long, pair_key, start)) in enumerate(pending.items()):
            if n % DUPLICATE_SAVE == DUPLICATE_SAVE - 1:
                core.log("p", n / len(pending))
                save()
            try:
                cache[pair_key] = {"same": future.result(), "check": DUPLICATE_CHECK, "at": start}
                found.append((short, long, pair_key))
            except Exception as e:
                core.log("w", f"duplicates: {pair_key!r}: {e}")
                failed = True
    if todo or pending:  # unchanged otherwise: 8 MB not written again
        save()
        if core._RUN is not None:
            core._RUN["frames_changed"] = True
    out = same_pairs(found, key, cache)
    if answer_path and not failed and all("seq" in (cache.get(key[c]) or []) for c in key):  # else: retried next run
        stashnet_sources.write_json_file(answer_path, {"inputs": same_inputs(items, pairs, key, cache), "same": out})
    return out


_FRAMES = {}  # {path: (mtime, frames.json)}: read once per call while the file is unchanged


def frame_cache(path):
    """frames.json's hashes and verdicts, read once per prepare_duplicates (8 MB on 17,000 items), and once per call
    otherwise (a duplicates answer's mirrored flags read it after same_clip_pairs did)."""
    if core._RUN is None:
        try:
            stamp = os.stat(path).st_mtime_ns
        except OSError:
            stamp = None
        if path not in _FRAMES or _FRAMES[path][0] != stamp:
            _FRAMES[path] = (stamp, people.read_json(path, {}))
        return _FRAMES[path][1]
    if "frames" not in core._RUN:
        core._RUN["frames"] = people.read_json(path, {})
    return core._RUN["frames"]


def same_inputs(items, pairs, key, cache):
    """A digest of what same_clip_pairs' answer comes from: the pairs, their items' files and which pairs have a
    saved verdict (another combination of types may have checked one this one didn't). PairTable.digest() gives
    the same from its arrays."""
    checked = [has_verdict(cache.get(pair_key)) for *_, pair_key in ordered_pairs(items, pairs, key)]
    return inputs_digest(core.np.array([(search.item_code(a), search.item_code(b)) for a, b in pairs], core.np.int64),
                         core.np.array([(key_hash(key[a]), key_hash(key[b])) for a, b in pairs], core.np.int64),
                         core.np.array(checked, bool))


def inputs_digest(codes, hashes, checked):
    """same_inputs() of the pairs' item codes and file key hashes ([pair, 2]) and verdict flags."""
    h = hashlib.blake2b(f"{DUPLICATE_CHECK}\n".encode(), digest_size=16)
    for part in (core.np.ascontiguousarray(codes, "<i8"), core.np.ascontiguousarray(hashes, "<i8"),
                 core.np.ascontiguousarray(checked, core.np.uint8)):
        h.update(part.reshape(-1).tobytes())
    return h.hexdigest()


@functools.lru_cache(maxsize=None)
def key_hash(file_key):
    """An int64 standing for an item's key in frames.json."""
    return int.from_bytes(hashlib.blake2b(file_key.encode(), digest_size=8).digest(), "little", signed=True)


def has_verdict(saved):
    """A frames.json entry is a pair's verdict of this DUPLICATE_CHECK."""
    return isinstance(saved, dict) and saved.get("check") == DUPLICATE_CHECK


@functools.lru_cache(maxsize=None)
def pair_digest(pair_key):
    """8 bytes standing for a pair's files (their keys in frames.json), as an int."""
    return int.from_bytes(hashlib.blake2b(pair_key.encode(), digest_size=8).digest(), "little", signed=True)


def unlike_digests(path):
    """The pairs known not to open alike (lookalikes/unlike-<types>.npy, for this DUPLICATE_CHECK), as a set of
    digests."""
    try:
        saved = core.np.load(path)
    except (OSError, ValueError):
        return set()
    return set(saved[1:].tolist()) if len(saved) and int(saved[0]) == DUPLICATE_CHECK else set()


def save_unlike(path, known, found, pairs):
    """Saves the unlike pairs: those known before and those found now. Only those found now once they've grown to 4
    times the pairs there are, as pairs of files that are gone or changed pile up (a digest can't tell whose it is),
    and every combination of types adds its own."""
    if found <= known:
        return
    digests = known | found if len(known | found) <= 4 * max(pairs, 1000) else found
    os.makedirs(os.path.dirname(path), exist_ok=True)
    core.np.save(path + ".tmp.npy", core.np.array([DUPLICATE_CHECK, *sorted(digests)], core.np.int64))
    os.replace(path + ".tmp.npy", path)


def ordered_pairs(items, pairs, key):
    """[(shorter, longer, pair key in frames.json)] of `pairs`; worked out once per prepare_duplicates, whose
    combinations of types share most pairs."""
    memo = {} if core._RUN is None else core._RUN.setdefault("ordered", {})
    out = []
    for pair in pairs:
        got = memo.get(pair)
        if got is None:
            a, b = pair
            short, long = (a, b) if (items[a]["duration"], _key_order(a)) <= (items[b]["duration"], _key_order(b)) \
                else (b, a)
            got = memo[pair] = (short, long, key[short] + "\n" + key[long])
        out.append(got)
    return out


def checked_pairs(items, pairs, key, cache):
    """([(short, long, pair key)] already checked with this DUPLICATE_CHECK, {(short, long): None} still to check)."""
    found, todo = [], {}
    for short, long, pair_key in ordered_pairs(items, pairs, key):
        if has_verdict(cache.get(pair_key)):
            found.append((short, long, pair_key))
        else:
            todo[short, long] = None
    return found, todo


def same_pairs(found, key, cache):
    """[(short, long, seconds in)] of the checked pairs whose verdict is the same clip."""
    out = []
    for short, long, pair_key in found:
        verdict = cache[pair_key]
        if verdict["same"]:
            at = verdict.get("at")  # verdicts saved before `at` was
            if at is None:
                at = cut_start(cache[key[short]], cache[key[long]])
            out.append((short, long, at or 0.0))
    return out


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


def read_openings(pool, stash, items, todo, key, cache):
    """Reads the opening hashes of the items in `todo` into cache[key[item]]; one that can't be read is left out."""
    futures = {pool.submit(opening_hashes, stash, items[c]): c for c in todo}
    for n, future in enumerate(futures):
        if n % 100 == 0:
            core.log("p", n / max(len(todo), 1))
        try:
            cache[key[futures[future]]] = future.result()
        except Exception as e:
            core.log("w", f"duplicates: {futures[future]}: {e}")


def same_clip_groups(pairs):
    """Groups of clips joined by `pairs`, transitively."""
    parent = {}

    def root(x):
        while parent.setdefault(x, x) != x:
            x = parent[x]
        return x
    for a, b in pairs:
        parent[root(a)] = root(b)
    groups = {}
    for c in parent:
        groups.setdefault(root(c), []).append(c)
    return list(groups.values())


def clip_quality(clip_id, f):
    """Which copy to keep: resolution, then bitrate, size, length, lowest id."""
    return ((f.get("width") or 0) * (f.get("height") or 0), f.get("bit_rate") or 0, f.get("size") or 0,
            f.get("duration") or 0, -int(clip_id))
