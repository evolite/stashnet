"""Tag review: StashNet asks about the frames it is least sure of for one tag, learns from your yes and no, and
asks better ones (the review_next, review_answer, review_status and review_suggest modes; active.py has the learning).

Kept apart from Stash and the search index in <data>/review/, so an answer stays valid when an item is deleted or the
index is built again:
  labels.jsonl     one line per answer, appended: {t, tag, type, id, at, a, p?, v}; a is 1 (yes), 0 (no), -1 (skip,
                   never asked again) or null (cleared); v is the frame's vector (float16, base64); p is the
                   probability the head gave when it was shown. A later line for the same frame replaces an earlier one
  <tag>.weak.npz   the frames a tag is trained on besides your answers (markers, tagged and untagged items), with
                   the index state they were taken from; read again when the index or the tag's items change
  <tag>.head.npz   the learned head: q, b, and {tag, trained_at, yes, no} as json in `meta`
"""

import base64
import hashlib
import json
import math
import os
import time
from concurrent.futures import ThreadPoolExecutor

import active
import learned
import search

import stashnet_core as core
import stashnet_search

REVIEW_DIR = "review"
LABELS = "labels.jsonl"
BATCH = 12  # frames asked about at once
TRAIN_FRAMES = 30000  # frames of tagged and of untagged items a head is trained on, besides markers and answers
POOL = 400  # candidates kept per ask, before no two alike are picked
TYPES = ("scene", "marker")
MIN_ITEMS = 10  # a tag is reviewed only with this many scenes, markers and images in the search index: less is nothing to learn from
SUGGEST = "suggest.json"
SUGGEST_SAMPLE = 6000  # items the tags are measured on, picked at random from the index
SUGGEST_LIMIT = 40  # tags listed
SUGGEST_MIN = 5  # a tag on fewer of the sampled items than this can't be measured
YES, NO, SKIP = 1, 0, -1
ANSWERS = {"yes": YES, "no": NO, "skip": SKIP, "clear": None}


def folder(conn):
    path = os.path.join(core.data_dir(conn), REVIEW_DIR)
    os.makedirs(path, exist_ok=True)
    return path


def slug(tag):
    return hashlib.sha1(tag.lower().encode()).hexdigest()[:16]


def at_key(at):
    return None if at is None else round(float(at), 1)


def label_key(entry):
    return entry["tag"], entry["type"], str(entry["id"]), at_key(entry.get("at"))


def encode_vector(vector):
    return base64.b64encode(core.np.asarray(vector, "<f2").tobytes()).decode()


def decode_vector(text):
    return core.np.frombuffer(base64.b64decode(text), "<f2").astype(core.np.float32)


def read_labels(root):
    """{label key: the entry} of the answers still standing (a cleared one is gone), later lines winning."""
    out = {}
    try:
        with open(os.path.join(root, LABELS)) as f:
            for line in f:
                try:
                    entry = json.loads(line)
                    key = label_key(entry)
                except (ValueError, KeyError):
                    continue
                if entry.get("a") is None:
                    out.pop(key, None)
                else:
                    out[key] = entry
    except OSError:
        pass
    return out


def append_labels(root, entries):
    """Adds the lines with one write, so two answers at once don't mix."""
    if entries:
        data = "".join(json.dumps(e, separators=(",", ":")) + "\n" for e in entries)
        with open(os.path.join(root, LABELS), "a") as f:
            f.write(data)


def tag_labels(labels, tag):
    return [e for e in labels.values() if e["tag"] == tag]


def counts(entries):
    return {"yes": sum(e["a"] == YES for e in entries), "no": sum(e["a"] == NO for e in entries),
            "skip": sum(e["a"] == SKIP for e in entries)}


# the tag in Stash

def find_tag(stash, name):
    """{id, name} of the tag called `name` (or having it as an alias, any case), else None."""
    text = json.dumps(str(name))
    found = stash.query("{ findTags(tag_filter: {name: {value: %s, modifier: EQUALS}, OR: {aliases: {value: %s, "
                        "modifier: EQUALS}}}, filter: {per_page: 1}) { tags { id name } } }" % (text, text))
    tags = found["findTags"]["tags"]
    return tags[0] if tags else None


def tag_items(stash, tag_id):
    """{type: {ids}} of the scenes, markers and images that carry the tag (a marker also by its primary tag), a
    kind of the tag counting as the tag."""
    crit = '{value: [%s], modifier: INCLUDES, depth: -1}' % json.dumps(str(tag_id))
    asks = {"scene": ("findScenes(scene_filter: {tags: %s}, filter: {%s}) { scenes { id } }", "findScenes", "scenes"),
            "marker": ("findSceneMarkers(scene_marker_filter: {tags: %s}, filter: {%s}) { scene_markers { id } }",
                       "findSceneMarkers", "scene_markers"),
            "image": ("findImages(image_filter: {tags: %s}, filter: {%s}) { images { id } }", "findImages", "images")}
    out = {}
    for kind, (ask, root, rows) in asks.items():
        data = stash.query("{ " + ask % (crit, core.EVERY) + " }")
        out[kind] = {str(r["id"]) for r in data[root][rows]}
    return out


def tags_with_content(stash):
    """[(tag name, items)] of the tags on at least MIN_ITEMS scenes, markers and images in Stash, most used first: the
    tags worth reviewing (review_next checks them against the search index)."""
    tags = stash.query("{ findTags(filter: {per_page: -1}) { tags { name scene_count image_count scene_marker_count } } }")["findTags"]["tags"]
    used = [(t["name"], sum(t.get(k) or 0 for k in ("scene_count", "image_count", "scene_marker_count"))) for t in tags]
    return sorted((t for t in used if t[1] >= MIN_ITEMS), key=lambda t: (-t[1], t[0]))


def too_few(index, items):
    """Whether fewer than MIN_ITEMS of the tag's items are in the search index."""
    return int(core.np.isin(tagged_codes(items), index.codes()).sum()) < MIN_ITEMS


def tagged_codes(items):
    return core.np.array(sorted(search.code_of(kind, i) for kind, ids in items.items() for i in ids), core.np.int64)


# the index's frames

def scan(index, kinds):
    """Yields (codes, at, vectors) for the frames of the live items of `kinds`, a chunk of the index at a time."""
    np = index.np
    wanted = np.array([search.KIND[k] for k in kinds], np.int64)
    for seg in index.segments:
        for g0, g1 in seg.chunks():
            ok = seg.alive[g0:g1] & np.isin(seg.gcodes[g0:g1] >> search.ID_BITS, wanted)
            if not ok.any():
                continue
            a, b = int(seg.starts[g0]), int(seg.ends[g1 - 1])
            rows = np.repeat(ok, (seg.ends - seg.starts)[g0:g1])
            yield seg.codes[a:b][rows], seg.at[a:b][rows], seg.floats(a, b)[rows]


def weak_frames(index, items, seed=0):
    """(vectors, labels, kinds) of the frames a head learns from besides answers: the frames of tagged markers, a
    sample of the tagged scenes' and images', and a sample of those of the items without the tag."""
    np = index.np
    rng = np.random.default_rng(seed)
    tagged = tagged_codes(items)
    per_item = max(len(index) / max(sum(index.counts().values()), 1), 1)
    rate = min(1.0, TRAIN_FRAMES / max(per_item * (len(tagged) or 1), 1))
    other = min(1.0, TRAIN_FRAMES / max(len(index), 1))
    X, y, kind = [], [], []
    for codes, _, vectors in scan(index, search.TYPES):
        has = np.isin(codes, tagged)
        marker = (codes >> search.ID_BITS) == search.KIND["marker"]
        keep = (has & marker) | (has & ~marker & (rng.random(len(codes)) < rate)) | (~has & (rng.random(len(codes)) < other))
        X.append(vectors[keep])
        y.extend(has[keep].astype(np.float32))
        kind.extend("marker" if m and h else "tagged" if h else "untagged" for m, h in zip(marker[keep], has[keep]))
    if not X:
        return np.zeros((0, index.dim), np.float32), np.zeros(0, np.float32), []
    return np.concatenate(X), np.array(y, np.float32), kind


def weak_for(root, index, name, items):
    """The weak frames of a tag, from its file when the index and the tag's items are what they were."""
    np = index.np
    stamp = hashlib.sha256(json.dumps([index.stamp(), sorted(map(int, tagged_codes(items)))]).encode()).hexdigest()
    path = os.path.join(root, slug(name) + ".weak.npz")
    try:
        with np.load(path) as f:
            if str(f["stamp"]) == stamp:
                return f["X"].astype(np.float32), f["y"], [active.KINDS[k] for k in f["kind"]]
    except (OSError, ValueError, KeyError):
        pass
    X, y, kind = weak_frames(index, items)
    write_npz(path, X=X.astype("<f2"), y=y, kind=np.array([active.KINDS.index(k) for k in kind], np.int8), stamp=stamp)
    return X, y, kind


def write_npz(path, **arrays):
    part = path + ".part"
    with open(part, "wb") as f:
        core.np.savez(f, **arrays)
    os.replace(part, path)


# heads

def head_path(root, name):
    return os.path.join(root, slug(name) + ".head.npz")


def load_head(root, name):
    """(q, b, meta) of the saved head, or None."""
    try:
        with core.np.load(head_path(root, name)) as f:
            return f["q"].astype(core.np.float32), float(f["b"]), json.loads(str(f["meta"]))
    except (OSError, ValueError, KeyError):
        return None


def train_head(root, index, name, items, labels):
    """Learns the tag's head from its weak frames and the answers, saves it and returns (q, b, meta); None when the
    tag has no frames to learn from (nothing carries it in the index)."""
    np = core.np
    X, y, kind = weak_for(root, index, name, items)
    mine = [e for e in tag_labels(labels, name) if e["a"] in (YES, NO) and "v" in e]
    rows = [(X[i], y[i], kind[i]) for i in range(len(y))] + [(decode_vector(e["v"]), e["a"], "answer") for e in mine]
    xs, ys, strength = active.training(np, rows)
    head = active.fit(np, xs, ys, strength) if len(ys) else None
    if head is None:
        return None
    meta = {"tag": name, "trained_at": int(time.time()), **{k: v for k, v in counts(mine).items() if k != "skip"}}
    write_npz(head_path(root, name), q=head[0], b=np.float32(head[1]), meta=json.dumps(meta))
    return head[0], head[1], meta


def head_for(root, index, name, items, labels):
    return load_head(root, name) or train_head(root, index, name, items, labels)


# modes

def open_index(conn):
    return search.Index(core.np, core.data_dir(conn), core.CLIP_MODEL)


def tag_arg(stash, args):
    name = str(args.get("tag") or "").strip()
    if not name:
        raise ValueError("review needs a tag")
    return find_tag(stash, name)


def review_next(conn, args):
    """{tag, queue?: uncertain|missing|wrong, count?, types?, pictures?} -> {problem, tag, queue, items: [{type, id,
    at, scene, score, has, picture}], status}: frames to answer about, most useful first. `score` is the head's
    probability; `has` says whether the item carries the tag. Problems: index_empty, unknown_tag, no_examples
    (nothing carries the tag, so there is nothing to learn from)."""
    np = core.np
    queue = args.get("queue") or "uncertain"
    count = max(1, min(int(args.get("count") or BATCH), 50))
    types = stashnet_search.search_types({"types": args.get("types") or TYPES})
    stash = core.Stash(conn)
    index = open_index(conn)
    if not len(index):
        return empty_next(queue, "index_empty")
    tag = tag_arg(stash, args)
    if tag is None:
        return empty_next(queue, "unknown_tag")
    root, items = folder(conn), tag_items(stash, tag["id"])
    if too_few(index, items):
        return empty_next(queue, "too_few", tag["name"])
    labels = read_labels(root)
    head = head_for(root, index, tag["name"], items, labels)
    if head is None:
        return empty_next(queue, "no_examples", tag["name"])
    answered = {(e["type"], e["id"], at_key(e.get("at"))) for e in tag_labels(labels, tag["name"])}
    tagged = tagged_codes(items)
    pool, frames, unsure = candidates(index, types, head, (tagged, answered), queue)
    save_stats(root, tag["name"], unsure, frames)
    chosen = []
    if pool:
        vectors = np.stack([p[3] for p in pool])
        chosen = [pool[i] for i in active.diverse(vectors, [p[1] for p in pool], range(len(pool)), count)]
    found = [frame_of(code, at, logit, tagged_has=bool(np.isin(code, tagged)))
             for _, code, at, _, logit in chosen]
    attach_scenes(stash, found)
    if args.get("pictures", True):
        attach_pictures(stash, found)
    return {"problem": None, "tag": tag["name"], "queue": queue, "items": found, "status": status_of(root, tag["name"], labels)}


def candidates(index, types, head, known, queue):
    """(the POOL most useful frames not answered yet [(priority, code, at, vector, logit)], how many frames were
    scored, how many the head is unsure about) of the index for `queue`. `known`: (tagged codes, answered keys)."""
    np = core.np
    tagged, answered = known
    pool, frames, unsure = [], 0, 0
    for codes, at, vectors in scan(index, types):
        logit = active.logits(np, vectors, head)
        frames += len(logit)
        unsure += int((np.abs(logit) < active.UNSURE).sum())
        prio = active.priority(np, logit, np.isin(codes, tagged), queue)
        for row in active.best(np, prio, POOL):
            kind, item_id = search.item_of(int(codes[row]))
            if (kind, str(item_id), at_key(None if np.isnan(at[row]) else at[row])) not in answered:
                pool.append((float(prio[row]), int(codes[row]), float(at[row]), vectors[row], float(logit[row])))
        pool = sorted(pool, key=lambda p: -p[0])[:POOL]
    return pool, frames, unsure


def empty_next(queue, problem, tag=None):
    return {"problem": problem, "tag": tag, "queue": queue, "items": [], "status": None}


def frame_of(code, at, logit, tagged_has):
    kind, item_id = search.item_of(code)
    return {"type": kind, "id": str(item_id), "at": None if math.isnan(at) else round(at, 1),
            "score": round(float(active.probability(core.np, logit)), 4), "has": tagged_has}


def attach_scenes(stash, found):
    """Gives each marker its scene (`scene`), the others themselves: where a frame is, for opening it in Stash."""
    markers = [f["id"] for f in found if f["type"] == "marker"]
    scenes = {}
    if markers:
        data = stash.query("{ findSceneMarkers(ids: %s) { scene_markers { id scene { id } } } }" % json.dumps(markers))
        scenes = {str(m["id"]): str(m["scene"]["id"]) for m in data["findSceneMarkers"]["scene_markers"]}
    for f in found:
        if f["type"] == "marker":
            f["scene"] = scenes.get(f["id"])
        else:
            f["scene"] = f["id"] if f["type"] == "scene" else None


def frame_picture(stash, frame):
    """The JPEG of a frame as a data link, None when it can't be read (a moved or deleted file)."""
    try:
        if frame["type"] == "marker":
            if not frame.get("scene"):
                return None
            data = stashnet_search.scene_picture(stash, frame["scene"], {"type": "scene", "id": frame["scene"], "at": frame["at"]})
        elif frame["type"] == "scene":
            data = stashnet_search.scene_picture(stash, frame["id"], frame)
        else:
            data = stashnet_search.image_picture(stash, frame["id"], frame)
    except Exception as e:  # one unreadable frame doesn't stop the batch
        core.log("w", f"review: no picture of {frame['type']} {frame['id']}: {e}")
        return None
    return "data:image/jpeg;base64," + base64.b64encode(data).decode() if data else None


def attach_pictures(stash, found):
    with ThreadPoolExecutor(max_workers=max(1, min(core.WORKERS, len(found)))) as pool:
        for frame, picture in zip(found, pool.map(lambda f: frame_picture(stash, f), found)):
            frame["picture"] = picture


def review_answer(conn, args):
    """{tag, answers: [{type, id, at?, answer: yes|no|skip|clear, score?}], train?} -> {problem, recorded, status}:
    notes the answers and learns the head again (unless train is false: when a client sends many in a row)."""
    stash = core.Stash(conn)
    index = open_index(conn)
    tag = tag_arg(stash, args)
    if tag is None:
        return {"problem": "unknown_tag", "recorded": 0, "status": None}
    root = folder(conn)
    items = tag_items(stash, tag["id"])
    if too_few(index, items):
        return {"problem": "too_few", "recorded": 0, "status": None}
    entries = [e for e in (answer_entry(index, tag["name"], a) for a in args.get("answers") or []) if e is not None]
    append_labels(root, entries)
    labels = read_labels(root)
    wanted = bool(entries or args.get("train") is True) and args.get("train", True) is not False
    trained = train_head(root, index, tag["name"], items, labels) if wanted and len(index) else None
    return {"problem": "no_examples" if wanted and not trained else None,
            "recorded": len(entries), "status": status_of(root, tag["name"], labels)}


def answer_entry(index, tag, a):
    """The label line of one answer, with the frame's vector for yes or no; None for a frame the index doesn't have
    (deleted since it was asked)."""
    if a.get("answer") not in ANSWERS:
        raise ValueError(f"answer takes {', '.join(ANSWERS)}, not {a.get('answer')!r}")
    entry = {"t": int(time.time()), "tag": tag, "type": a["type"], "id": str(a["id"]), "at": at_key(a.get("at")),
             "a": ANSWERS[a["answer"]]}
    if entry["a"] is not None:
        vector = index.vector_of(entry["type"], entry["id"], entry["at"])
        if vector is None:
            return None
        entry.update(v=encode_vector(vector), **({"p": round(float(a["score"]), 4)} if a.get("score") is not None else {}))
    return entry


def stats_path(root, name):
    return os.path.join(root, slug(name) + ".stats.json")


def read_stats(root, name):
    try:
        with open(stats_path(root, name)) as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def save_stats(root, name, unsure, frames):
    """Notes the share of the library's frames the head is unsure about, and the first one noted (`start`): the
    thing that falls as the head learns what you mean."""
    if not frames:
        return
    share = round(unsure / frames, 4)
    before = read_stats(root, name)
    with open(stats_path(root, name), "w") as f:
        json.dump({"start": before.get("start", share), "unsure": share, "frames": frames}, f)


def status_of(root, name, labels):
    mine = sorted(tag_labels(labels, name), key=lambda e: e["t"])
    head = load_head(root, name)
    shown = [(e["p"], e["a"] == YES) for e in mine if e["a"] in (YES, NO) and "p" in e]
    stats = read_stats(root, name)
    return {"tag": name, **counts(mine), "precision": active.precision(shown),
            "unsure": stats.get("unsure"), "unsure_start": stats.get("start"),
            "trained_at": head[2]["trained_at"] if head else None, "ready": len([e for e in mine if e["a"] != SKIP]) >= active.MIN_ANSWERS}


def review_status(conn, args):
    """{tag?} -> {problem, status} of one tag, or {tags: [{tag, yes, no, skip, precision, unsure, trained_at}], suggest: [the
    tags that have content (MIN_ITEMS or more items) and no answers yet, most used first]}."""
    root, labels = folder(conn), read_labels(folder(conn))
    if args.get("tag"):
        return {"problem": None, "status": status_of(root, str(args["tag"]).strip(), labels)}
    names = sorted({e["tag"] for e in labels.values()})
    return {"problem": None, "tags": [status_of(root, n, labels) for n in names],
            "suggest": [name for name, _ in tags_with_content(core.Stash(conn)) if name not in names]}


def review_suggest(conn, args):
    """{refresh?} -> {problem, tags: [{tag, items, found, answers}], measured}: the tags StashNet is least sure of,
    worst first, to choose what to train. `found` is how many of the 100 items it ranks first for the tag really
    have it (measured on a sample of your library against your tags, so a missing tag counts against it); `items`
    how many have the tag; `answers` how many you have answered for it. Only tags the search index has learned
    (30 or more items) are measured; the answer is kept until the index or your tags change."""
    np = core.np
    index = open_index(conn)
    if not len(index):
        return {"problem": "index_empty", "tags": [], "measured": 0}
    heads = learned.Learned(np, index.dir, core.CLIP_MODEL)
    root = folder(conn)
    stash = core.Stash(conn)
    labels = read_labels(root)
    stamp = json.dumps([index.stamp(), heads.stamp, len(heads)])
    kept = None
    try:
        with open(os.path.join(root, SUGGEST)) as f:
            kept = json.load(f)
    except (OSError, ValueError):
        pass
    if not (kept and kept.get("stamp") == stamp) or args.get("refresh"):
        kept = {"stamp": stamp, **measure_tags(stash, index, heads)}
        part = os.path.join(root, SUGGEST + ".part")
        with open(part, "w") as f:
            json.dump(kept, f)
        os.replace(part, os.path.join(root, SUGGEST))
    answered = {name: counts(tag_labels(labels, name)) for name in {e["tag"] for e in labels.values()}}
    tags = [{**t, "answers": answered.get(t["tag"], {}).get("yes", 0) + answered.get(t["tag"], {}).get("no", 0)}
            for t in kept["tags"]]
    return {"problem": None, "tags": tags[:SUGGEST_LIMIT], "measured": kept["measured"]}


def measure_tags(stash, index, heads):
    """{tags: [{tag, items, found}] worst first, measured: tags measured}: each learned tag scored on a sample of the
    indexed items against the tags they have in Stash."""
    np = core.np
    entries = {entry[0]: entry for entry in heads.by_text.values()}
    if not entries:
        return {"tags": [], "measured": 0}
    _, pages = stash.item_tag_pages()
    codes, sample = index.codes(), learned.Sample(SUGGEST_SAMPLE)
    for items in pages:
        keys = sorted(items)
        stored = np.isin(np.array([search.item_code(k) for k in keys], np.int64), codes)
        for key, indexed in zip(keys, stored):
            if indexed:
                sample.add(key, items[key])
    names = dict(sample.items)
    found, X = index.item_vectors(items=[tuple(key.split(":", 1)) for key in names])
    have = [names["%s:%s" % f] for f in found]
    out = []
    for name, (_, query, bias) in entries.items():
        y = np.array([name in n for n in have], bool)
        if y.sum() < SUGGEST_MIN or len(y) - y.sum() < SUGGEST_MIN:
            continue
        right = active.r_precision(np, X @ query + bias, y)
        items = sample.counts.get(name, int(y.sum()))
        out.append({"tag": name, "items": items, "found": round(right, 3), "need": (1 - right) * np.log2(items + 1)})
    out.sort(key=lambda t: -t["need"])
    return {"tags": [{k: v for k, v in t.items() if k != "need"} for t in out], "measured": len(out)}
