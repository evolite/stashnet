"""Do the tag queries StashNet learns (stashnet/learned.py) find more than a tag's name? Offline: changes nothing.

Items are split by shoot (a scene with its markers, a gallery, a folder; images in a folder of over 500 alone), a
quarter held out, and held-out items with a near-copy in training are left out. Queries are learned from the rest,
for every tag learned.py would learn, and each tag with enough held-out items is searched both ways, as the plugin
does: by its name as text (each item scores by its best frame) and by its learned query (by its average frame).
Reports average precision (1.0 = all tagged items first) and precision in the top 20, per tag, by how many items
carry the tag, and per kind.

Runs where Stash and Immich ML are reachable and the index is readable:
  python3 -I tests/tag_eval.py <stash config dir> [seed, default 0] [tags shown, default 20]
Env: STASH_URL (http://localhost:9999), FACE_ML_URL (http://immich-ml:3003). The api_key is read from
<dir>/config.yml.
"""
import collections, json, os, re, sys, time, urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "stashnet"))
os.environ.setdefault("FACE_ML_URL", "http://immich-ml:3003")
import learned
import people
import search
import stashnet as sn

STASH = os.environ.get("STASH_URL", "http://localhost:9999")
TOP = 20
TEST_SHARE = 0.25
NEAR = 0.95  # a held-out item this close to a training item is a copy of it
BIG_FOLDER = 500  # images in a bigger folder are split one by one
LEAST_HELD = 5  # held-out items a tag needs to be scored
BUCKETS = (30, 60, 120, 250, 500, 1000, 10 ** 9)


def query(key, text):
    request = urllib.request.Request(f"{STASH}/graphql", json.dumps({"query": text}).encode(),
                                     {"ApiKey": key, "Content-Type": "application/json"})
    with urllib.request.urlopen(request, timeout=600) as response:
        return json.load(response)["data"]


def library(key):
    """{"<kind>:<id>": (tag names, shoot)}"""
    out = {}
    for s in query(key, "{findScenes(filter:{per_page:-1}){scenes{id tags{name}}}}")["findScenes"]["scenes"]:
        out["scene:" + s["id"]] = ({t["name"] for t in s["tags"]}, "s" + s["id"])
    for m in query(key, "{findSceneMarkers(filter:{per_page:-1}){scene_markers{id scene{id} primary_tag{name} "
                        "tags{name}}}}")["findSceneMarkers"]["scene_markers"]:
        out["marker:" + m["id"]] = ({m["primary_tag"]["name"]} | {t["name"] for t in m["tags"]}, "s" + m["scene"]["id"])
    for i in query(key, "{findImages(filter:{per_page:-1}){images{id tags{name} galleries{id} "
                        "visual_files{... on ImageFile{path} ... on VideoFile{path}}}}}")["findImages"]["images"]:
        shoot = ("g" + i["galleries"][0]["id"] if i["galleries"] else
                 "d" + os.path.dirname(i["visual_files"][0]["path"]) if i["visual_files"] else "i" + i["id"])
        out["image:" + i["id"]] = ({t["name"] for t in i["tags"]}, shoot)
    return out


def average_precision(np, scores, right):
    hit = right[np.argsort(-scores)]
    return float((np.cumsum(hit) / np.arange(1, len(hit) + 1))[hit > 0].mean())


def main(config_dir, seed=0, shown=20):
    np = sn.np = people.ensure_numpy(os.path.join(config_dir, sn.DATA_DIR))
    key = (re.search(r"^api_key:\s*(\S+)", open(os.path.join(config_dir, "config.yml")).read(), re.M) or [0, ""])[1]
    known = library(key)

    keys, frames = [], []
    index = search.Index(np, os.path.join(config_dir, sn.DATA_DIR), sn.CLIP_MODEL)
    for seg in index.segments:
        for g in np.flatnonzero(seg.alive):
            item = "%s:%s" % search.item_of(seg.gcodes[g])
            if known.get(item, ((),))[0]:
                keys.append(item)
                frames.append(seg.floats(int(seg.starts[g]), int(seg.ends[g])))
    F = np.concatenate(frames)
    starts = np.cumsum([0] + [len(f) for f in frames[:-1]])
    M = np.stack([f.mean(0) for f in frames])
    M /= np.linalg.norm(M, axis=1, keepdims=True)
    del frames
    kinds = np.array([k.split(":")[0] for k in keys])

    size = collections.Counter(known[k][1] for k in keys)
    unit = [known[k][1] if size[known[k][1]] <= BIG_FOLDER else k for k in keys]
    rng = np.random.default_rng(seed)
    test_units = {u for u in sorted(set(unit)) if rng.random() < TEST_SHARE}
    test = np.array([u in test_units for u in unit])
    train, held = np.flatnonzero(~test), np.flatnonzero(test)
    copy = np.concatenate([(M[held[i:i + 2048]] @ M[train].T).max(1) >= NEAR for i in range(0, len(held), 2048)])
    held = held[~copy]

    started = time.time()
    names, Q, bias, counts = learned.fit(np, M[train], [known[keys[i]][0] for i in train], seed)
    took = time.time() - started
    truth = np.array([[n in known[keys[i]][0] for n in names] for i in held], np.float32)
    scored = [j for j in range(len(names)) if truth[:, j].sum() >= LEAST_HELD]
    print(f"{len(keys)} tagged items {dict(collections.Counter(kinds.tolist()))}; train {len(train)}, held out "
          f"{len(held)} ({copy.sum()} copies of training items left out)\n{len(names)} tags learned in {took:.0f} s, "
          f"{len(scored)} with {LEAST_HELD}+ held-out items scored\n")

    text = np.stack([sn.ml_text_vector(names[j]) for j in scored]).T.astype(np.float32)
    by_text = np.maximum.reduceat(F @ text, starts, axis=0)[held]  # best frame, as search ranks a text
    by_tag = (np.add.reduceat(F @ Q[scored].T, starts, axis=0) / np.diff([*starts, len(F)])[:, None])[held] \
        + bias[scored]  # average frame score, as search ranks a learned tag
    rows = []
    for c, j in enumerate(scored):
        right = truth[:, j]
        rows.append((names[j], counts[j], int(right.sum()),
                     average_precision(np, by_text[:, c], right), average_precision(np, by_tag[:, c], right),
                     right[np.argsort(-by_text[:, c])[:TOP]].mean(), right[np.argsort(-by_tag[:, c])[:TOP]].mean()))

    print(f"{'tag':24} {'train':>6} {'held':>5}  {'AP text':>7} {'tag':>6}  {'P@20 text':>9} {'tag':>5}")
    for name, n, h, a, b, p, q in rows[:shown]:
        print(f"{name[:24]:24} {n:6} {h:5}  {a:7.3f} {b:6.3f}  {p:9.2f} {q:5.2f}")
    ap = np.array([r[3:5] for r in rows])
    p20 = np.array([r[5:7] for r in rows])
    print(f"{'mean of ' + str(len(rows)) + ' tags':37}  {ap[:, 0].mean():7.3f} {ap[:, 1].mean():6.3f}  "
          f"{p20[:, 0].mean():9.2f} {p20[:, 1].mean():5.2f}")
    print(f"learned query worse than the name: {int((ap[:, 1] < ap[:, 0]).sum())} of {len(rows)} tags\n")

    print(f"{'items in training':18} {'tags':>5}  {'AP text':>7} {'tag':>6}  {'worse':>5}")
    counts_arr = np.array([r[1] for r in rows])
    for lo, hi in zip(BUCKETS, BUCKETS[1:]):
        sel = (counts_arr >= lo) & (counts_arr < hi)
        if sel.any():
            label = f"{lo}+" if hi == BUCKETS[-1] else f"{lo}-{hi - 1}"
            print(f"{label:18} {sel.sum():5}  {ap[sel, 0].mean():7.3f} {ap[sel, 1].mean():6.3f}  "
                  f"{int((ap[sel, 1] < ap[sel, 0]).sum()):5}")
    print()
    for kind in search.TYPES:
        sel = kinds[held] == kind
        cols = [c for c, j in enumerate(scored) if truth[sel, j].sum() >= LEAST_HELD]
        if sel.sum() >= 50 and cols:
            a = np.mean([average_precision(np, by_text[sel, c], truth[sel, scored[c]]) for c in cols])
            b = np.mean([average_precision(np, by_tag[sel, c], truth[sel, scored[c]]) for c in cols])
            print(f"{kind}s only ({sel.sum()} items, {len(cols)} tags): AP text {a:.3f}, tag {b:.3f}")


if __name__ == "__main__":
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    main(sys.argv[1], *(int(a) for a in sys.argv[2:4]))
