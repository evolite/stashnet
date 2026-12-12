"""Can your Stash tags teach search better queries, on top of the fixed CLIP model? Offline: changes nothing.

For each of the most used tags, compares on held-out items what search would rank with the tag's name as text
(today) against query vectors learned from the tagged items in training: the tags' average picture (proto), that
minus the library's average (contrast), a logistic regression per tag (probe), and text mixed with each. Every
query scores an item by its best frame, as search does, so a learned one could be used as it is. Reports average
precision (1.0 = all tagged items first) and precision in the top 20, per tag and on average, and per kind.

Items are split by shoot (a scene with its markers, a gallery, a folder; images in a folder of over 500 alone),
a quarter for testing, and test items with a near-copy in training are left out.

Runs where Stash and Immich ML are reachable and the index is readable:
  python3 -I tests/tag_eval.py <stash config dir> [tags, default 20] [seed, default 0]
Env: STASH_URL (http://localhost:9999), FACE_ML_URL (http://immich-ml:3003). The api_key is read from
<dir>/config.yml.
"""
import collections, json, os, re, sys, urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "stashnet"))
os.environ.setdefault("FACE_ML_URL", "http://immich-ml:3003")
import people
import search
import stashnet as sn

STASH = os.environ.get("STASH_URL", "http://localhost:9999")
TOP = 20
TEST_SHARE = 0.25
NEAR = 0.95  # a test item this close to a training item is a copy of it
BIG_FOLDER = 500  # images in a bigger folder are split one by one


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
    return float((np.cumsum(hit) / np.arange(1, len(hit) + 1))[hit > 0].mean()) if hit.any() else float("nan")


def probe(np, X, Y, l2=1e-3, steps=400, rate=2.0):
    """A logistic regression per column of Y on rows of X, classes weighted equally. Its weights are a query."""
    W = np.zeros((X.shape[1], Y.shape[1]), np.float32)
    b = np.zeros(Y.shape[1], np.float32)
    weight = np.where(Y > 0, 0.5 / Y.mean(0), 0.5 / (1 - Y.mean(0)))
    for _ in range(steps):
        grad = (1 / (1 + np.exp(-(X @ W + b))) - Y) * weight / len(X)
        W -= rate * (X.T @ grad + l2 * W)
        b -= rate * grad.sum(0)
    return W


def main(config_dir, n_tags=20, seed=0):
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
    kinds = np.array([k.split(":")[0] for k in keys])
    tags = [t for t, _ in collections.Counter(t for k in keys for t in known[k][0]).most_common(n_tags)]
    Y = np.array([[t in known[k][0] for t in tags] for k in keys], np.float32)

    size = collections.Counter(known[k][1] for k in keys)
    unit = [known[k][1] if size[known[k][1]] <= BIG_FOLDER else k for k in keys]
    rng = np.random.default_rng(seed)
    test_units = {u for u in sorted(set(unit)) if rng.random() < TEST_SHARE}
    test = np.array([u in test_units for u in unit])
    train, held = np.flatnonzero(~test), np.flatnonzero(test)
    copy = np.concatenate([(M[held[i:i + 2048]] @ M[train].T).max(1) >= NEAR for i in range(0, len(held), 2048)])
    held = held[~copy]
    print(f"{len(keys)} tagged items {dict(collections.Counter(kinds.tolist()))}, {len(F)} frames; train "
          f"{len(train)}, test {len(held)} ({copy.sum()} copies of training items left out)\n")

    text = np.stack([sn.ml_text_vector(t) for t in tags]).T.astype(np.float32)
    mean_pos = (Y[train].T @ M[train]) / Y[train].sum(0)[:, None]
    unit_cols = lambda A: (A / np.linalg.norm(A, axis=1, keepdims=True)).T
    proto, contrast = unit_cols(mean_pos), unit_cols(mean_pos - M[train].mean(0))
    W = probe(np, M[train], Y[train])

    def mix(a, b, w):  # each scaled to the spread of its scores on training items
        return w * a / (M[train] @ a).std(0) + (1 - w) * b / (M[train] @ b).std(0)

    methods = {"text": text, "proto": proto, "contrast": contrast, "text+contrast": mix(text, contrast, 0.5),
               "probe": W, "text+probe": mix(text, W, 0.3)}
    scores = {n: np.maximum.reduceat(F @ q, starts, axis=0)[held] for n, q in methods.items()}  # best frame
    truth = Y[held]

    print(f"{'tag':22} {'test':>5}  " + " ".join(f"{n:>13}" for n in methods) + "   (AP and P@20 each)")
    rows = []
    for j, tag in enumerate(tags):
        row = {n: (average_precision(np, s[:, j], truth[:, j]), truth[np.argsort(-s[:, j])[:TOP], j].mean())
               for n, s in scores.items()}
        rows.append(row)
        print(f"{tag[:22]:22} {int(truth[:, j].sum()):5}  " + " ".join(f"{a:6.3f} {p:5.2f} " for a, p in row.values()))
    print(f"{'mean':22} {'':5}  " + " ".join(
        f"{np.nanmean([r[n][0] for r in rows]):6.3f} {np.nanmean([r[n][1] for r in rows]):5.2f} " for n in methods))
    print(f"{'random':22} {'':5}  {truth.mean():6.3f}\n")
    for kind in search.TYPES:
        sel = kinds[held] == kind
        cols = [j for j in range(len(tags)) if truth[sel, j].sum() >= 5]
        if sel.sum() >= 50 and cols:
            print(f"{kind}s only ({sel.sum()}, {len(cols)} tags): " + "  ".join(
                f"{n} {np.nanmean([average_precision(np, s[sel, j], truth[sel, j]) for j in cols]):.3f}"
                for n, s in scores.items()))


if __name__ == "__main__":
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    main(sys.argv[1], *(int(a) for a in sys.argv[2:4]))
