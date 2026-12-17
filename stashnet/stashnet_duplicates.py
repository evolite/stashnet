"""Duplicates: the same video or picture in the library more than once, as a copy, a cut or a marker (the
duplicates mode and its find_duplicates job).
"""

import functools
import hashlib
import json
import os
import time

import people
import search

import stashnet_core as core
import stashnet_frames
import stashnet_cuts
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


FRAMES_FILE = "frames.json"
DUPLICATE_LOOK = 0.92  # CLIP likeness above which two clips are compared frame by frame
DUPLICATE_LENGTH = 0.1  # clips within this much of each other's length count as equally long when picking the keeper
DUPLICATE_SAVE = 500  # checks further in between saves of frames.json, so a stopped run keeps most of its work


def mirror_flags(conn, items):
    """mirrored(short, long) -> {"mirrored": True} or {}, from the search index's frames.json."""
    cache = frame_cache(os.path.join(core.run_index(conn).dir, FRAMES_FILE))
    keys = item_cache_keys(items)
    return lambda short, long: {"mirrored": True} if stashnet_cuts.mirrored_match(cache, keys, short, long) else {}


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
    mirrored = int(stashnet_cuts.mirror([hash_a])[0])
    return min(bin(hash_a ^ hash_b).count("1"), bin(mirrored ^ hash_b).count("1")) <= STILL_BITS


def still_mirrored(hash_a, hash_b):
    """Two copies' pictures hash alike only mirrored left to right."""
    mirrored = int(stashnet_cuts.mirror([hash_a])[0])
    return bin(hash_a ^ hash_b).count("1") > STILL_BITS >= bin(mirrored ^ hash_b).count("1")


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


def remap_caches(folder, files, items):
    """Re-keys the caches in the search index's `folder` for another Stash: frames.json by file (`files` {old
    "path#size#mod_time": new}) and STILL_HASHES by image (`items` {old item: new item}) and file. What isn't in
    them is dropped, and read again when needed."""
    path = os.path.join(folder, FRAMES_FILE)
    frames = people.read_json(path, None)
    if frames is not None:
        out = {}
        for key, value in frames.items():
            parts = [remapped_frame_key(part, files) for part in key.split("\n")]
            if all(parts):
                out["\n".join(parts)] = value
        stashnet_sources.write_json_file(path, out)
    path = os.path.join(folder, STILL_HASHES)
    stills = people.read_json(path, None)
    if stills is not None:
        out = {}
        for key, value in stills.items():
            new = remapped_still_file(value, files)
            if key in items and new:
                out[items[key]] = ["|".join(new.rsplit("#", 2)), value[1]]
        stashnet_sources.write_json_file(path, out)


def remapped_frame_key(key, files):
    """A frames.json key part re-keyed by `files`; None when its file isn't in it."""
    kind, sep, rest = key.partition(":") if key.startswith(("scene:", "marker:")) else ("", "", key)
    span = ""
    if kind == "marker":
        rest, _, span = rest.rpartition("#")
        span = "#" + span
    new = files.get(rest)
    return None if new is None else f"{kind}{sep}{new}{span}"


def remapped_still_file(value, files):
    """The new file of a STILL_HASHES entry ["path|size|mod_time", hash]; None when it isn't in `files`."""
    if not isinstance(value, list) or len(value) != 2:
        return None
    return files.get("#".join(value[0].rsplit("|", 2)))


def picture_hash(stash, item):
    """The difference hash of a still's thumbnail (Stash's, else the file itself), None if ffmpeg reads nothing."""
    args = ["ffmpeg", "-v", "quiet", "-threads", "1"]
    vf = ["-vf", "scale=9:8,format=gray", "-frames:v", "1", "-f", "rawvideo", "-"]
    if item.get("thumbnail"):
        r = core.run([*args, "-i", "-", *vf], input=stash.get(item["thumbnail"]), capture_output=True, timeout=60)
    else:
        with stashnet_frames.on_disk(item["path"]) as local:
            r = core.run([*args, "-i", local, *vf], capture_output=True, timeout=60)
    rows = stashnet_cuts.dhash_rows(r.stdout)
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
        return still_answer(conn, stash, out, key, against)
    index = search.Index(core.np, core.data_dir(conn), core.CLIP_MODEL)
    if not index.item_vectors(kind, [(kind, item_id)])[0]:
        return {**out, "problem": "not_indexed" if len(index) else "index_empty"}
    return video_duplicates(conn, stash, index, items, key, against, types, out)


def still_answer(conn, stash, out, key, against):
    """duplicates_of for an item that isn't a video: a still image's copies among the stills."""
    kind, _, item_id = key.partition(":")
    if kind == "image" and "image" in against:
        out["copies"] = still_copies(conn, key, item_id)
        if out["copies"] or key in still_items(stash):
            return out
    return {**out, "problem": "not_video"}


def video_duplicates(conn, stash, index, items, key, against, types, out):
    """duplicates_of for an indexed video `key`: its copies, cuts and markers among `against`, filled into `out`."""
    found = same_items(stash, index, items, {key}, {k for k, v in items.items() if v["type"] in against}, types)
    mirrored = mirror_flags(conn, items) if found else None
    for short, long, at in found:
        file_duplicate(out, items, key, short, long, at, mirrored(short, long))
    if items[key]["type"] != "marker":
        add_marker_cuts(out, items, key, found)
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
        core._RUN["table"].refresh(frame_cache(os.path.join(index.dir, FRAMES_FILE)))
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


def still_copies(conn, key, item_id):
    """The copies of the still image `key` among the stills, each marked mirrored as seen from this picture."""
    copies = []
    for group in still_duplicates(conn, [key]):
        members = [group["keep"], *group["copies"]]
        # mirrored as seen from this picture: flipped against the keep, or the keep flipped against it
        mine = next((bool(m.get("mirrored")) for m in members if (m["type"], m["id"]) == ("image", item_id)), False)
        copies = [{"type": m["type"], "id": m["id"], **({"mirrored": True} if bool(m.get("mirrored")) != mine else {})}
                  for m in members if (m["type"], m["id"]) != ("image", item_id)]
    return copies


def add_marker_cuts(out, items, key, found):
    """Adds to out["cut_of"] what `key` is a cut of through a marker: the marker's scene, from the marker's start on
    (marker_scenes)."""
    listed = {(r["type"], r["id"]) for r in out["cut_of"] + out["copies"]}
    for marker, scene, offset in marker_scenes(items, found):
        ref = _ref(items, scene)
        if (ref["type"], ref["id"]) in listed or scene == key or items[key]["duration"] >= items[scene]["duration"]:
            continue
        # the pair says where the shorter one starts in the longer: the clip in the marker, or the marker in it
        at = next(offset + a if short == key else offset - a for short, long, a in found if marker in (short, long))
        out["cut_of"].append({**ref, "at": round(at, 1)})
        listed.add((ref["type"], ref["id"]))


def same_clip_pairs(stash, folder, items, pairs, types, saved=None):
    """[(shorter, longer, seconds into the longer where it starts)] of the look-alike pairs that are the same clip.
    Each item's opening is read once (cut_start()); only pairs whose openings match have their middles read
    (middle_matches()). Both are kept in frames.json between runs, for items that still exist (of `types`; those of
    other types are kept as they are); an item that can't be read is tried again next run. With `saved` (the
    look-alike pairs' file), the answer is kept next to it with a digest of what it came from, so a run where
    those are as before (all openings read, the same pairs, files and saved verdicts) answers without comparing."""
    cache_path = os.path.join(folder, FRAMES_FILE)
    cache = frame_cache(cache_path)
    keys = item_cache_keys(items)
    key = {c: keys[c] for pair in pairs for c in pair}
    todo = sorted({c for c in key if "seq" not in (cache.get(key[c]) or [])}, key=_key_order)
    live = set(keys.values())

    def save():
        save_frame_cache(cache_path, cache, live, types)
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
        starts = alike_openings(folder, types, starts, key, cache)
        pending = {pool.submit(stashnet_cuts.middle_matches, items[short], items[long], start):
                   (short, long, key[short] + "\n" + key[long], start)
                   for (short, long), start in starts.items() if start is not None}
        core.log("i", f"duplicates: {len(pending)} new pairs open alike, checking further in")
        failed = collect_middles(pending, cache, found, save)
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


def save_frame_cache(cache_path, cache, live, types):
    """Writes frames.json without the entries of items that are gone (of `types`; other types kept as they are),
    and drops those from `cache` too."""
    alive = {k: v for k, v in cache.items()
             if all(part in live or _cache_key_type(part) not in types for part in k.split("\n"))}
    with open(cache_path + ".tmp", "w") as f:
        json.dump(alive, f)
    os.replace(cache_path + ".tmp", cache_path)
    if len(alive) < len(cache):  # the next combination sees what it would read from the file
        for gone in cache.keys() - alive.keys():
            del cache[gone]


def alike_openings(folder, types, starts, key, cache):
    """stashnet_cuts.opening_starts of the pairs in `starts`, pairs known to open unlike skipped, and the newly
    unlike ones remembered."""
    openings = {c: cache.get(key[c], {"seq": ""}) for pair in starts for c in pair}
    unlike_path = os.path.join(folder, "lookalikes", f"unlike-{'+'.join(sorted(types))}.npy")
    digest = {pair: pair_digest(key[pair[0]] + "\n" + key[pair[1]]) for pair in starts}
    known, unlike = unlike_digests(unlike_path), set()
    starts = stashnet_cuts.opening_starts(starts, openings, {pair for pair, d in digest.items() if d in known}, unlike)
    save_unlike(unlike_path, known, {digest[pair] for pair in unlike}, len(digest))
    return starts


def collect_middles(pending, cache, found, save):
    """Stores the middle checks in `pending` {future: (short, long, pair key, start)} in `cache` and `found`, saving
    now and then; returns whether one failed."""
    failed = False
    for n, (future, (short, long, pair_key, start)) in enumerate(pending.items()):
        if n % DUPLICATE_SAVE == DUPLICATE_SAVE - 1:
            core.log("p", n / len(pending))
            save()
        try:
            cache[pair_key] = {"same": future.result(), "check": stashnet_cuts.DUPLICATE_CHECK, "at": start}
            found.append((short, long, pair_key))
        except Exception as e:
            core.log("w", f"duplicates: {pair_key!r}: {e}")
            failed = True
    return failed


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
    h = hashlib.blake2b(f"{stashnet_cuts.DUPLICATE_CHECK}\n".encode(), digest_size=16)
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
    return isinstance(saved, dict) and saved.get("check") == stashnet_cuts.DUPLICATE_CHECK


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
    return set(saved[1:].tolist()) if len(saved) and int(saved[0]) == stashnet_cuts.DUPLICATE_CHECK else set()


def save_unlike(path, known, found, pairs):
    """Saves the unlike pairs: those known before and those found now. Only those found now once they've grown to 4
    times the pairs there are, as pairs of files that are gone or changed pile up (a digest can't tell whose it is),
    and every combination of types adds its own."""
    if found <= known:
        return
    digests = known | found if len(known | found) <= 4 * max(pairs, 1000) else found
    os.makedirs(os.path.dirname(path), exist_ok=True)
    core.np.save(path + ".tmp.npy", core.np.array([stashnet_cuts.DUPLICATE_CHECK, *sorted(digests)], core.np.int64))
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
                at = stashnet_cuts.cut_start(cache[key[short]], cache[key[long]])
            out.append((short, long, at or 0.0))
    return out


def read_openings(pool, stash, items, todo, key, cache):
    """Reads the opening hashes of the items in `todo` into cache[key[item]]; one that can't be read is left out."""
    futures = {pool.submit(stashnet_cuts.opening_hashes, stash, items[c]): c for c in todo}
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
