"""Face learning from Stash's own previews instead of the video files: who's on screen, the way identify asks, after
learning faces from each source (needs Stash, the ML server, numpy, ffmpeg).

Faces are learned twice with the same code, for one "Face learning" choice (one or all):

  original  as now: cover and marker screenshots, then frames decoded from the scene's video file; clips from their
            file, still images from the file
  preview   only what Stash generated: cover and marker screenshots, then frames from the scene's preview video
            (640x360, 12 short parts across the scene); clips from their preview, still images from their thumbnail

Held-out scenes are left out of both, then read as identify reads them (8 frames from the video file, a moment
counting double) and answered from each gallery. Right = one of the scene's performers; wrong = someone else; none =
no suggestion reaches the threshold.

Run: python tests/eval_sources.py [one|all] [scenes] ; env as tests/eval_clip.py, plus CACHE (where downloaded
previews are kept), SOURCES ("preview original"), SWEEP (thresholds to report, 8 frames and 1, e.g. 0.25,0.35).
"""
import json, os, random, re, shutil, subprocess, sys, tempfile, time, urllib.request
from concurrent.futures import ThreadPoolExecutor
import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "stashnet"))
import people
import stashnet as sn
sn.np = np

MODE = sys.argv[1] if len(sys.argv) > 1 else "one"
N = int(sys.argv[2]) if len(sys.argv) > 2 else 395
STASH = os.environ.get("STASH_URL", "http://localhost:9999")
sn.ML_URL = os.environ.get("FACE_ML_URL", "http://127.0.0.1:3003")
DATA = os.path.expanduser(os.environ.get("FACE_DB", "~/Services/containers/data/stash/stashnet"))
CONFIG = os.path.expanduser(os.environ.get("STASH_CONFIG", "~/Services/containers/data/stash/config.yml"))
CACHE = os.path.expanduser(os.environ.get("CACHE", tempfile.gettempdir() + "/stashnet-previews"))
PATH_MAP = [pair.split("=", 1) for pair in os.environ.get(
    "PATH_MAP", f"/data={os.path.expanduser('~/Services/containers/data/stashfiles')}").split(";") if "=" in pair]
KEY = (re.search(r"^api_key:\s*(\S+)", open(CONFIG).read(), re.M) or [None, ""])[1]
LINKED = ("https://stashdb.org/graphql", "https://fansdb.cc/graphql")
HAS = "performer_count: {value: 0, modifier: GREATER_THAN}"
os.makedirs(CACHE, exist_ok=True)


def local_path(path):
    for theirs, ours in PATH_MAP:
        if path.startswith(theirs + "/"):
            return ours + path[len(theirs):]
    return path


class Stash(sn.Stash):
    def __init__(self, conn):
        super().__init__(conn)
        self.headers = {"ApiKey": KEY}


stash = Stash({})
performers = stash.performers()
linked = {p["id"] for p in performers if any(s["endpoint"] in LINKED for s in p["stash_ids"])}
pictured = {p["id"] for p in performers if p.get("image_path") and "default=true" not in p["image_path"]}
scenes = stash.query(f"{{ findScenes(filter: {{per_page: -1}}, scene_filter: {{{HAS}}}) {{ scenes {{ id "
                     "performers { id } paths { screenshot preview } scene_markers { screenshot } "
                     "files { path duration } } } }")["findScenes"]["scenes"]
images = stash.query(f"{{ findImages(filter: {{per_page: -1}}, image_filter: {{{HAS}}}) {{ images {{ id "
                     "performers { id } paths { thumbnail preview } visual_files { ... on ImageFile { path } "
                     "... on VideoFile { path duration } } } } }")["findImages"]["images"]
scenes = [s for s in scenes if s["files"] and s["files"][0].get("duration")]
random.seed(1)
random.shuffle(scenes)
held = scenes[:N]  # every kind of scene: GROUP splits them by what else the performers can be found from


def group(scene):
    """What a scene's performers can be found from besides faces learned from your library."""
    ids = {p["id"] for p in scene["performers"]}
    return "on StashDB/FansDB" if ids & linked else "profile picture only" if ids & pictured else "library only"
held_ids = {s["id"] for s in held}


def cached(url, name):
    """A generated file from Stash, kept on disk: (path, duration) or (None, None) when Stash has none."""
    path = os.path.join(CACHE, name)
    if not os.path.exists(path):
        try:
            data = stash.get(url)
        except Exception:
            return None, None
        if not data:
            return None, None
        open(path, "wb").write(data)
    out = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", path],
                         capture_output=True, text=True)
    try:
        return path, float(out.stdout.strip())
    except ValueError:
        return path, None


def scene_items(source):
    items = []
    for s in scenes:
        if s["id"] in held_ids:
            continue
        f = s["files"][0]
        frames = sn.scene_frames(s, f)
        stored = [fr for fr in frames if fr[1] is None]
        decoded = len(frames) - len(stored)
        if source == "original":
            frames = stored + [(local_path(p), t) for p, t in frames[len(stored):]]
        elif decoded:
            path, length = cached(s["paths"]["preview"], f"scene-{s['id']}.mp4") if s["paths"].get("preview") \
                else (None, None)
            if path and length:
                times = sn.spread(sn.MINE_FRAMES, decoded)
                frames = stored + [(path, round(length * frac, 2)) for frac in times]
            else:
                frames = stored  # no preview: only Stash's pictures
        if frames:
            items.append((f"scene:{s['id']}", [p["id"] for p in s["performers"]], frames))
    return items


def image_items(source):
    items = []
    for i in images:
        f = (i.get("visual_files") or [None])[0]
        if not f or not f.get("path"):
            continue
        if source == "original":
            frames = [(local_path(f["path"]), round(f["duration"] * frac, 1)) for frac in sn.MINE_FRAMES] \
                if f.get("duration") else [(local_path(f["path"]), None)]
        elif f.get("duration"):
            path, length = cached(i["paths"]["preview"], f"image-{i['id']}.webm") if i["paths"].get("preview") \
                else (None, None)
            frames = [(path, round(length * frac, 2)) for frac in sn.MINE_FRAMES] if path and length else []
        else:
            frames = [(i["paths"]["thumbnail"], None)]
        if frames:
            items.append((f"image:{i['id']}", [p["id"] for p in i["performers"]], frames))
    return items


def learn(source):
    """A data folder with faces learned from `source`, next to the real external databases."""
    root = tempfile.mkdtemp()
    d = os.path.join(root, sn.DATA_DIR)
    os.makedirs(d)
    if not os.environ.get("NO_EXTERNAL"):  # NO_EXTERNAL=1: your library alone, no StashDB or FansDB
        os.symlink(os.path.join(DATA, "external"), os.path.join(d, "external"))
    Stash.tagged_items = lambda self, previews=True: scene_items(source) + image_items(source)
    sn.Stash = Stash
    sn.FACE_LEARNING = MODE
    started = time.time()
    result = sn.update_gallery({"Dir": root})
    took = time.time() - started
    manifest = json.load(open(os.path.join(d, "index", "manifest.json")))
    entries = [json.loads(line) for line in open(os.path.join(d, "gallery", "entries.jsonl"))]
    mined = {}
    for e in entries:
        if e.get("face") and e["source"] == "mined":
            mined[e["id"]] = mined.get(e["id"], 0) + 1
    tagged = {pid for _, pids, _ in scene_items(source) + image_items(source) for pid in pids}
    coverage = {"performers in an item": len(tagged), "with a learned face": len(set(mined) & tagged), "faces each (median)": sorted(mined.values())[len(mined) // 2] if mined else 0}
    return root, people.Index(np, d, manifest), result, took, coverage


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


def answer(index, frames, threshold=None):
    current, others = frames[0] or [], [f for f in frames[1:] if f is not None]
    weights = [sn.CURRENT_WEIGHT] + [1.0] * len(others)
    tracks = [t for _, t in sn.face_tracks(current, others)] if current else [[[]] + others]
    best = None
    for track in tracks:
        if threshold is None:
            threshold = sn.MATCH_THRESHOLD_CLIP if sum(1 for f in track if f) >= 3 else sn.MATCH_THRESHOLD
        for score, person in index.top(index.score(track, weights), set(), threshold, 1):
            if best is None or score > best[0]:
                best = (score, person.get("local_id"))
    return best


print(f"reading 8 frames of {len(held)} held-out scenes ...", file=sys.stderr)
with ThreadPoolExecutor(8) as pool:
    read_scenes = [r for r in pool.map(read, held) if any(r[1])]
print(f"{len(read_scenes)} scenes with a face", file=sys.stderr)

def sweep(index):
    """Right and wrong at each threshold in SWEEP, with all 8 frames and with the moment's frame alone."""
    for frames_read in (8, 1):
        for threshold in (float(t) for t in os.environ["SWEEP"].split(",")):
            res = {"right": 0, "wrong": 0, "none": 0}
            for scene, frames in read_scenes:
                use = frames if frames_read == 8 else frames[:1]
                if not any(use):
                    res["none"] += 1
                    continue
                best = answer(index, use, threshold)
                tagged = {p["id"] for p in scene["performers"]}
                res["none" if best is None else "right" if best[1] in tagged else "wrong"] += 1
            print(f"sweep {MODE} {frames_read} frames, threshold {threshold:.2f}: "
                  + ", ".join(f"{k} {100 * v / max(len(read_scenes), 1):.1f}%" for k, v in res.items()), flush=True)


for source in os.environ.get("SOURCES", "preview original").split():  # SOURCES=preview: only that one
    root, index, result, took, coverage = learn(source)
    if os.environ.get("SWEEP"):  # SWEEP=0.25,0.35: right and wrong at those thresholds, 8 frames and 1
        sweep(index)
    res = {"right": 0, "wrong": 0, "none": 0}
    groups = {}
    for scene, frames in read_scenes:
        best = answer(index, frames)
        tagged = {p["id"] for p in scene["performers"]}
        outcome = "none" if best is None else "right" if best[1] in tagged else "wrong"
        res[outcome] += 1
        g = groups.setdefault(group(scene), {"scenes": 0, "right": 0})
        g["scenes"] += 1
        g["right"] += outcome == "right"
    print(f"{MODE} from {source:8s} by group: " + "; ".join(
        f"{k}: {v['right']}/{v['scenes']} right ({100 * v['right'] / v['scenes']:.0f}%)" for k, v in sorted(groups.items())),
        flush=True)
    print(f"{MODE} from {source:8s} ({len(read_scenes)} scenes; learned {result}; {took / 60:.1f} min): "
          + ", ".join(f"{k} {100 * v / max(len(read_scenes), 1):.1f}%" for k, v in res.items())
          + f"; coverage {coverage}", flush=True)
    del index
    shutil.rmtree(root, ignore_errors=True)
