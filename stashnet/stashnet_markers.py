"""Suggested markers for a scene (the suggest_markers mode): one where each new act or position begins, tagged with a
primary tag the user's markers already use, and extra ones for tags asked for. Only reads the search index.

One choice is learned among the primary tags on enough indexed markers and "nothing to mark", from the frames of those
markers, from the scene frames their stretches cover and, for nothing, from the scene frames before the first marker of
the marked scenes (intros, talking, undressing). A frame is told by its vector and by how it differs from its scene's
average, so that who is in the scene and where matters less. The heads are saved as <data>/search/marker-heads.npy and
.json like learned.py's queries, at the end of Update search index or else on the first call. Each of a scene's frames
gets a probability per tag, and the likeliest run of tags over them is taken (Viterbi: a change of tag costs SWITCH).

A scene's own markers are taken as fact, and only what is missing between them is suggested. A marker with an end
covers that stretch; one without covers until another tag is seen after its own was. For such a scene the heads are
learned without its markers (marker-heads-scene.npy and .json), or what was missed there would have been learned as theirs.

A suggested marker starts LEAD_IN early, to show the lead-up. The starts suggested so are noted in
<data>/suggested-markers.jsonl ({scene, start, lead}), and a marker made at one of them is learned from `lead` seconds
in, so the lead-up isn't learned as the act. Markers made by hand are learned from their start.
"""

import bisect
import contextlib
import hashlib
import json
import os

import learned
import search

import stashnet_core as core
import stashnet_indexing
import stashnet_review
import stashnet_search

FILES = ("marker-heads.npy", "marker-heads.json")
SCENE_FILES = ("marker-heads-scene.npy", "marker-heads-scene.json")  # learned without the asked scene's own markers
SUGGESTED = "suggested-markers.jsonl"
SAME_START = 1  # seconds a marker's start may differ from a suggested one and still be it
MIN_MARKERS = 5  # a primary tag on fewer indexed markers has no head
MIN_STEPS = 2500  # a small library's frames are gone through until the heads have had this many steps
LEAD_IN = 2  # seconds a suggested marker starts before its tag is seen
SPAN = 120  # seconds a marker without an end covers at most, up to the next marker
MOST = 25000  # frames learned from at most, picked at random
NONE = 0.1  # a frame where no tag reaches this probability has none
NOTHING = ""  # the head for what isn't marked; Stash has no tag without a name
MARKED = 3  # a scene with this many markers was marked through: what comes before the first one is nothing to mark
LEAD = 15  # seconds before that first marker still left out, in case it was set late
STRONG = 0.5  # a stretch whose tag scores under this isn't sure of it
CLOSE = 0.6  # and then the next best tag, with this much of that score, is given too
SWITCH = 2.5  # what a change of tag costs, in log odds: one odd frame doesn't make a marker
THRESHOLD = 0.6  # a requested tag's own head or query shows it from this probability
WORDS = 0.99  # a requested tag found by its words only: a frame beating this share of the library's scene frames
SAMPLE = 20000  # scene frames that share is measured on


# training

def suggested_path(index):
    return os.path.join(os.path.dirname(index.dir), SUGGESTED)


def suggested_starts(index):
    """{scene id: [(start, seconds it is early by)]} of the markers suggested with a lead-up."""
    out = {}
    try:
        with open(suggested_path(index)) as f:
            for line in f:
                with contextlib.suppress(ValueError, KeyError, TypeError):
                    entry = json.loads(line)
                    out.setdefault(str(entry["scene"]), []).append((float(entry["start"]), float(entry["lead"])))
    except OSError:
        pass
    return out


def note_suggested(index, scene, found):
    """Notes the starts of the markers `found` in `scene`, suggested LEAD_IN seconds before their tag was seen."""
    if found:
        with open(suggested_path(index), "a") as f:  # one write, so two calls at once don't mix
            f.write("".join(json.dumps({"scene": scene, "start": m["start"], "lead": LEAD_IN}) + "\n" for m in found))


def learned_from(start, end, suggested=()):
    """The second a marker is learned from: its start, or past the lead-up when it was made at a `suggested` start
    [(start, lead)]; a marker too short to spare that is learned whole."""
    lead = next((lead for at, lead in reversed(suggested) if abs(at - start) <= SAME_START), 0)
    return start if end is not None and end - start < 2 * lead else start + lead


def marker_rows(stash, left_out=(), suggested=None):
    """({marker id: (its primary tag's name, the second it is learned from, its scene's id)}, {scene id: [(start, end or None, tag
    name, learned from)] by start}) of every marker in Stash but those in `left_out` (ids)."""
    tags, scenes = {}, {}
    for rows in stash.pages("marker", "seconds end_seconds scene { id } primary_tag { name }"):
        for row in rows:
            if str(row["id"]) not in left_out:
                name, start, end = row["primary_tag"]["name"], float(row["seconds"]), row.get("end_seconds")
                end, scene = None if end is None else float(end), str(row["scene"]["id"])
                since = learned_from(start, end, (suggested or {}).get(scene, ()))
                tags[str(row["id"])] = name, since, scene
                scenes.setdefault(scene, []).append((start, end, name, since))
    return tags, {scene: sorted(found, key=lambda m: m[0]) for scene, found in scenes.items()}


def stretch_of(marked, second):
    """The tag of the marker among `marked` [(start, end or None, tag, learned from)] whose stretch holds `second`, NOTHING before
    the first one of a scene marked through, else None: nothing is known of it."""
    if second < marked[0][0] - LEAD:
        return NOTHING if len(marked) >= MARKED else None
    n = bisect.bisect_right([m[0] for m in marked], second) - 1
    if n < 0:
        return None
    start, end, name, since = marked[n]
    until = start + SPAN if end is None else end
    return name if since <= second <= until else None


def features(np, frames, mean):
    """Frames [n, dim] as the heads see them [n, 2 dim]: each, and how it differs from its scene's `mean` frame."""
    apart = frames - mean
    return np.concatenate([frames, apart / np.maximum(np.linalg.norm(apart, axis=1, keepdims=True), 1e-6)], axis=1)


def frames_of(index, scenes):
    """{scene id: (seconds, vectors)} of the scene frames of those of `scenes` (ids) in the index."""
    np = index.np
    wanted = {search.code_of("scene", scene): scene for scene in scenes}
    found = {}
    for codes, at, frames in stashnet_review.scan(index, ("scene",)):
        for code in set(codes.tolist()) & wanted.keys():
            found.setdefault(wanted[code], []).append((at[codes == code], frames[codes == code]))
    return {scene: tuple(np.concatenate(column) for column in zip(*parts)) for scene, parts in found.items()}


def timeline_frames(np, shown, scenes):
    """([features], tag name or NOTHING per frame) of the frames `shown` (frames_of) of the marked `scenes` that
    stretch_of() knows."""
    vectors, names = [], []
    for scene, (at, frames) in shown.items():
        found = [stretch_of(scenes[scene], t) for t in at.tolist()]
        known = np.array([name is not None for name in found], bool)
        vectors.append(features(np, frames[known], frames.mean(axis=0)))
        names += [name for name in found if name is not None]
    return vectors, names


def scene_sample(index, size, seed=0):
    """About `size` frames of the index's scenes, picked at random."""
    np = index.np
    rng = np.random.default_rng(seed)
    rate = min(1.0, size / max(index.counts()["scene"] * 81, 1))  # a scene has up to 81 frames
    out = [vectors[rng.random(len(codes)) < rate]
           for codes, _, vectors in stashnet_review.scan(index, ("scene",))]
    return np.concatenate(out) if out else np.zeros((0, index.dim), np.float32)


def marker_frames(index, tags, means):
    """([features], tag name per frame, {tag: markers}) of the indexed markers of `tags` ({id: (name, the second it
    is learned from, scene id)}) whose scene's mean frame is in `means`."""
    np = index.np
    vectors, names, markers = [], [], {}
    seen = set()
    for codes, at, frames in stashnet_review.scan(index, ("marker",)):
        ids = [search.item_of(c)[1] for c in codes]
        keep = [n for n, (i, t) in enumerate(zip(ids, at.tolist())) if i in tags and t >= tags[i][1] and tags[i][2] in means]
        for n in keep:
            name = tags[ids[n]][0]
            names.append(name)
            if ids[n] not in seen:
                seen.add(ids[n])
                markers[name] = markers.get(name, 0) + 1
        if keep:
            vectors.append(features(np, frames[keep], np.stack([means[tags[ids[n]][2]] for n in keep])))
    return vectors, names, markers


def train(stash, index, left_out=(), files=FILES):
    """Learns the heads and saves them, unless neither the index nor the markers changed since. Returns the number
    of tags with a head."""
    np = index.np
    tags, scenes = marker_rows(stash, left_out, suggested_starts(index))
    stamp = hashlib.sha256(json.dumps([index.stamp(), sorted(tags.items()), sorted(scenes.items()), LEAD, SPAN])
                           .encode()).hexdigest()
    before = load(index, files)
    if before.stamp == stamp:
        return sum(tag["name"] != NOTHING for tag in before.tags)
    shown = frames_of(index, scenes)
    X, frame_tags, markers = marker_frames(index, tags, {scene: frames.mean(axis=0) for scene, (_, frames) in shown.items()})
    names = sorted((n for n, c in markers.items() if c >= MIN_MARKERS), key=lambda n: -markers[n])
    heads, weights, bias = [], np.zeros((0, 2 * index.dim), np.float32), np.zeros(0, np.float32)
    if names:
        timeline, timeline_tags = timeline_frames(np, shown, scenes)
        frame_tags += timeline_tags
        heads = names + [NOTHING] if NOTHING in timeline_tags else names
        column = {n: j for j, n in enumerate(heads)}
        known = np.array([name in column for name in frame_tags], bool)
        X = np.concatenate(X + timeline)[known]
        y = np.array([column[name] for name in frame_tags if name in column])
        if len(X) > MOST:
            pick = np.random.default_rng(0).choice(len(X), MOST, replace=False)
            X, y = X[pick], y[pick]
        epochs = max(learned.EPOCHS, -(-MIN_STEPS // max(1, len(X) // learned.BATCH)))
        weights, bias = learned.train_choice(np, X, y, len(heads), epochs=epochs)
    learned.save(np, index.dir, core.CLIP_MODEL, heads, weights, bias, [markers.get(n, 0) for n in heads],
                 stamp=stamp, files=files)
    core.log("i", f"marker tags: learned {len(names)} of {len(markers)} primary tags")
    return len(names)


def load(index, files=FILES):
    return learned.Learned(index.np, index.dir, core.CLIP_MODEL, files)


def update(conn):
    """Part of Update search index. A failure doesn't fail the update: the heads learned before stay."""
    try:
        train(core.Stash(conn), stashnet_indexing.open_index(conn))
    except Exception as e:
        core.log("w", f"marker tags: not updated ({e}); suggestions use the ones learned before")


# suggesting

def viterbi(np, scores, switch):
    """The column of each row of log probabilities `scores` [frames, states] on the likeliest path, a change of
    column costing `switch`."""
    total = scores[0].copy()
    came = np.zeros(scores.shape, np.int64)
    for t in range(1, len(scores)):
        best = int(total.argmax())
        stay = total >= total[best] - switch
        came[t] = np.where(stay, np.arange(len(total)), best)
        total = np.where(stay, total, total[best] - switch) + scores[t]
    path = [int(total.argmax())]
    for t in range(len(scores) - 1, 0, -1):
        path.append(int(came[t, path[-1]]))
    return path[::-1]


def runs(labels):
    """[(label, first, end)] of the runs of equal labels."""
    out = []
    for i, label in enumerate(labels):
        if out and out[-1][0] == label:
            out[-1] = (label, out[-1][1], i + 1)
        else:
            out.append((label, i, i + 1))
    return out


def bounds(np, at):
    """(seconds between frames, the second each frame's stretch begins, then where the last one ends): halfway
    between two frames."""
    every = float(np.median(np.diff(at))) if len(at) > 1 else 0.0
    edges = [max(0.0, float(at[0]) - every / 2)] + [float(a + b) / 2 for a, b in zip(at[:-1], at[1:])]
    return every, edges + [float(at[-1]) + every / 2]


def marker(edges, first, end, name, score, how):
    return {"start": round(edges[first], 1), "end": round(edges[end], 1), "tag": name, "tags": [],
            "score": round(float(score), 4), "how": how}


def scene_markers(stash, scene):
    """[{id, start, end or None, tags: the primary tag's name first}] of a scene's markers, by start."""
    found = stash.query('{ findScene(id: %s) { scene_markers { id seconds end_seconds primary_tag { name } tags { name } } } }'
                        % json.dumps(scene))["findScene"] or {}
    out = [{"id": str(m["id"]), "start": float(m["seconds"]),
            "end": None if m.get("end_seconds") is None else float(m["end_seconds"]),
            "tags": [m["primary_tag"]["name"]] + [t["name"] for t in m.get("tags") or []]}
           for m in found.get("scene_markers") or []]
    return sorted(out, key=lambda m: m["start"])


def covered(np, at, existing, free, names):
    """Per frame, the column the `existing` markers fix it to (len(names): their tag has no head), else -1. `free`
    is the column of each frame's likeliest path without them."""
    fixed = np.full(len(at), -1)
    for n, m in enumerate(existing):
        column = names.index(m["tags"][0]) if m["tags"][0] in names else len(names)
        first = int(at.searchsorted(m["start"], "left"))
        if m["end"] is not None:
            end = int(at.searchsorted(m["end"], "right"))
        else:
            until = existing[n + 1]["start"] if n + 1 < len(existing) else float("inf")
            own = {names.index(t) for t in m["tags"] if t in names}
            end = lasts(at, free, own, len(names), m["start"], (first, int(at.searchsorted(until, "left"))))
        fixed[first:end] = column
    return fixed


def lasts(at, free, own, none, start, span):
    """Where among the frames `span` (first, end) a marker without an end stops: at another tag than its `own`
    once one of those was seen, or SPAN seconds after its `start` when none was. `none` is the column of no tag."""
    seen = False
    for i in range(*span):
        seen = seen or free[i] in own
        changed = seen and free[i] not in own and free[i] < none
        if changed or (not seen and at[i] > start + SPAN):
            return i
    return span[1]


def positions(np, probability, names, edges, nothing_to_mark=0.0, at=None, existing=()):
    """One marker per stretch of the likeliest run of tags over the frames; `probability` [frames, tags], and how
    likely each frame is nothing to mark. With `existing` markers (and the frames' seconds `at`), only what they
    don't cover, the run passing through their tags."""
    none = np.maximum(np.full(len(probability), NONE, np.float32), nothing_to_mark)[:, None]
    share = np.clip(np.concatenate([probability, none], axis=1), 1e-6, 1 - 1e-6)
    scores = np.log(share / (1 - share))  # log odds: log probability barely tells 0.8 from none's 0.5
    path = viterbi(np, scores, SWITCH)
    fixed = np.full(len(path), -1)
    if existing:
        fixed = covered(np, at, existing, path, names)
        for i in np.flatnonzero(fixed >= 0):
            scores[i] = -1e9
            scores[i, fixed[i]] = 0
        path = viterbi(np, scores, SWITCH)
    labels = [len(names) if fixed[i] >= 0 else label for i, label in enumerate(path)]
    found = [(tag, first, end) for tag, first, end in runs(labels) if tag < len(names)
             # the same tag right before or after a marker is that marker's stretch
             and not (first and fixed[first - 1] == tag) and not (end < len(fixed) and fixed[end] == tag)]
    out = []
    for tag, first, end in found:
        means = probability[first:end].mean(axis=0)
        one = marker(edges, first, end, names[tag], means[tag], "markers")
        one["tags"] = [names[i] for i in runner_up(np, means, tag)]
        out.append(one)
    return out


def runner_up(np, means, tag):
    """[the next best tag] of a stretch not sure of its `tag`, when that one is close behind and above NONE."""
    others = [i for i in np.argsort(-means).tolist() if i != tag]
    if means[tag] >= STRONG or not others:
        return []
    best = others[0]
    return [best] if means[best] >= max(NONE, CLOSE * means[tag]) else []


def lead_in(found, seconds):
    """`found` with each marker starting `seconds` earlier; a position's marker ends where the next one now starts."""
    for m in found:
        m["start"] = round(max(0.0, m["start"] - seconds), 1)
    for before, after in zip(found, found[1:]):
        if before["how"] == after["how"] == "markers":
            before["end"] = min(before["end"], after["start"])
    return found


def stretches(score, threshold, edges, name, how):
    """A marker for each stretch of frames scoring `threshold` or more, one frame below it not ending one."""
    on = score >= threshold
    on[1:-1] |= on[:-2] & on[2:]
    return [marker(edges, first, end, name, score[first:end].max(), how) for shown, first, end in runs(on.tolist())
            if shown]


def requested(conn, stash, index, tag, frames, edges):
    """The markers of a requested tag without a marker head ({id, name}, id None when Stash has no such tag): by the
    tag-review head, else the learned search query, else its words."""
    np, name = index.np, tag["name"]
    if tag["id"]:
        items = stashnet_review.tag_items(stash, tag["id"])
        if not stashnet_review.too_few(index, items):
            root = stashnet_review.folder(conn)
            head = stashnet_review.head_for(root, index, name, items, stashnet_review.read_labels(root))
            if head:
                return stretches(probability(np, frames, head[0], head[1]), THRESHOLD, edges, name, "review")
        query = learned.Learned(np, index.dir, core.CLIP_MODEL).find(name) if core.LEARN_TAGS else None
        if query:
            return stretches(probability(np, frames, query[1], query[2]), THRESHOLD, edges, name, "learned")
    vector = stashnet_search.ml_text_vector(name)
    others = np.sort(scene_sample(index, SAMPLE) @ vector)
    share = np.searchsorted(others, frames @ vector) / max(len(others), 1)
    return stretches(share, WORDS, edges, name, "words")


def probability(np, frames, q, b):
    return 1 / (1 + np.exp(-np.clip(frames @ q + b, -30, 30)))


def chances(np, heads, frames, mean):
    """(probability [frames, tags] of each head's tag, probability per frame of nothing to mark), adding up to 1."""
    entries = [heads.find(tag["name"]) for tag in heads.tags]
    weights, bias = np.stack([q for _, q, _ in entries]), np.array([b for _, _, b in entries], np.float32)
    p = learned.softmax(np, features(np, frames, mean) @ weights.T + bias)
    named = [i for i, tag in enumerate(heads.tags) if tag["name"] != NOTHING]
    return p[:, named], p[:, [i for i, tag in enumerate(heads.tags) if tag["name"] == NOTHING]].sum(axis=1)


def known_tags(stash):
    """{lowercased name or alias: {id, name}} of Stash's tags, a name winning over another tag's alias."""
    tags = stash.query("{ findTags(filter: {per_page: -1}) { tags { id name aliases } } }")["findTags"]["tags"]
    found = {a.lower(): {"id": str(t["id"]), "name": t["name"]} for t in tags for a in t.get("aliases") or []}
    found.update({t["name"].lower(): {"id": str(t["id"]), "name": t["name"]} for t in tags})
    return found


def wanted_tags(args, known):
    """The `tags` asked for as [{id, name}], each once."""
    tags = args.get("tags") or []
    tags = tags if isinstance(tags, (list, tuple)) else [tags]
    out = {}
    for text in (str(t).strip() for t in tags):
        if text:
            tag = known.get(text.lower()) or {"id": None, "name": text}
            out[tag["name"].lower()] = tag
    return list(out.values())


def part(at, edges, item):
    """(first, end) of the frames within the item's `start` and `end`, and the edges of those."""
    lo, hi = item.get("start"), item.get("end")
    first = 0 if lo is None else int(at.searchsorted(float(lo), "left"))
    end = len(at) if hi is None else int(at.searchsorted(float(hi), "right"))
    end = max(first, end)
    return first, end, edges[first:end + 1]


def scene_arg(args):
    item = core.parse_item(args.get("item"))
    if item.get("type") != "scene" or not str(item.get("id") or "").isdigit():
        raise ValueError("suggest_markers needs a scene: {type: scene, id} or its Stash link")
    return str(item["id"])


def nothing(problem):
    return {"problem": problem, "every": None, "markers": []}


def missing(found, existing, near):
    """`found` but those that start within `near` seconds of an `existing` marker, or show a tag one already there
    has while it lasts."""
    def there(m, have):
        same = m["tag"] in have["tags"]
        within = have["start"] <= m["start"] <= (have["start"] + SPAN if have["end"] is None else have["end"])
        return abs(m["start"] - have["start"]) <= near or (same and within)
    return [m for m in found if not any(there(m, have) for have in existing)]


def suggest_markers(conn, args):
    """{item: a scene (its start and end, in seconds, limit what is looked at), tags?: names to find and mark too, } -> {problem, every, markers: [{start, end, tag: {id, name},
    tags: [{id, name}], score, how}]}, by start. Writes nothing to Stash."""
    scene = scene_arg(args)
    index = stashnet_indexing.open_index(conn)
    if not len(index):
        return nothing("index_empty")
    if not index.counts()["scene"]:
        return nothing("type_not_indexed")
    at, frames = index.frames("scene", scene)
    if not len(at):
        return nothing("not_indexed")
    stash = core.Stash(conn)
    existing = scene_markers(stash, scene)
    files = SCENE_FILES if existing else FILES
    if existing or not os.path.exists(os.path.join(index.dir, files[1])) or not load(index).stamp:
        train(stash, index, {m["id"] for m in existing}, files)
    answer = suggest(conn, stash, index, at, frames, args, existing, load(index, files))
    note_suggested(index, scene, answer["markers"])
    return answer


def suggest(conn, stash, index, at, frames, args, existing=(), heads=None):
    """suggest_markers for a scene's frames (seconds `at`, unit vectors `frames`) with `heads` (default: those saved)
    and the scene's `existing` markers."""
    np = index.np
    known = known_tags(stash)
    wanted = wanted_tags(args, known)
    heads = heads or load(index)
    tags = [tag for tag in heads.tags if tag["name"] != NOTHING]
    names = [tag["name"] for tag in tags]
    extra = [tag for tag in wanted if tag["name"] not in names]
    if not names and not extra:
        return nothing("no_examples")
    every, edges = bounds(np, at)
    first, end, edges = part(at, edges, core.parse_item(args.get("item")))
    mean = frames.mean(axis=0)  # of the whole scene, whatever part is asked for
    at, frames = at[first:end], frames[first:end]
    if not len(frames):
        return {"problem": None, "every": round(every, 1), "markers": []}
    markers = []
    if names:
        p, nothing_to_mark = chances(np, heads, frames, mean)
        markers = positions(np, p, names, edges, nothing_to_mark, at, existing)
    for tag in extra:
        markers += requested(conn, stash, index, tag, frames, edges)
    if existing:
        markers = missing(markers, existing, every / 2 + LEAD_IN)
    ids = {tag["name"]: tag for tag in wanted}
    def named(name):
        return ids.get(name) or known.get(name.lower()) or {"id": None, "name": name}

    for found in markers:
        found["tag"], found["tags"] = named(found["tag"]), [named(name) for name in found["tags"]]
    for how in ("markers", "review", "learned", "words"):  # an asked tag's marker doesn't end a position's
        lead_in([m for m in markers if m["how"] == how], LEAD_IN)
    return {"problem": None, "every": round(every, 1), "markers": sorted(markers, key=lambda m: (m["start"], m["end"]))}
