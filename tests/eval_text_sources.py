"""Text reading from Stash's own scene previews instead of the video files: does the text still name the studio?
(needs Stash, the ML server, numpy, ffmpeg).

60 scenes with a known studio (at most 2 per studio, as in issue #29), read the way Update search index reads them:
5 frames averaged into one picture; when that names no studio, each frame on its own too.

  file     the frames from the scene's video file, as now
  preview  the same shares of the scene's preview video (640x360, 12 short parts across the scene)

Right = the studio named is the scene's studio or its parent; wrong = another studio; none = no studio named.

Run: python tests/eval_text_sources.py [scenes] ; env as tests/eval_sources.py.
"""
import os, random, re, subprocess, sys, tempfile
from concurrent.futures import ThreadPoolExecutor
import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "stashnet"))
import stashnet as sn
import text
sn.np = np

N = int(sys.argv[1]) if len(sys.argv) > 1 else 60
sn.ML_URL = os.environ.get("FACE_ML_URL", "http://127.0.0.1:3003")
CONFIG = os.path.expanduser(os.environ.get("STASH_CONFIG", "~/Services/containers/data/stash/config.yml"))
CACHE = os.path.expanduser(os.environ.get("CACHE", tempfile.gettempdir() + "/stashnet-previews"))
PATH_MAP = [pair.split("=", 1) for pair in os.environ.get(
    "PATH_MAP", f"/data={os.path.expanduser('~/Services/containers/data/stashfiles')}").split(";") if "=" in pair]
KEY = (re.search(r"^api_key:\s*(\S+)", open(CONFIG).read(), re.M) or [None, ""])[1]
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
studios = {str(s["id"]): s for s in stash.studios()}
keys, host_ids = text.studio_keys(studios.values(), text.host_set())
sizes = {sid: (s.get("scene_count") or 0) + (s.get("image_count") or 0) for sid, s in studios.items()}
scenes = stash.query("{ findScenes(filter: {per_page: -1}, scene_filter: {studios: {value: [], modifier: NOT_NULL}}) "
                     "{ scenes { id studio { id parent_studio { id } } paths { preview } files { path duration } } } }"
                     )["findScenes"]["scenes"]
scenes = [s for s in scenes if s["files"] and s["files"][0].get("duration") and s["paths"].get("preview")
          and s["studio"] and str(s["studio"]["id"]) not in host_ids]
random.seed(29)
random.shuffle(scenes)
per_studio, picked = {}, []
for s in scenes:
    sid = str(s["studio"]["id"])
    if per_studio.get(sid, 0) < 2:
        per_studio[sid] = per_studio.get(sid, 0) + 1
        picked.append(s)
    if len(picked) == N:
        break


def preview_file(scene):
    """The scene's preview on disk and its length."""
    path = os.path.join(CACHE, f"scene-{scene['id']}.mp4")
    if not os.path.exists(path):
        open(path, "wb").write(stash.get(scene["paths"]["preview"]))
    out = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", path],
                         capture_output=True, text=True)
    return path, float(out.stdout.strip())


def studio_named(frames):
    """(studio id or None, "mean" or "single"), as read_item_text reads them."""
    texts = sn.ml_text(sn.mean_png(frames))
    found = text.watermarks(texts, keys, sizes)
    how = "mean"
    if not found:
        for frame in frames:
            texts += sn.ml_text(sn.png(frame))
        found = text.watermarks(list(dict.fromkeys(texts)), keys, sizes)
        how = "single"
    return (found[0][0] if found else None), how


def read(scene):
    f = scene["files"][0]
    truth = {str(scene["studio"]["id"])} | ({str(scene["studio"]["parent_studio"]["id"])}
                                             if scene["studio"].get("parent_studio") else set())
    out = {}
    try:
        out["file"] = studio_named(sn.text_frames(local_path(f["path"]), f["duration"]))
        out["preview"] = studio_named(sn.text_frames(*preview_file(scene)))
    except Exception as e:
        print(f"scene {scene['id']}: {e}", file=sys.stderr)
        return None
    return {k: ("none" if sid is None else "right" if sid in truth else "wrong", how) for k, (sid, how) in out.items()}


with ThreadPoolExecutor(4) as pool:
    results = [r for r in pool.map(read, picked) if r]
print(f"{len(results)} scenes with a studio ({len(per_studio)} studios)")
for source in ("file", "preview"):
    counts = {"right": 0, "wrong": 0, "none": 0}
    single = 0
    for r in results:
        counts[r[source][0]] += 1
        single += r[source][1] == "single"
    print(f"{source:8s}: " + ", ".join(f"{k} {v}" for k, v in counts.items())
          + f" of {len(results)}; read frame by frame in {single}")
both = sum(r["file"][0] == "right" and r["preview"][0] == "right" for r in results)
print(f"right from both: {both}; file only: {sum(r['file'][0] == 'right' and r['preview'][0] != 'right' for r in results)}; "
      f"preview only: {sum(r['preview'][0] == 'right' and r['file'][0] != 'right' for r in results)}")
