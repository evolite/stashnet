"""Accuracy on your own library, against real pictures (needs Stash, Immich ML and numpy).

Picks tagged scenes and images at random (not ones the rebuild learned from on purpose: any tagged item), sends
the scene cover / image to Immich, and asks who it is, single frame, like clicking ? on a still. Everything the
rebuild learned from that item is left out of the performers' averages first, so an item never recognises itself.
Correct = the top suggestion is one of the item's tagged performers.

Run: python tests/eval.py [items] ; env STASH_URL (http://localhost:9999), STASH_CONFIG (for its api_key),
FACE_ML_URL (http://127.0.0.1:3003), FACE_DB (StashNet data folder).
"""
import json, os, random, re, sys, tempfile, urllib.request, uuid
import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "stashnet"))
import people

N = int(sys.argv[1]) if len(sys.argv) > 1 else 395
STASH = os.environ.get("STASH_URL", "http://localhost:9999")
ML = os.environ.get("FACE_ML_URL", "http://127.0.0.1:3003")
DATA = os.path.expanduser(os.environ.get("FACE_DB", "~/Services/containers/data/stash/stashnet"))
CONFIG = os.path.expanduser(os.environ.get("STASH_CONFIG", "~/Services/containers/data/stash/config.yml"))
KEY = (re.search(r"^api_key:\s*(\S+)", open(CONFIG).read(), re.M) or [None, ""])[1]
THRESHOLD = 0.25

def get(path, data=None):
    req = urllib.request.Request(STASH + path, data=data, headers={"ApiKey": KEY, "Content-Type": "application/json"})
    return urllib.request.urlopen(req, timeout=60).read()

def gql(q):
    return json.loads(get("/graphql", json.dumps({"query": q}).encode()))["data"]

def faces_in(image):
    entries = {"facial-recognition": {"detection": {"modelName": "buffalo_l", "options": {"minScore": 0.7}},
                                      "recognition": {"modelName": "buffalo_l"}}}
    b = uuid.uuid4().hex
    body = (f'--{b}\r\nContent-Disposition: form-data; name="entries"\r\n\r\n{json.dumps(entries)}\r\n--{b}\r\n'
            'Content-Disposition: form-data; name="image"; filename="i.jpg"\r\nContent-Type: application/octet-stream\r\n\r\n'
            ).encode() + image + f"\r\n--{b}--\r\n".encode()
    req = urllib.request.Request(ML + "/predict", data=body, headers={"Content-Type": f"multipart/form-data; boundary={b}"})
    out = []
    for f in json.loads(urllib.request.urlopen(req, timeout=120).read()).get("facial-recognition") or []:
        e = np.asarray(json.loads(f["embedding"]) if isinstance(f["embedding"], str) else f["embedding"], np.float32)
        out.append(e / np.linalg.norm(e))
    return out

G = os.path.join(DATA, "gallery")
meta = json.load(open(os.path.join(G, "manifest.json")))
vec = np.fromfile(os.path.join(G, "vectors.f16"), "<f2").astype(np.float32).reshape(-1, meta["dim"])
entries = [json.loads(line) for line in open(os.path.join(G, "entries.jsonl"))]
gallery, learned_from = {}, {}
for r, v in zip([r for r in entries if r["face"]], vec):
    gallery.setdefault(r["id"], []).append(v)
    if r["source"] == "mined":
        learned_from.setdefault((r["id"], r["url"]), []).append(v)
performers = gql("{ findPerformers(filter: {per_page: -1}) { performers { id name alias_list disambiguation "
                 "stash_ids { endpoint stash_id } } } }")["findPerformers"]["performers"]
has = "performer_count: {value: 0, modifier: GREATER_THAN}"
scenes = gql(f"{{ findScenes(filter: {{per_page: -1}}, scene_filter: {{{has}}}) {{ scenes {{ id performers {{ id }} }} }} }}")["findScenes"]["scenes"]
images = gql(f"{{ findImages(filter: {{per_page: -1}}, image_filter: {{{has}}}) {{ images {{ id performers {{ id }} }} }} }}")["findImages"]["images"]
items = [("scene", s["id"], [p["id"] for p in s["performers"]]) for s in scenes] + \
        [("image", i["id"], [p["id"] for p in i["performers"]]) for i in images]
items = [it for it in items if any(p in gallery for p in it[2])]
random.seed(1)
random.shuffle(items)

print(f"reading up to {N} items ...", file=sys.stderr)
tests = []
for kind, iid, tagged in items:
    if len(tests) >= N:
        break
    try:
        img = get(f"/{kind}/{iid}/screenshot" if kind == "scene" else f"/image/{iid}/thumbnail")
        found = faces_in(img)
    except Exception:
        continue
    if found:
        tests.append((f"{kind}:{iid}", tagged, found))

def build(with_sites):
    d = tempfile.mkdtemp()
    os.symlink(G, os.path.join(d, "gallery"))
    if with_sites:
        os.symlink(os.path.join(DATA, "external"), os.path.join(d, "external"))
    totals = {}
    m = people.build(np, d, meta["model"], THRESHOLD, performers, totals)
    return people.Index(np, d, m), totals

for label, with_sites in (("your performers only", False), ("one database", True)):
    idx, totals = build(with_sites)
    C = np.array(idx.centroids)
    row_of = {v: k for k, v in idx.local.items()}
    res = {"right": 0, "in top 3": 0, "wrong": 0, "none": 0, "wrong is someone new": 0}
    for key, tagged, found in tests:
        F = np.asarray(found)
        s = (C @ F.T).max(axis=1)
        for pid in tagged:  # leave out what was learned from this item
            row, removed = row_of.get(pid), learned_from.get((pid, key))
            if row is not None and removed:
                rest = totals[row][0] - np.sum(removed, axis=0)
                n = np.linalg.norm(rest)
                s[row] = float((F @ (rest / n)).max()) if n else -1
        order = np.argsort(-s)[:3]
        right = {row_of.get(p) for p in tagged} - {None}
        if s[order[0]] < THRESHOLD:
            res["none"] += 1
            continue
        res["right"] += order[0] in right
        res["in top 3"] += bool(right & set(order.tolist()))
        if order[0] not in right:
            res["wrong"] += 1
            res["wrong is someone new"] += order[0] not in idx.local
    print(f"{label} ({idx.manifest['people']} people, {len(tests)} items): "
          + ", ".join(f"{k} {100 * v / len(tests):.1f}%" for k, v in res.items()))
