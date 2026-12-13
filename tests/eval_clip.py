"""Who's on screen, the way identify asks: 8 frames of a held-out scene, for each "Face learning" setting
(needs Stash, the ML server, numpy, ffmpeg and a face gallery built with "best").

Picks scenes with performers at random and holds them out: whatever the gallery learned from them is left out of
every setting, so a scene never recognises itself. For each, a moment between 20% and 80% of the scene is "on
screen" (it counts double) and 7 more frames come from the 12 s around it, as identify reads them. Each face on
screen is followed through the frames; the suggestion that scores best over all faces is the answer.

  best     profile pictures and everything the gallery learned
  fast     profile pictures and the faces learned from the one item "fast" picks (a scene where they're alone first)
  instant  no gallery: the external databases alone (StashDB and FansDB), linked to your performers by Stash ID or
           name

Right = the answer is one of the scene's performers; wrong = it's someone else; none = no suggestion reaches the
threshold. "linked" counts only scenes with a performer on StashDB or FansDB, the only ones "instant" can name.

Run: python tests/eval_clip.py [scenes] ; env STASH_URL (http://localhost:9999), STASH_CONFIG (for its api_key),
FACE_ML_URL (http://127.0.0.1:3003), FACE_DB (StashNet data folder), PATH_MAP ("/data=/host/data;/x=/y": the
scene file paths as Stash sees them, and where they are here).
"""
import json, os, random, re, shutil, sys, tempfile, urllib.request
from concurrent.futures import ThreadPoolExecutor
import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "stashnet"))
import people
import stashnet as sn
sn.np = np

N = int(sys.argv[1]) if len(sys.argv) > 1 else 395
STASH = os.environ.get("STASH_URL", "http://localhost:9999")
sn.ML_URL = os.environ.get("FACE_ML_URL", "http://127.0.0.1:3003")
DATA = os.path.expanduser(os.environ.get("FACE_DB", "~/Services/containers/data/stash/stashnet"))
CONFIG = os.path.expanduser(os.environ.get("STASH_CONFIG", "~/Services/containers/data/stash/config.yml"))
PATH_MAP = [pair.split("=", 1) for pair in os.environ.get(
    "PATH_MAP", f"/data={os.path.expanduser('~/Services/containers/data/stashfiles')}").split(";") if "=" in pair]
KEY = (re.search(r"^api_key:\s*(\S+)", open(CONFIG).read(), re.M) or [None, ""])[1]
THRESHOLD = sn.MATCH_THRESHOLD
LINKED = ("https://stashdb.org/graphql", "https://fansdb.cc/graphql")


def gql(q):
    req = urllib.request.Request(STASH + "/graphql", data=json.dumps({"query": q}).encode(),
                                 headers={"ApiKey": KEY, "Content-Type": "application/json"})
    return json.loads(urllib.request.urlopen(req, timeout=120).read())["data"]


def local_path(path):
    for theirs, ours in PATH_MAP:
        if path.startswith(theirs + "/"):
            return ours + path[len(theirs):]
    return path


performers = gql("{ findPerformers(filter: {per_page: -1}) { performers { id name alias_list disambiguation gender "
                 "stash_ids { endpoint stash_id } } } }")["findPerformers"]["performers"]
linked = {p["id"] for p in performers if any(s["endpoint"] in LINKED for s in p["stash_ids"])}
has = "performer_count: {value: 0, modifier: GREATER_THAN}"
scenes = gql(f"{{ findScenes(filter: {{per_page: -1}}, scene_filter: {{{has}}}) {{ scenes {{ id performers {{ id }} "
             "files { path duration } } } }")["findScenes"]["scenes"]
scenes = [s for s in scenes if s["files"] and s["files"][0].get("duration")]

G = os.path.join(DATA, "gallery")
meta = json.load(open(os.path.join(G, "manifest.json")))
vectors = np.fromfile(os.path.join(G, "vectors.f16"), "<f2").astype(np.float32).reshape(-1, meta["dim"])
entries = [json.loads(line) for line in open(os.path.join(G, "entries.jsonl"))]
faces = list(zip([e for e in entries if e["face"]], vectors))
random.seed(1)
random.shuffle(scenes)
held = [s for s in scenes if any(p["id"] in {e["id"] for e, _ in faces} | linked for p in s["performers"])][:N]
held_keys = {f"scene:{s['id']}" for s in held}

# what "fast" would pick for each performer among the items left: the order of sn.items_for with FACE_LEARNING "fast"
sn.FACE_LEARNING = "fast"
items = [i for i in sn.Stash.tagged_items(type("S", (), {"query": lambda self, q: gql(q)})())
         if i[0] not in held_keys]
by_performer = {}
for item in items:
    for pid in item[1]:
        by_performer.setdefault(pid, []).append(item)
profiled = {e["id"] for e, _ in faces if e["source"] == "profile"}
one_pick = {pid: (sn.items_for(pid, cands, {pid: [1]} if pid in profiled else {}, set()) or [[None]])[0][0]
            for pid, cands in by_performer.items()}


def keep(setting, e):
    if e["source"] != "mined":
        return True
    if e["url"] in held_keys:
        return False
    return setting == "best" or one_pick.get(e["id"]) == e["url"]


def build(setting):
    """A data folder for one setting: its gallery (instant: no gallery) next to the real external databases."""
    d = tempfile.mkdtemp()
    os.symlink(os.path.join(DATA, "external"), os.path.join(d, "external"))
    if setting != "instant":
        kept = sorted(((e, v) for e, v in faces if keep(setting, e)), key=lambda f: str(f[0]["id"]))
        g = os.path.join(d, "gallery")
        os.makedirs(g)
        rows = []
        for i, (e, _) in enumerate(kept):
            if not rows or rows[-1]["id"] != e["id"]:
                rows.append({"id": e["id"], "name": e["name"], "offset": i, "count": 0})
            rows[-1]["count"] += 1
        np.asarray([v for _, v in kept], "<f2").tofile(os.path.join(g, "vectors.f16"))
        open(os.path.join(g, "centroids.jsonl"), "w").write("".join(json.dumps(r) + "\n" for r in rows))
        json.dump({"format": 1, "model": meta["model"], "dim": meta["dim"], "site": "local", "performers": len(rows),
                   "faces": len(kept), "updated_at": 0}, open(os.path.join(g, "manifest.json"), "w"))
    manifest = people.build(np, d, meta["model"], THRESHOLD, performers)
    learned = sum(1 for e, _ in faces if keep(setting, e)) if setting != "instant" else 0
    return d, people.Index(np, d, manifest), learned


def read(scene):
    f = scene["files"][0]
    rng = random.Random(scene["id"])
    at = f["duration"] * rng.uniform(0.2, 0.8)
    start = min(max(at - sn.CLIP_WINDOW / 2, 0), max(f["duration"] - sn.CLIP_WINDOW, 0))
    end = min(start + sn.CLIP_WINDOW, f["duration"])
    count = sn.CLIP_FRAMES - 1
    times = [at] + [start + (end - start) * (k + 0.5) / count for k in range(count)]
    frames = []
    for t in times:
        try:
            frames.append(sn.ml_faces(sn.extract_frame(local_path(f["path"]), round(t, 1))))
        except Exception:
            frames.append(None)
    return scene, frames


def answer(index, frames):
    """The best suggestion over every face on screen: (score, local id or None), or None."""
    current, others = frames[0] or [], [f for f in frames[1:] if f is not None]
    weights = [sn.CURRENT_WEIGHT] + [1.0] * len(others)
    tracks = [t for _, t in sn.face_tracks(current, others)] if current else [[[]] + others]
    best = None
    for track in tracks:
        threshold = sn.MATCH_THRESHOLD_CLIP if sum(1 for f in track if f) >= 3 else THRESHOLD
        for score, person in index.top(index.score(track, weights), set(), threshold, 1):
            if best is None or score > best[0]:
                best = (score, person.get("local_id"))
    return best


print(f"reading 8 frames of {len(held)} scenes ...", file=sys.stderr)
with ThreadPoolExecutor(8) as pool:
    read_scenes = [r for r in pool.map(read, held) if any(r[1])]
print(f"{len(read_scenes)} scenes with a face", file=sys.stderr)

for setting in ("best", "fast", "instant"):
    d, index, learned = build(setting)
    for label, subset in (("all scenes", read_scenes),
                          ("linked", [r for r in read_scenes if any(p["id"] in linked for p in r[0]["performers"])])):
        res = {"right": 0, "wrong": 0, "none": 0}
        for scene, frames in subset:
            best = answer(index, frames)
            tagged = {p["id"] for p in scene["performers"]}
            res["none" if best is None else "right" if best[1] in tagged else "wrong"] += 1
        print(f"{setting:7s} {label:10s} ({len(subset)} scenes, {learned} faces learned, "
              f"{index.manifest['people']} people): "
              + ", ".join(f"{k} {100 * v / max(len(subset), 1):.1f}%" for k, v in res.items()))
    del index
    shutil.rmtree(d, ignore_errors=True)
