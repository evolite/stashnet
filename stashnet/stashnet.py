"""StashNet: performer face recognition for Stash (raw-interface plugin; numpy is pip-installed on first run).

Face detection and embeddings come from an Immich machine-learning container (CUDA / ROCm / OpenVINO / CPU),
reached at the "mlUrl" plugin setting (or FACE_ML_URL). This script keeps a gallery of face embeddings per performer
(<data>/gallery/, in the same format as an external database) and matches faces against it.

The gallery is built in two phases (task "Update face gallery", incremental):
  1. profile pictures and the faces/ drop folder
  2. mining: frames from scenes and images the performer is tagged in. A face is only learned when it matches the
     performer's existing faces and nobody else better (see accept_faces), so untagged co-stars are never learned.

Modes (args.mode):
  identify  {image?: base64 jpeg, item?: {type: scene|image, id, start?, end?, at?} or a Stash link
            (".../scenes/123?t=312"), exclude_ids, top_k}; needs image, item or both
            -> {problem, frames, faces: [{box, matches: [{id, name, score}]}]} (one entry: scores span all frames;
            box is [] without an image)
  refresh   updates the face gallery
  (hook)    args.hookContext from Stash: with the autoUpdateHours setting, any edit queues "Update face gallery"
            when the last update is that old (health does too)
  health    -> {problem, ml_url, performers, faces, built_at, external: [{site, performers}], people, version,
            search: {model, items, built_at, marker, image, scene}, auto_update: {hours, next_at}}
  index     builds the visual search index (search.py): a CLIP vector per marker screenshot, image thumbnail and
            tile of each scene's scrubber sprite (decoded frames for a scene without one)
  search    {text, types?: [marker|image|scene], limit?} -> {problem, results: [{type, id, score, at?}]}, best
            first; `at` is the second of the scene's best-matching frame
  similar   {item: {type: marker|image|scene, id, at?} or a Stash link, types?, limit?} -> like search
  for_you   {limit?, seed?} -> {problem, terms: [{term, score}]}: words to search for, best first, picked by what
            sets a random pick of your rated and O-counted scenes and images apart from the library as a whole
  duplicates      -> {groups: [{keep, others}]}: clips in the library more than once, best copy first
  tag_duplicates  (task) adds the "low quality duplicate" tag to every copy in `duplicates` but the best one;
                  the only mode that changes the library, and it only adds a tag

problem is null when everything works, else the first broken link: "ml_unreachable", "gallery_empty" or
"needs_numpy" (numpy couldn't be installed); search, similar and for_you say "index_empty" before the first index
build; for_you says "nothing_liked" when no rated or O-counted scene or image is in the index yet.
Matching runs against one database of people (see people.py): your performers plus everyone in the
external databases (external/), each person once. A match is {id, name, score, local, stash_ids, image_url,
disambiguation}; local is false for people not in this Stash yet (id is then "person:<site>:<stash id>").
"""

import base64
import hashlib
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
import zipfile
from concurrent.futures import ThreadPoolExecutor

try:
    import fcntl
except ImportError:  # Windows: hooks of a bulk edit may then queue an update twice
    fcntl = None

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import people  # noqa: E402  (sibling module: the unified people index)
import search  # noqa: E402  (sibling module: the visual search index)

np = None  # numpy, set by main() (people.ensure_numpy)
PLUGIN_ID = "stashnet"
VERSION = "0.9.1"
# What callers can rely on, reported by health. Add a name for each new mode, argument or result field; never reuse
# or drop one (docs/developers/plugin-api.md, "Capabilities").
CAPABILITIES = ["identify", "search", "similar", "similar.image", "index", "duplicates", "tag_duplicates", "refresh",
                "for_you"]
DATA_DIR = "stashnet"
MANIFEST = people.MANIFEST
IMAGE_KEY = "image:"
ONE_FRAME = ("-frames:v", "1")
LIST_SPLIT = re.compile(r"[\s,]+")


def env(name, default, kind=float):
    return kind(os.environ.get(name, default))


ML_URL = os.environ.get("FACE_ML_URL", "http://immich-ml:3003").rstrip("/")
LEARN_FROM_SCENES = True
MODEL = "buffalo_l"  # every database (yours and the external sources) is built with it; not a setting
# Visual search. SigLIP ViT-B-16 at 384 px: SigLIP2 and the SO400M models have text encoders of 1.1 GB and more,
# which Immich ML couldn't prepare for an AMD GPU next to the face models in 32 GB of RAM.
CLIP_MODEL = "ViT-B-16-SigLIP-384__webli"
SCENE_FRAME_EVERY = env("SEARCH_SCENE_FRAME_EVERY", "60")  # seconds of video per indexed frame
SCENE_FRAMES = (3, env("SEARCH_SCENE_FRAMES_MAX", "12", int))  # fewest and most frames per scene without a sprite
# A scene is read from Stash's scrubber sprite: 81 tiles of 160 px, one every duration/81 seconds. Measured on one
# scene, each tile's vector is closest to the full 1280 px frame of its moment (0.83-0.87, against at most 0.82 for
# the scene's other frames), so tiles keep what is shown while covering the whole scene, without decoding video.
# Bump when the way scenes are read changes: they are read again.
SCENE_RULES = 2
MIN_FACE_SCORE = env("FACE_MIN_SCORE", "0.7")
# Matching compares faces with each performer's average face. Measured on 395 held-out tagged items: a single
# frame at 0.40 names the right performer 67% of the time (wrong one 5%); averaging CLIP_FRAMES frames of a clip
# at 0.35 gets 73% (wrong one 3.5%), and suggests someone for 5% of faces of performers who aren't in Stash.
# The default 0.25 favours finding the performer, since a person picks from the list: 83% with 8 frames (79% with
# one), but a wrong performer tops the list 8% of the time (14%), and a performer who isn't in Stash gets
# suggestions 34% of the time (71%).
MATCH_THRESHOLD = env("FACE_MATCH_THRESHOLD", "0.25")
MATCH_THRESHOLD_CLIP = env("FACE_MATCH_THRESHOLD_CLIP", "0.25")
CLIP_FRAMES = env("FACE_CLIP_FRAMES", "8", int)
MINE_SCENES = env("FACE_MINE_SCENES", "8", int)
MINE_IMAGES = env("FACE_MINE_IMAGES", "12", int)
MINE_FRAMES = (0.15, 0.38, 0.62, 0.85)[: env("FACE_MINE_FRAMES", "4", int)]
MAX_PER_PERFORMER = env("FACE_MAX_PER_PERFORMER", "16", int)
WORKERS = env("FACE_WORKERS", "3", int)  # face gallery update only
AUTO_UPDATE_HOURS = env("FACE_AUTO_UPDATE_HOURS", "0")  # 0: off
FACE_TASK = "Update face gallery"
AUTO_STALE = 12 * 3600  # an update started this long ago without finishing is taken as dead
# A suggestion fetches all its clip frames at once: ffmpeg decodes on the CPU (16 cores here), Immich runs on the
# GPU, so 7 frames take one round instead of three (4K: 1.3 s -> 0.6 s).
# the frame on screen was picked by the user, so it counts this many times; the other frames come from the
# CLIP_WINDOW seconds around it when its time is known
CURRENT_WEIGHT = env("FACE_CURRENT_WEIGHT", "2", float)
TRACK_SIMILARITY = env("FACE_TRACK_SIMILARITY", "0.4", float)  # how alike a face in another frame must be to count as the same person
CLIP_WINDOW = env("FACE_CLIP_WINDOW", "12", float)
IDENTIFY_WORKERS = env("FACE_IDENTIFY_WORKERS", str(max(1, CLIP_FRAMES - 1)), int)
# Tagging already confirms who is in an item, so a face only has to resemble the tagged performer: different
# people score >= 0.25 against each other in under 0.1% of pairs (buffalo_l). It's still rejected when it
# resembles another tagged performer, or an untagged known performer clearly better (UNTAGGED_GUARD).
ACCEPT_SOLO = env("FACE_ACCEPT_SOLO", "0.25")
ACCEPT_MULTI = env("FACE_ACCEPT_MULTI", "0.30")
MULTI_MARGIN = 0.05
UNTAGGED_GUARD = 0.35
DUPLICATE = 0.92
BOOTSTRAP_FRAMES = 3
BOOTSTRAP_AGREE = 0.40
PROFILE_MIN_SCORE = 0.5
PROFILE_UPSCALE_BELOW = 480
# Bump when the learning rules change: items examined under older rules are examined again.
RULES = 2
LEARN_MIN_HEIGHT = env("FACE_LEARN_MIN_HEIGHT", "90")
LEARN_MIN_SCORE = env("FACE_LEARN_MIN_SCORE", "0.8")


def learnable(box):
    """Only sharp, reasonably large faces are learned; small or doubtful ones give noisy embeddings."""
    return box[3] - box[1] >= LEARN_MIN_HEIGHT and box[5] >= LEARN_MIN_SCORE


def log(level, msg):
    print(f"\x01{level}\x02{msg}", file=sys.stderr, flush=True)


def unit(v):
    n = float(np.linalg.norm(v))
    return v / n if n else v


DATABASE_URLS = [u for u in LIST_SPLIT.split(os.environ.get("FACE_DATABASE_URLS", "")) if u]


def configure(stash):
    """Plugin settings (Stash → Settings → Plugins → StashNet) override the FACE_* environment variables."""
    global ML_URL, MATCH_THRESHOLD, MATCH_THRESHOLD_CLIP, WORKERS, LEARN_FROM_SCENES, DATABASE_URLS, SUBSCRIBED, \
        AUTO_UPDATE_HOURS, DUPLICATE_TAG
    try:
        settings = (stash.query(f'{{ configuration {{ plugins(include: ["{PLUGIN_ID}"]) }} }}')
                    ["configuration"]["plugins"] or {}).get(PLUGIN_ID) or {}
    except Exception as e:
        log("w", f"couldn't read plugin settings, using environment: {e}")
        return
    if str(settings.get("mlUrl") or "").strip():
        ML_URL = str(settings["mlUrl"]).strip().rstrip("/")
    if settings.get("matchThreshold"):
        MATCH_THRESHOLD = MATCH_THRESHOLD_CLIP = float(settings["matchThreshold"])
    if settings.get("workers"):
        WORKERS = max(1, int(settings["workers"]))
    if str(settings.get("duplicateTag") or "").strip():
        DUPLICATE_TAG = str(settings["duplicateTag"]).strip()
    if settings.get("autoUpdateHours"):
        AUTO_UPDATE_HOURS = max(0.0, float(settings["autoUpdateHours"]))
    if settings.get("skipSceneLearning") is True:
        LEARN_FROM_SCENES = False
    if str(settings.get("databaseUrls") or "").strip():
        DATABASE_URLS = [u for u in LIST_SPLIT.split(str(settings["databaseUrls"])) if u]
    if any(setting in settings for setting in SOURCES.values()):
        SUBSCRIBED = [site for site, setting in SOURCES.items() if settings.get(setting) is True]


def data_dir(conn):
    """<stash config>/stashnet."""
    return os.path.join(conn.get("Dir") or ".", DATA_DIR)


class Stash:
    def __init__(self, conn):
        self.base = f"{conn.get('Scheme', 'http')}://localhost:{conn.get('Port', 9999)}"
        cookie = conn.get("SessionCookie") or {}
        self.headers = {"Cookie": f"{cookie['Name']}={cookie['Value']}"} if cookie.get("Name") else {}

    def get(self, url):
        with urllib.request.urlopen(urllib.request.Request(url, headers=self.headers), timeout=30) as resp:
            return resp.read()

    def query(self, query, variables=None):
        req = urllib.request.Request(
            f"{self.base}/graphql",
            data=json.dumps({"query": query, "variables": variables or {}}).encode(),
            headers={**self.headers, "Content-Type": "application/json"},
        )
        with urllib.request.urlopen(req, timeout=300) as resp:
            body = json.load(resp)
        if body.get("errors"):
            raise RuntimeError(body["errors"][0].get("message", "graphql error"))
        return body["data"]

    def performers(self):
        return self.query("{ findPerformers(filter: {per_page: -1}) { performers { id name disambiguation "
                          "alias_list image_path stash_ids { endpoint stash_id } } } }")[
            "findPerformers"
        ]["performers"]

    def tagged_items(self):
        """Scenes and images with at least one performer: [(item key, [performer ids], [(path, seconds|None)])]."""
        has_performers = "performer_count: {value: 0, modifier: GREATER_THAN}"
        scenes = self.query(
            f"{{ findScenes(filter: {{per_page: -1}}, scene_filter: {{{has_performers}}}) "
            "{ scenes { id performers { id } paths { screenshot } scene_markers { screenshot } files { path duration } } } }"
        )["findScenes"]["scenes"]
        images = self.query(
            f"{{ findImages(filter: {{per_page: -1}}, image_filter: {{{has_performers}}}) "
            "{ images { id performers { id } visual_files { ... on ImageFile { path } "
            "... on VideoFile { path duration } } } } }"
        )["findImages"]["images"]
        items = []
        for s in scenes:
            f = (s.get("files") or [None])[0]
            if f and f.get("duration"):
                frames = scene_frames(s, f)
                items.append((f"scene:{s['id']}", [p["id"] for p in s["performers"]], frames))
        for i in images:
            f = (i.get("visual_files") or [None])[0]
            if f and f.get("path"):
                if f.get("duration"):
                    frames = [(f["path"], round(f["duration"] * frac, 1)) for frac in MINE_FRAMES]
                else:
                    frames = [(f["path"], None)]
                items.append((f"image:{i['id']}", [p["id"] for p in i["performers"]], frames))
        return items

    def search_sources(self):
        """What the search index reads, per item: {"marker:1" / "image:2" / "scene:3": (src, how)}; src changes
        when what the item shows does. how is ("url", url) for a marker screenshot or image thumbnail, ("frame",
        path, seconds) for a picture to decode, or for a scene ("sprite", sprite url, vtt url, path, duration):
        the tiles of Stash's scrubber sprite, or decoded frames when the scene has no sprite."""
        return {**self.marker_sources(), **self.image_sources(), **self.scene_sources()}

    def marker_sources(self):
        markers = self.query("{ findSceneMarkers(filter: {per_page: -1}) { scene_markers { id screenshot } } }")
        return {f"marker:{m['id']}": (m["screenshot"], ("url", m["screenshot"]))
                for m in markers["findSceneMarkers"]["scene_markers"] if m.get("screenshot")}

    def image_sources(self):
        images = self.query("{ findImages(filter: {per_page: -1}) { images { id paths { thumbnail } "
                            "visual_files { ... on ImageFile { path } ... on VideoFile { path duration } } } } }")
        out = {}
        for i in images["findImages"]["images"]:
            thumb = (i.get("paths") or {}).get("thumbnail")
            f = (i.get("visual_files") or [None])[0] or {}
            if thumb:
                out[f"{IMAGE_KEY}{i['id']}"] = (thumb, ("url", thumb))
            elif f.get("path"):
                seconds = round(f["duration"] / 2, 1) if f.get("duration") else None
                out[f"{IMAGE_KEY}{i['id']}"] = (f"{f['path']}@{seconds}", ("frame", f["path"], seconds))
        return out

    def scene_sources(self):
        scenes = self.query("{ findScenes(filter: {per_page: -1}) { scenes { id paths { sprite vtt } "
                            "files { path duration size } } } }")
        out = {}
        for s in scenes["findScenes"]["scenes"]:
            f = (s.get("files") or [None])[0]
            if f and f.get("path") and f.get("duration"):
                paths = s.get("paths") or {}
                out[f"scene:{s['id']}"] = (f"{f['path']}#{f.get('size')}#{SCENE_RULES}",
                                           ("sprite", paths.get("sprite"), paths.get("vtt"), f["path"], f["duration"]))
        return out


def spread(values, count):
    """Up to `count` items evenly spread over `values`."""
    if len(values) <= count:
        return list(values)
    return [values[round(i * (len(values) - 1) / max(count - 1, 1))] for i in range(count)]


def scene_frames(scene, file):
    """Frames to read from a scene: Stash's own full-size images first (cover, marker screenshots: no decoding),
    then keyframes from the video only for what's still missing to reach len(MINE_FRAMES)."""
    cover = (scene.get("paths") or {}).get("screenshot")
    markers = [m["screenshot"] for m in scene.get("scene_markers") or [] if m.get("screenshot")]
    stored = ([cover] if cover else []) + spread(markers, len(MINE_FRAMES))
    missing = max(len(MINE_FRAMES) + 1 - len(stored), 0)
    decoded = [(file["path"], round(file["duration"] * frac, 1)) for frac in spread(MINE_FRAMES, missing)]
    return [(url, None) for url in stored] + decoded


def vtt_cues(text):
    """Cues of Stash's scrubber .vtt: [(start s, end s, x, y, w, h)], each the place of a tile in the sprite."""
    def seconds(stamp):
        parts = [float(p) for p in stamp.strip().replace(",", ".").split(":")]
        return sum(p * 60 ** i for i, p in enumerate(reversed(parts)))
    cues = []
    for m in re.finditer(r"([\d:.,]+)\s*-->\s*([\d:.,]+)\s*\n[^\n#]*#xywh=(\d+),(\d+),(\d+),(\d+)", text):
        cues.append((seconds(m.group(1)), seconds(m.group(2)), *map(int, m.groups()[2:])))
    return cues


def sprite_tiles(sprite, cues):
    """The sprite cut into its tiles: [(seconds in the middle of the tile's cue, jpeg)], in time order. One ffmpeg
    run (untile) for all of them; tiles without a cue (the empty end of the grid) are skipped."""
    w, h = cues[0][4], cues[0][5]
    cols, rows = max(c[2] for c in cues) // w + 1, max(c[3] for c in cues) // h + 1
    at = {(c[2], c[3]): round((c[0] + c[1]) / 2, 1) for c in cues}
    with tempfile.TemporaryDirectory() as tmp:
        out = subprocess.run(["ffmpeg", "-v", "error", "-i", "-", "-vf", f"untile={cols}x{rows}", "-q:v", "2",
                              os.path.join(tmp, "%03d.jpg")], input=sprite, capture_output=True, timeout=60)
        if out.returncode != 0:
            raise RuntimeError(out.stderr.decode(errors="replace").strip()[:200] or "ffmpeg couldn't cut the sprite")
        tiles = []
        for k in range(cols * rows):
            place = ((k % cols) * w, (k // cols) * h)
            path = os.path.join(tmp, f"{k + 1:03d}.jpg")
            if place in at and os.path.exists(path):
                with open(path, "rb") as f:
                    tiles.append((at[place], f.read()))
    return sorted(tiles)


def search_pictures(stash, item, how):
    """The pictures of one item to index: [(key, image bytes)]. A scene's keys carry the second of each frame."""
    kind = how[0]
    if kind == "url":
        return [(item, stash.get(how[1]))]
    if kind == "frame":
        return [(item, extract_frame(how[1], how[2]))]
    _, sprite, vtt, path, duration = how
    if sprite and vtt:
        try:
            cues = vtt_cues(stash.get(vtt).decode(errors="replace"))
            if cues:
                return [(f"{item}@{at}", tile) for at, tile in sprite_tiles(stash.get(sprite), cues)]
        except Exception as e:
            log("d", f"search index: {item}: no usable sprite ({e}), decoding frames instead")
    return [(f"{item}@{at}", extract_frame(path, at)) for at in scene_search_times(duration)]


def scene_search_times(duration):
    """Seconds of a scene's indexed frames: one per SCENE_FRAME_EVERY seconds, within SCENE_FRAMES, centred in
    equal parts of the video (so never the black first frame)."""
    count = min(max(round(duration / SCENE_FRAME_EVERY), SCENE_FRAMES[0]), SCENE_FRAMES[1])
    return [round(duration * (k + 0.5) / count, 1) for k in range(count)]


PIL_SIGNATURES = (b"\xff\xd8\xff", b"\x89PNG\r\n\x1a\n", b"GIF87a", b"GIF89a", b"BM")


def as_picture(data):
    """Bytes Immich ML can open: JPEG, PNG, GIF, WebP and BMP as they are; anything else ffmpeg can read (AVIF,
    HEIC, a video clip's first frame, ...) as a JPEG. Raises with the reason otherwise, so Immich ML never gets
    bytes it can't open (it answers those with a stack trace in its log)."""
    if not data:
        raise RuntimeError("empty picture")
    if data.startswith(PIL_SIGNATURES) or (data[:4] == b"RIFF" and data[8:12] == b"WEBP"):
        return data
    try:
        with tempfile.NamedTemporaryFile() as f:  # a file, not stdin: ffmpeg can't probe some formats from a pipe
            f.write(data)
            f.flush()
            out = subprocess.run(["ffmpeg", "-v", "error", "-i", f.name, *ONE_FRAME, "-f", "image2pipe",
                                  "-c:v", "mjpeg", "-q:v", "2", "-"], capture_output=True, timeout=60)
        if out.returncode == 0 and out.stdout:
            return out.stdout
    except (OSError, subprocess.TimeoutExpired):
        pass
    head = data[:256].lstrip().lower()
    if head.startswith((b"<!doctype html", b"<html")):
        raise RuntimeError("got a web page instead of a picture (does Stash want a login? check the API key)")
    if head.startswith((b"<svg", b"<?xml")):
        raise RuntimeError("SVG pictures can't be read")
    raise RuntimeError(f"not a picture ffmpeg can read (starts with {data[:12]!r})")


def ml_predict(entries, image_bytes=None, text=None):
    """One Immich ML /predict call, with an image or a text; returns its JSON."""
    if image_bytes is not None:
        image_bytes = as_picture(image_bytes)
    boundary = uuid.uuid4().hex
    part = f'--{boundary}\r\nContent-Disposition: form-data; name='
    body = f'{part}"entries"\r\n\r\n{json.dumps(entries)}\r\n'.encode()
    if image_bytes is not None:
        body += (f'{part}"image"; filename="frame.jpg"\r\nContent-Type: application/octet-stream\r\n\r\n'.encode()
                 + image_bytes + b"\r\n")
    if text is not None:
        body += f'{part}"text"\r\n\r\n'.encode() + text.encode() + b"\r\n"
    body += f"--{boundary}--\r\n".encode()
    req = urllib.request.Request(
        f"{ML_URL}/predict", data=body, headers={"Content-Type": f"multipart/form-data; boundary={boundary}"}
    )
    with urllib.request.urlopen(req, timeout=120) as resp:
        return json.load(resp)


def as_vector(value):
    """Immich ML sends embeddings as a JSON string of floats (or a list); returns a unit numpy vector."""
    return unit(np.asarray(json.loads(value) if isinstance(value, str) else value, np.float32))


def ml_image_vector(image_bytes):
    return as_vector(ml_predict({"clip": {"visual": {"modelName": CLIP_MODEL}}}, image_bytes=image_bytes)["clip"])


def ml_text_vector(text):
    return as_vector(ml_predict({"clip": {"textual": {"modelName": CLIP_MODEL}}}, text=text)["clip"])


def ml_faces(image_bytes, min_score=MIN_FACE_SCORE):
    """Returns [(box, unit embedding)] from Immich ML, highest-confidence face first."""
    entries = {
        "facial-recognition": {
            "detection": {"modelName": MODEL, "options": {"minScore": min_score}},
            "recognition": {"modelName": MODEL},
        }
    }
    faces = ml_predict(entries, image_bytes=image_bytes).get("facial-recognition") or []
    out = []
    for face in sorted(faces, key=lambda f: f.get("score", 0), reverse=True):
        emb = as_vector(face["embedding"])
        b = face["boundingBox"]
        area = (b["x2"] - b["x1"]) * (b["y2"] - b["y1"])
        box = [round(b["x1"]), round(b["y1"]), round(b["x2"]), round(b["y2"]), area, face.get("score", 0)]
        out.append((box, emb))
    return out


def extract_frame(path, seconds):
    """JPEG of one frame (or a still image), longest side at most 1280 px. Videos give the keyframe nearest to
    `seconds` (no decoding forward from it, about 5x less CPU than an exact seek), on one thread."""
    def grab(seek):
        cmd = ["ffmpeg", "-v", "error", "-threads", "1", *seek, "-i", path, *ONE_FRAME,
               "-vf", "scale='min(1280,iw)':-2", "-f", "image2pipe", "-c:v", "mjpeg", "-q:v", "3", "-"]
        return subprocess.run(cmd, capture_output=True, timeout=60)
    if seconds is None:
        out = grab([])
    else:
        out = grab(["-ss", str(seconds), "-skip_frame", "nokey"])
        if out.returncode != 0 or not out.stdout:
            # no keyframe after `seconds` (short clips often have one, at 0): ffmpeg gets no frame and the JPEG
            # encoder fails with a misleading "Non full-range YUV" error. Decode up to the exact time instead.
            out = grab(["-ss", str(seconds)])
    if out.returncode != 0 or not out.stdout:
        raise RuntimeError(out.stderr.decode(errors="replace").strip()[:200] or "ffmpeg produced no frame")
    return out.stdout


def upscale_small(image_bytes):
    """Small pictures (thumbnails) enlarged so the detector finds their faces; others unchanged."""
    side = PROFILE_UPSCALE_BELOW
    cmd = ["ffmpeg", "-v", "error", "-i", "-", *ONE_FRAME,
           "-vf", f"scale='if(lt(max(iw,ih),{side}),iw*{side * 2}/max(iw,ih),iw)':-2:flags=lanczos",
           "-f", "image2pipe", "-c:v", "mjpeg", "-q:v", "2", "-"]
    out = subprocess.run(cmd, input=image_bytes, capture_output=True, timeout=60)
    return out.stdout if out.returncode == 0 and out.stdout else image_bytes


def profile_face(image_bytes):
    """The performer's face in a profile picture: the largest one, at a lower detection score than frames need
    (the picture is known to show the performer)."""
    faces = ml_faces(upscale_small(image_bytes), PROFILE_MIN_SCORE)
    return max(faces, key=lambda f: f[0][4])[1] if faces else None


def local_profile_pictures(performers):
    """Source: each performer's Stash profile picture. Yields (key, performer id, name, image url)."""
    for p in performers:
        path = p.get("image_path") or ""
        if path and "default=true" not in path:
            yield f"local:{p['id']}", p["id"], p["name"], path


FACES_DIR = "faces"
FOLDER_PREFIX = "folder:"
PHOTO_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp"}


def folder_pictures(root, performers):
    """Source: photos people drop in <data>/faces/<person>/. A folder named after one of your performers (name or
    alias) adds to their faces; any other name is a new person, id "folder:<name>". The url carries the file's
    size and mtime, so a changed photo is read again."""
    base = os.path.join(root, FACES_DIR)
    if not os.path.isdir(base):
        return
    person_of = folder_people(performers)
    for folder in sorted(os.listdir(base)):
        path = os.path.join(base, folder)
        if not os.path.isdir(path) or folder.startswith("."):
            continue
        person = person_of(folder)
        if person is None:
            continue
        pid, name = person
        for photo, file, st in folder_photos(path):
            yield f"{FOLDER_PREFIX}{folder}/{photo}", pid, name, f"file:{file}#{st.st_size}-{st.st_mtime_ns}"


def folder_people(performers):
    """folder name -> (performer id, name): the performer named so (name first, then alias), a new folder person
    when nobody is, or None (with a warning) when the name fits more than one performer."""
    by_name, exact = {}, {}
    for p in performers:
        exact.setdefault(people.norm_name(p["name"]), set()).add(p["id"])
        for name in {p["name"], *(p.get("alias_list") or [])}:
            by_name.setdefault(people.norm_name(name), set()).add(p["id"])
    names = {p["id"]: p["name"] for p in performers}

    def person_of(folder):
        key = people.norm_name(folder)
        ids = exact.get(key) or by_name.get(key) or set()
        if len(ids) > 1:
            log("w", f"faces/{folder}: matches {len(ids)} performers; rename the folder to tell them apart")
            return None
        if not ids:
            return FOLDER_PREFIX + folder, folder
        pid = next(iter(ids))
        return pid, names[pid]
    return person_of


def folder_photos(path):
    """(name, path, stat) of the photos in one drop folder, by name."""
    for photo in sorted(os.listdir(path)):
        file = os.path.join(path, photo)
        if os.path.splitext(photo)[1].lower() in PHOTO_EXTENSIONS and os.path.isfile(file):
            yield photo, file, os.stat(file)


def is_folder_person(pid):
    return str(pid).startswith(FOLDER_PREFIX)


class Gallery:
    """<data>/gallery/: your faces, in the external database format (manifest.json, centroids.jsonl with one line
    per performer id, vectors.f16 grouped by performer), plus what an update needs to be incremental:
    entries.jsonl, one line per picture read ({key, id, name, url, source, face}, faces in vectors.f16 order), and
    mined.json ({performer id: [item keys already examined]})."""

    def __init__(self, conn):
        self.root = data_dir(conn)
        self.dir = os.path.join(self.root, "gallery")
        self.rows, self.vectors, self.mined, self.rules, self.updated_at = [], np.zeros((0, 0), np.float32), {}, 0, 0
        manifest = people.read_json(os.path.join(self.dir, MANIFEST), {})
        if manifest.get("format") == 1 and manifest.get("model") == MODEL:
            with open(os.path.join(self.dir, "entries.jsonl")) as f:
                self.rows = [json.loads(line) for line in f if line.strip()]
            faces, dim = manifest["faces"], manifest["dim"]
            self.vectors = np.fromfile(os.path.join(self.dir, "vectors.f16"), "<f2",
                                       count=faces * dim).reshape(faces, dim).astype(np.float32)
            self.rules, self.updated_at = manifest.get("rules", 1), manifest.get("updated_at", 0)
            if self.rules == RULES:
                self.mined = people.read_json(os.path.join(self.dir, "mined.json"), {})

    def embeddings(self):
        faces = iter(self.vectors)
        for row in self.rows:
            if row["face"]:
                yield row, next(faces)

    def save(self, rows, mined):
        """rows: [(row, embedding or None)]. Faces are stored grouped by performer, as the format needs."""
        rows = sorted(rows, key=lambda r: (r[1] is None, str(r[0]["id"])))
        with_face = [(row, emb) for row, emb in rows if emb is not None]
        vectors = np.asarray([emb for _, emb in with_face], np.float32) if with_face else np.zeros((0, 0), np.float32)
        performers = []
        for i, (row, _) in enumerate(with_face):
            if not performers or performers[-1]["id"] != row["id"]:
                performers.append({"id": row["id"], "name": row["name"], "offset": i, "count": 0})
            performers[-1]["count"] += 1
        entries = [{**row, "face": emb is not None} for row, emb in rows]
        manifest = {"format": 1, "model": MODEL, "dim": int(vectors.shape[1]) if len(vectors) else 0,
                    "site": "local", "performers": len(performers), "faces": len(with_face),
                    "updated_at": time.time(), "rules": RULES}
        os.makedirs(self.dir, exist_ok=True)
        for name, data in (("vectors.f16", vectors.astype("<f2").tobytes()),
                           ("centroids.jsonl", "".join(json.dumps(p) + "\n" for p in performers).encode()),
                           ("entries.jsonl", "".join(json.dumps(e) + "\n" for e in entries).encode()),
                           ("mined.json", json.dumps(mined).encode()),
                           (MANIFEST, json.dumps(manifest).encode())):  # manifest last
            with open(os.path.join(self.dir, name + ".part"), "wb") as f:
                f.write(data)
            os.replace(os.path.join(self.dir, name + ".part"), os.path.join(self.dir, name))
        # keep this object in step with the files: the people database is built from them right after an update
        self.rows, self.vectors, self.mined = entries, vectors, mined
        self.rules, self.updated_at = RULES, manifest["updated_at"]


def refresh_profiles(stash, gallery, performers):
    """Phase 1: profile pictures and the faces/ drop folder. Returns (rows, failed, changed performer ids)."""
    known_emb = {row["key"]: emb for row, emb in gallery.embeddings()}
    known_url = {row["key"]: row["url"] for row in gallery.rows}
    wanted = [*local_profile_pictures(performers), *folder_pictures(gallery.root, performers)]
    rows, failed, changed = [], 0, set()
    for n, (key, pid, name, url) in enumerate(wanted):
        log("p", 0.2 * n / max(len(wanted), 1))
        emb = known_emb.get(key)
        if known_url.get(key) != url or (emb is None and gallery.rules != RULES):
            changed.add(pid)
            try:
                emb = read_profile(stash, key, url)
            except Exception as e:
                url = None
                failed += 1
                log("w", f"{key}: {e}")
        rows.append(({"key": key, "id": pid, "name": name, "url": url,
                      "source": "folder" if key.startswith(FOLDER_PREFIX) else "profile"}, emb))
    return rows, failed, changed


def read_profile(stash, key, url):
    """The face of one profile picture: a Stash URL, or a drop-folder file ("file:" URL)."""
    if not url.startswith("file:"):
        return profile_face(stash.get(url))
    with open(url[5:].rsplit("#", 1)[0], "rb") as f:
        emb = profile_face(f.read())
    if emb is None:
        log("w", f"{key}: no face found")
    return emb


def stable_order(pid, key):
    return hashlib.sha1(f"{pid}:{key}".encode(), usedforsecurity=False).hexdigest()


def pick_items(items, refs, mined, names):
    """Per performer, the next items to examine (solo first), within the per-performer caps."""
    by_performer = {}
    for item in items:
        for pid in item[1]:
            if pid in names:
                by_performer.setdefault(pid, []).append(item)
    picked = {}
    for pid, candidates in by_performer.items():
        if len(refs.get(pid, [])) >= MAX_PER_PERFORMER:
            continue
        for key, performer_ids, frames in items_for(pid, candidates, refs, set(mined.get(pid, []))):
            picked.setdefault(key, (performer_ids, frames, set()))[2].add(pid)
    return picked


def items_for(pid, candidates, refs, seen):
    """One performer's next items, solo first: not seen yet, within the scene and image caps. Someone without a
    profile picture starts from solo items only."""
    scenes_left = MINE_SCENES - sum(k.startswith("scene:") for k in seen)
    images_left = MINE_IMAGES - sum(k.startswith(IMAGE_KEY) for k in seen)
    candidates = [c for c in candidates if c[0] not in seen and (refs.get(pid) or len(c[1]) == 1)]
    candidates.sort(key=lambda c: (len(c[1]) != 1, stable_order(pid, c[0])))
    chosen = []
    for candidate in candidates:
        if candidate[0].startswith("scene:") and scenes_left > 0:
            scenes_left -= 1
        elif candidate[0].startswith(IMAGE_KEY) and images_left > 0:
            images_left -= 1
        else:
            continue
        chosen.append(candidate)
    return chosen


def read_item(stash, frames):
    """Learnable faces per frame: [[(box, emb), ...], ...] (frames are kept in memory for the second learning
    pass). Raises if every frame failed."""
    result, errors = [], []
    for path, seconds in frames:
        try:
            image = stash.get(path) if path.startswith(("http://", "https://")) else extract_frame(path, seconds)
            faces = ml_faces(image)
            result.append([(box, emb) for box, emb in faces if learnable(box)])
        except Exception as e:
            errors.append(str(e))
    if errors and not result:
        raise RuntimeError(errors[0])
    return result


class Matcher:
    """Snapshot of the gallery at the start of mining, so one run can't learn from its own guesses."""

    def __init__(self, refs):
        self.refs = {pid: np.asarray(embs, np.float32) for pid, embs in refs.items() if len(embs)}
        self.ids = list(self.refs)
        self.centroids = np.asarray([unit(e.mean(axis=0)) for e in self.refs.values()], np.float32)

    def best(self, emb, pid):
        refs = self.refs.get(pid)
        return float((refs @ emb).max()) if refs is not None else -1.0

    def best_untagged(self, emb, tagged):
        scores = self.centroids @ emb if self.ids else []
        return max((float(sc) for pid, sc in zip(self.ids, scores) if pid not in tagged), default=-1.0)


def accept_faces(matcher, tagged, wanted, frames):
    """Faces of the tagged performers in `wanted` from one item: {pid: [(score, emb, frame index)]}.
    A face goes to the tagged performer it resembles most; it needs ACCEPT_SOLO/ACCEPT_MULTI, a margin over the
    other tagged performers, and no untagged known performer that resembles it clearly better. At most one face
    per performer per frame."""
    accepted = {}
    known = [pid for pid in tagged if pid in matcher.refs]
    threshold = ACCEPT_SOLO if len(tagged) == 1 else ACCEPT_MULTI
    tagged_set = set(tagged)
    for index, faces in enumerate(frames):
        best_in_frame = {}
        for box, emb in faces:
            owner = face_owner(matcher, emb, known, tagged_set, threshold) if learnable(box) else None
            if owner and owner[1] in wanted and owner[0] > best_in_frame.get(owner[1], (-1.0,))[0]:
                best_in_frame[owner[1]] = (owner[0], emb, index)
        for pid, face in best_in_frame.items():
            accepted.setdefault(pid, []).append(face)
    return accepted


def face_owner(matcher, emb, known, tagged, threshold):
    """(score, performer id) of the tagged performer a face clearly belongs to, or None: the best match must reach
    `threshold`, beat the next tagged performer by MULTI_MARGIN, and not lose clearly to an untagged one."""
    scores = sorted(((matcher.best(emb, pid), pid) for pid in known), reverse=True)
    if not scores:
        return None
    score, pid = scores[0]
    margin = score - scores[1][0] if len(scores) > 1 else 1.0
    if score < threshold or margin < MULTI_MARGIN:
        return None
    untagged = matcher.best_untagged(emb, tagged)
    if untagged >= UNTAGGED_GUARD and untagged >= score + MULTI_MARGIN:
        return None
    return score, pid


def bootstrap_faces(frames_by_item):
    """Faces for a performer with no reference yet, from solo items only: the largest face per frame, then the
    biggest group that agrees with each other across at least BOOTSTRAP_FRAMES frames (one clip is enough)."""
    candidates = []
    for key, frames in frames_by_item.items():
        for index, faces in enumerate(frames):
            faces = [f for f in faces if learnable(f[0])]
            if faces:
                _, emb = max(faces, key=lambda f: f[0][4])
                candidates.append((key, index, emb))
    best_group = []
    for _, _, emb in candidates:
        group = [c for c in candidates if float(emb @ c[2]) >= BOOTSTRAP_AGREE]
        if len(group) > len(best_group):
            best_group = group
    if len(best_group) < BOOTSTRAP_FRAMES:
        return []
    return [(1.0, emb, (key, index)) for key, index, emb in best_group]


def add_diverse(existing, new, cap):
    """Appends faces from `new` (best first) that aren't near-duplicates of `existing`, up to `cap` in total."""
    added = []
    for item in sorted(new, key=lambda n: n[0], reverse=True):
        if len(existing) + len(added) >= cap:
            break
        emb = item[1]
        if all(float(emb @ e) < DUPLICATE for e in existing) and all(float(emb @ a[1]) < DUPLICATE for a in added):
            added.append(item)
    return added


def mine(stash, profile_rows, kept_rows, mined, names):
    """Phase 2. Returns (new rows, failed items)."""
    refs = {}
    for row, emb in profile_rows + kept_rows:
        if emb is not None:
            refs.setdefault(row["id"], []).append(emb)
    picked = pick_items(stash.tagged_items(), refs, mined, names)
    read, failed = read_picked(stash, picked, mined)
    learned = Learned(refs, names)
    matcher, bootstrap = Matcher(refs), {}
    for key, tagged, wanted, frames in read:
        learned.add_item(key, accept_faces(matcher, tagged, wanted, frames))
        if len(tagged) == 1 and tagged[0] in wanted and tagged[0] not in refs:
            bootstrap.setdefault(tagged[0], {})[key] = frames
    for pid, frames_by_item in bootstrap.items():
        learned.add(pid, bootstrap_faces(frames_by_item))
    # Second pass over the same frames: faces learned above (other angles, bootstrapped performers) let more of
    # them be recognised. The matcher is still a fixed snapshot, so this pass can't feed on itself.
    matcher = Matcher(learned.faces)
    for key, tagged, wanted, frames in read:
        learned.add_item(key, accept_faces(matcher, tagged, wanted, frames))
    return learned.rows, failed


def read_picked(stash, picked, mined):
    """Reads the faces of each picked item, in order, and marks it examined for the performers it was picked for.
    Returns ([(key, tagged, wanted, frames)], failed items)."""
    def work(entry):
        key, (tagged, frames, wanted) = entry
        return key, tagged, wanted, read_item(stash, frames)

    read, failed = [], 0
    with ThreadPoolExecutor(WORKERS) as pool:
        futures = [pool.submit(work, entry) for entry in picked.items()]
        for n, future in enumerate(futures):
            log("p", 0.2 + 0.8 * n / max(len(futures), 1))
            try:
                key, tagged, wanted, frames = future.result()
            except Exception as e:
                failed += 1
                log("w", f"{list(picked)[n]}: {e}")
                continue
            read.append((key, tagged, wanted, frames))
            for pid in wanted:
                mined.setdefault(pid, []).append(key)
    return read, failed


class Learned:
    """The faces each performer has while mining, and the gallery rows of the ones learned on the way."""
    def __init__(self, refs, names):
        self.faces = {pid: list(embs) for pid, embs in refs.items()}
        self.names, self.rows = names, []

    def add_item(self, key, accepted):
        """Faces accept_faces found in one item: {pid: [(score, emb, frame index)]}."""
        for pid, faces in accepted.items():
            self.add(pid, [(score, emb, (key, index)) for score, emb, index in faces])

    def add(self, pid, faces):
        """Keeps the faces [(score, emb, (item key, frame index))] that add something new, up to the cap."""
        for _, emb, (key, index) in add_diverse(self.faces.setdefault(pid, []), faces, MAX_PER_PERFORMER):
            self.faces[pid].append(emb)
            self.rows.append(({"key": f"{key}#{index}:{pid}", "id": pid, "name": self.names[pid], "url": key,
                               "source": "mined"}, emb))


def install_database(root, data, fallback_name):
    """Unpacks a premade database (a .zip of one external/ folder) into external/<site>/; returns (site, manifest).
    Raises ValueError when the zip isn't one database made with our model."""
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        manifests = [n for n in z.namelist() if n.rsplit("/", 1)[-1] == MANIFEST]
        if len(manifests) != 1:
            raise ValueError("the zip must hold exactly one manifest.json")
        prefix = manifests[0][: -len(MANIFEST)]
        manifest = json.loads(z.read(manifests[0]))
        if manifest.get("model") != MODEL:
            raise ValueError(f"made with {manifest.get('model')}, but StashNet uses {MODEL}")
        site = re.sub(r"[^A-Za-z0-9._-]+", "-", str(manifest.get("site") or fallback_name))
        target = os.path.join(root, "external", site)
        tmp = target + ".download"
        shutil.rmtree(tmp, ignore_errors=True)
        os.makedirs(tmp)
        for member in z.namelist():
            rel = member[len(prefix):]
            if not member.startswith(prefix) or not rel or member.endswith("/") or "/" in rel or rel == MANIFEST:
                continue
            with open(os.path.join(tmp, rel), "wb") as f:
                f.write(z.read(member))
        with open(os.path.join(tmp, MANIFEST), "wb") as f:  # written last, like a source should be
            f.write(z.read(manifests[0]))
    shutil.rmtree(target, ignore_errors=True)
    os.replace(tmp, target)
    return site, manifest


def download_databases(root, urls):
    """Fetch each premade database (a .zip of one external/ folder) into external/<site>/. A database is only
    downloaded again when the server says it changed (ETag / Last-Modified). Returns how many were updated."""
    updated = 0
    for url in urls:
        name = re.sub(r"[^A-Za-z0-9._-]+", "-", url.split("://", 1)[-1]).strip("-")[:80]
        state_path = os.path.join(root, "external", f".{name}.download.json")
        try:
            state = json.load(open(state_path))
        except (OSError, ValueError):
            state = {}
        request = urllib.request.Request(url, headers={k: v for k, v in (("If-None-Match", state.get("etag")),
                                                                          ("If-Modified-Since", state.get("modified")))
                                                       if v})
        try:
            with urllib.request.urlopen(request, timeout=120) as r:
                data, etag, modified = r.read(), r.headers.get("ETag"), r.headers.get("Last-Modified")
        except urllib.error.HTTPError as e:
            if e.code != 304:
                log("w", f"database {url}: {e}")
            continue
        except Exception as e:
            log("w", f"database {url}: {e}")
            continue
        try:
            site, manifest = install_database(root, data, name)
        except Exception as e:
            log("w", f"database {url}: {e}")
            continue
        json.dump({"url": url, "site": site, "etag": etag, "modified": modified}, open(state_path, "w"))
        log("i", f"database {site}: {manifest.get('performers', '?')} people from {url}")
        updated += 1
    return updated


# External sources StashNet can subscribe to: face databases of stash-box sites, rebuilt weekly and served from a
# private bucket through a small download server (a Cloudflare Worker). index.json lists each database's file and sha256.
SOURCES = {"stashdb.org": "getStashdb", "fansdb.cc": "getFansdb"}  # site -> setting
SOURCE_NAMES = {"stashdb.org": "StashDB", "fansdb.cc": "FansDB"}
SOURCE_API = "https://stashnet-faces.stashnet.workers.dev"
SUBSCRIBED = [s for s in LIST_SPLIT.split(os.environ.get("FACE_SOURCES", "")) if s in SOURCES]


def source_get(name, version=None):
    """A file from the download server. `version` (the sha256 from index.json) makes each version its own cache entry."""
    url = f"{SOURCE_API}/{urllib.parse.quote(name)}" + (f"?v={version}" if version else "")
    req = urllib.request.Request(url, headers={"User-Agent": f"StashNet/{VERSION}"})
    with urllib.request.urlopen(req, timeout=300) as r:
        return r.read()


def connected_sites(stash, sites):
    """The sites in `sites` that this Stash is connected to: set up under Settings > Metadata Providers, with
    credentials Stash itself validates. The key never leaves Stash."""
    try:
        boxes = stash.query("{ configuration { general { stashBoxes { endpoint api_key name } } } }")[
            "configuration"]["general"]["stashBoxes"] or []
    except Exception as e:
        log("w", f"couldn't read Stash's metadata providers: {e}")
        return set()
    connected = set()
    for box in boxes:
        site = urllib.parse.urlparse(box.get("endpoint") or "").hostname
        if site not in sites or site in connected:
            continue
        try:
            result = stash.query("query($i: StashBoxInput!) { validateStashBoxCredentials(input: $i) { valid status } }",
                                 {"i": {"endpoint": box["endpoint"], "api_key": box.get("api_key") or "",
                                        "name": box.get("name") or site}})["validateStashBoxCredentials"]
        except Exception as e:
            log("w", f"source {site}: couldn't check the connection: {e}")
            continue
        if result.get("valid"):
            connected.add(site)
    return connected


def source_index():
    """The published sources ({site: entry}), or None with a warning when they can't be fetched."""
    try:
        return json.loads(source_get("index.json"))["databases"]
    except Exception as e:
        log("w", f"external sources unreachable: {e}")
        return None


def source_problem(site, entry, folder, state):
    """Why a subscribed source can't be installed, or None."""
    if not entry:
        return "not available yet"
    if os.path.exists(os.path.join(folder, "state.json")) and site not in state:
        return f"external/{site} is managed by another tool; not replacing it"
    if entry.get("model") != MODEL:
        return f"made with {entry.get('model')}, but StashNet uses {MODEL}"
    return None


def install_source(root, site, entry, state):
    """Downloads and installs one source and records it in `state`; returns 1 when it worked, else 0."""
    try:
        data = source_get(entry["file"], entry["sha256"])
        if hashlib.sha256(data).hexdigest() != entry["sha256"]:
            raise ValueError("download is damaged (checksum mismatch)")
        _, manifest = install_database(root, data, site)
    except Exception as e:
        log("w", f"source {site}: {e}")
        return 0
    state[site] = entry["sha256"]
    log("i", f"source {site}: {manifest.get('performers', '?')} people")
    return 1


def subscribe(root, sites, connected=None):
    """Keeps external/<site>/ in step with the subscribed sources: downloads a source when its index entry changed,
    removes the ones no longer subscribed. A source is only downloaded while Stash is connected to its site
    (`connected`; None skips the check); without a connection the copy you have is kept. A site folder that another
    tool writes (it has a state.json) is never touched. Returns how many were updated."""
    state_path = os.path.join(root, "external", ".sources.json")
    try:
        state = json.load(open(state_path))
    except (OSError, ValueError):
        state = {}
    for site in [s for s in state if s not in sites]:
        shutil.rmtree(os.path.join(root, "external", site), ignore_errors=True)
        del state[site]
        log("i", f"source {site}: unsubscribed, removed")
    updated = 0
    if connected is not None:
        for site in [s for s in sites if s not in connected]:
            log("w", f"source {site}: connect {SOURCE_NAMES.get(site, site)} in Stash (Settings > Metadata Providers) "
                     "to fetch it")
        sites = [s for s in sites if s in connected]
    index = (source_index() if sites else None) or {}
    for site in sites if index else []:
        entry, folder = index.get(site), os.path.join(root, "external", site)
        problem = source_problem(site, entry, folder, state)
        if problem:
            log("w", f"source {site}: {problem}")
        elif state.get(site) != entry["sha256"] or not os.path.exists(os.path.join(folder, MANIFEST)):
            updated += install_source(root, site, entry, state)
    with open(state_path, "w") as f:
        json.dump(state, f)
    return updated


def refresh(conn):
    with auto_state(conn) as state:
        state["started_at"] = time.time()
    try:
        return update_gallery(conn)
    finally:
        with auto_state(conn) as state:
            state["finished_at"] = time.time()


class auto_state:
    """<data>/auto_update.json, read and written under a lock: hooks of a bulk edit run at the same time.
    started_at: last update queued or started; finished_at: last update ended."""
    def __init__(self, conn):
        self.path = os.path.join(data_dir(conn), "auto_update.json")

    def __enter__(self):
        os.makedirs(os.path.dirname(self.path), exist_ok=True)
        self.file = open(self.path, "a+")
        if fcntl:
            fcntl.flock(self.file, fcntl.LOCK_EX)
        self.file.seek(0)
        try:
            self.state = json.loads(self.file.read() or "{}")
        except ValueError:
            self.state = {}
        self.before = dict(self.state)
        return self.state

    def __exit__(self, *exc):
        if self.state != self.before:
            self.file.seek(0)
            self.file.truncate()
            json.dump(self.state, self.file)
            self.file.flush()
        self.file.close()


def update_due(state, now):
    if AUTO_UPDATE_HOURS <= 0:
        return False
    started, finished = state.get("started_at") or 0, state.get("finished_at") or 0
    if started > finished and now - started < AUTO_STALE:
        return False  # queued or running
    return now - max(started, finished) >= AUTO_UPDATE_HOURS * 3600


def start_update_if_due(conn):
    """Queues the face gallery task when auto-update is on and the last update is at least AUTO_UPDATE_HOURS old.
    Returns whether it did."""
    now = time.time()
    with auto_state(conn) as state:
        if not update_due(state, now):
            return False
        state["started_at"] = now
    try:
        Stash(conn).query("mutation($p: ID!, $t: String!) { runPluginTask(plugin_id: $p, task_name: $t) }",
                          {"p": PLUGIN_ID, "t": FACE_TASK})
    except Exception as e:
        with auto_state(conn) as state:
            state["started_at"] = state.get("finished_at") or 0
        log("w", f"auto-update couldn't start: {e}")
        return False
    log("i", f"auto-update: queued {FACE_TASK}")
    return True


def hook(conn):
    """A Stash hook: any edit starts the face gallery update when one is due."""
    if AUTO_UPDATE_HOURS <= 0:
        return {"queued": False}
    return {"queued": start_update_if_due(conn)}


def update_gallery(conn):
    os.nice(10)  # a background update; ffmpeg children inherit this
    if not ml_reachable():
        raise RuntimeError(f"Immich ML isn't reachable at {ML_URL}")
    stash, gallery = Stash(conn), Gallery(conn)
    os.makedirs(os.path.join(gallery.root, "external"), exist_ok=True)
    if DATABASE_URLS:
        download_databases(gallery.root, DATABASE_URLS)
    subscribe(gallery.root, SUBSCRIBED, connected_sites(stash, SUBSCRIBED) if SUBSCRIBED else set())
    performers = stash.performers()
    names = {p["id"]: p["name"] for p in performers}
    profile_rows, failed, changed = refresh_profiles(stash, gallery, performers)
    mined = {pid: keys for pid, keys in gallery.mined.items() if pid in names and pid not in changed}
    kept_rows = [(row, emb) for row, emb in gallery.embeddings()
                 if row.get("source") == "mined" and row["id"] in mined]
    for row, _ in kept_rows:
        row["name"] = names[row["id"]]
    new_rows, mine_failed = mine(stash, profile_rows, kept_rows, mined, names) if LEARN_FROM_SCENES else ([], 0)
    rows = profile_rows + kept_rows + new_rows
    gallery.save(rows, mined)
    built = build_index(gallery, performers)
    log("i", f"people database: {built['people']} people ({built['local']} of them yours)")
    performers_with_face = len({r["id"] for r, e in rows if e is not None})
    faces = sum(1 for _, e in rows if e is not None)
    failed += mine_failed
    retry = f", {failed} failed and will be retried next update" if failed else ""
    log("i", f"face gallery: {performers_with_face} performers · {faces} faces "
             f"({len(new_rows)} new from scenes/images{retry})")
    return {"performers": performers_with_face, "faces": faces, "new": len(new_rows), "failed": failed}


def parse_item(item):
    """The item as {type, id, ...}. Also takes a Stash link such as ".../scenes/123?t=312" or ".../images/45"
    (t becomes `at`)."""
    if isinstance(item, dict):
        return item
    m = re.search(r"/(scene|image)s/(\d+)", str(item or ""))
    if not m:
        return {}
    t = re.search(r"[?&]t=(\d+(?:\.\d+)?)", str(item))
    return {"type": m.group(1), "id": m.group(2), **({"at": float(t.group(1))} if t else {})}


def item_file(stash, item):
    """The item's first file: {path, duration} for a video, {path} for a still image, {} if unknown."""
    kind, item_id = item.get("type"), str(item.get("id") or "")
    if not item_id.isdigit():
        return {}
    if kind == "scene":
        files = stash.query(f"{{ findScene(id: {item_id}) {{ files {{ path duration }} }} }}")["findScene"]
        files = (files or {}).get("files") or []
    elif kind == "image":
        image = stash.query(f"{{ findImage(id: {item_id}) {{ visual_files {{ ... on ImageFile {{ path }} "
                            "... on VideoFile { path duration } } } }")
        files = (image["findImage"] or {}).get("visual_files") or []
    else:
        return {}
    return files[0] if files else {}


def clip_frames(stash, item, count=None):
    """(path, seconds) of `count` (default CLIP_FRAMES - 1) keyframes of the post's video: a scene (within the
    played start/end range) or an image that is a clip. Spread over the CLIP_WINDOW seconds around `at` (the
    moment on screen) when given, else over the whole range. Empty for still images and unknown items."""
    item = item or {}
    file = item_file(stash, item)
    if not file.get("path") or not file.get("duration"):
        return []
    start = max(float(item.get("start") or 0), 0.0)
    end = min(float(item.get("end") or file["duration"]), file["duration"])
    if end <= start:
        start, end = 0.0, file["duration"]
    at = item.get("at")
    if isinstance(at, (int, float)) and start <= at <= end and end - start > CLIP_WINDOW:
        start = min(max(at - CLIP_WINDOW / 2, start), end - CLIP_WINDOW)
        end = start + CLIP_WINDOW
    count = count or CLIP_FRAMES - 1
    return [(file["path"], round(start + (end - start) * (k + 0.5) / count, 1)) for k in range(count)]


def item_frames(stash, item):
    """Frames to read when the caller sends no image: CLIP_FRAMES frames of a video, or the still image itself."""
    frames = clip_frames(stash, item, CLIP_FRAMES)
    if frames:
        return frames
    file = item_file(stash, item)
    return [(file["path"], None)] if file.get("path") and not file.get("duration") else []


def clip_faces(frames):
    """Faces of each readable frame; unreadable frames are skipped (the current frame alone still works)."""
    def read(frame):
        try:
            return ml_faces(extract_frame(*frame))
        except Exception as e:
            log("w", f"identify: skipping frame {frame[1]}s: {e}")
            return None
    with ThreadPoolExecutor(max(1, min(IDENTIFY_WORKERS, len(frames)))) as pool:
        return [faces for faces in pool.map(read, frames) if faces is not None]


def build_index(gallery, performers):
    return people.build(np, gallery.root, MODEL, MATCH_THRESHOLD, performers)


def load_index(stash, gallery):
    """The people index, rebuilt first when it's missing or stale; None when it holds nobody."""
    manifest, stale = people.index_state(gallery.root, MODEL, gallery.updated_at)
    if stale:
        manifest = build_index(gallery, stash.performers())
    return people.Index(np, gallery.root, manifest) if manifest and manifest.get("people") else None


def match_entry(score, person):
    stash_ids = [{"endpoint": person["endpoints"][site], "stash_id": sid} for site, sid in person["ids"].items()
                 if person["endpoints"].get(site)]
    if person.get("local_id") is not None:
        return {"id": person["local_id"], "name": person["name"], "score": round(score, 3), "local": True,
                "stash_ids": stash_ids, "disambiguation": person.get("disambiguation") or ""}
    site, sid = next(iter(person["ids"].items()))
    return {"id": f"person:{site}:{sid}", "name": person["name"], "score": round(score, 3), "local": False,
            "stash_ids": stash_ids, "image_url": person.get("image_url"),
            "disambiguation": person.get("disambiguation") or ""}


def relink(stash, match):
    """A person the index doesn't know as yours, but whom Stash now has (e.g. created from a suggestion since the
    index was built): returns them as your performer."""
    for s in match["stash_ids"]:
        query = ('{ findPerformers(performer_filter: {stash_id_endpoint: {endpoint: %s, stash_id: %s, '
                 'modifier: EQUALS}}, filter: {per_page: 1}) { performers { id name } } }'
                 % (json.dumps(s["endpoint"]), json.dumps(s["stash_id"])))
        try:
            found = stash.query(query)["findPerformers"]["performers"]
        except Exception:
            return match
        if found:
            return {**match, "id": found[0]["id"], "name": found[0]["name"], "local": True}
    return match


def identify(conn, args):
    """Suggests who each face on screen is. With an item (`{type: scene|image, id, start, end, at}`) that is a
    video, frames around the moment are added: each face on screen is followed through them (the most alike face
    per frame) and scored by its person's average face over that track, which is steadier than one frame and
    ignores other people in the clip. One threshold for everyone."""
    gallery = Gallery(conn)
    exclude = {str(i) for i in args.get("exclude_ids") or []}
    top_k = int(args.get("top_k") or 3)
    stash = Stash(conn)
    index = load_index(stash, gallery)
    if index is None:
        return {"problem": "gallery_empty", "faces": []}
    item = parse_item(args.get("item"))
    try:
        read = identify_frames(stash, args, item)
    except urllib.error.HTTPError as e:
        raise RuntimeError(f"Immich ML failed: HTTP {e.code}") from e
    except (urllib.error.URLError, TimeoutError, ConnectionError):
        read = None
    if read is None:
        return {"problem": "ml_unreachable", "faces": []}
    current, frames, weights = read
    if not any(frames):
        return {"problem": None, "faces": []}
    # anchored on the faces on screen; with none there, everyone in the clip is pooled (no box to show)
    tracks = face_tracks(current, frames[1:]) if current else [([], frames)]
    faces = [{"box": box, "matches": suggest_for_track(stash, index, track, weights, exclude, top_k)}
             for box, track in tracks]
    return {"problem": None, "faces": faces, "frames": sum(1 for f in frames if f)}


def identify_frames(stash, args, item):
    """(faces on screen, faces per frame, weights) for identify, or None when Immich ML isn't reachable. The frame
    from the caller counts most; without one, all frames are read from the item's file (no faces on screen then,
    since the caller has no image to put boxes on)."""
    if args.get("image"):
        current = ml_faces(base64.b64decode(args["image"]))
        frames = [current] + clip_faces(clip_frames(stash, item))
        return current, frames, [CURRENT_WEIGHT] + [1.0] * (len(frames) - 1)
    targets = item_frames(stash, item)
    if not targets:
        raise ValueError("identify needs an image, or an item (a scene or image id, or its Stash link)")
    if not ml_reachable():
        return None
    frames = clip_faces(targets)
    if not frames:
        raise RuntimeError("couldn't read any frame of the item's file")
    return [], frames, [1.0] * len(frames)


def suggest_for_track(stash, index, track, weights, exclude, top_k):
    """The best matches for one face followed through the frames; a longer track gets the clip threshold."""
    threshold = MATCH_THRESHOLD_CLIP if sum(1 for faces in track if faces) >= 3 else MATCH_THRESHOLD
    found = index.top(index.score(track, weights), exclude, threshold, top_k)
    matches = [match_entry(score, person) for score, person in found]
    matches = [m if m["local"] else relink(stash, m) for m in matches]
    return [m for m in matches if not (m["local"] and m["id"] in exclude)]


def face_tracks(current, others):
    """One track per face on screen: that face, and in each other frame the face most like it (if alike enough).
    Other people in the clip stay out of the track, so they can't outscore the face being looked at."""
    tracks = []
    for face in sorted(current, key=lambda f: f[0][4], reverse=True):
        track = [[face]]
        for faces in others:
            sims = [float(np.dot(face[1], emb)) for _, emb in faces]
            best = max(range(len(sims)), key=sims.__getitem__) if sims else None
            track.append([faces[best]] if best is not None and sims[best] >= TRACK_SIMILARITY else [])
        tracks.append((face[0][:4], track))
    return tracks


def build_search(conn):
    """Task "Update search index", incremental: reads only what is new or changed since the last update, and drops
    what is gone. A failed item is left out and tried again next time."""
    os.nice(10)
    if not ml_reachable():
        raise RuntimeError(f"Immich ML isn't reachable at {ML_URL}")
    stash = Stash(conn)
    index = search.Index(np, data_dir(conn), CLIP_MODEL)
    rows, todo = split_known(index, stash.search_sources())
    log("i", f"search index: {len(rows)} pictures up to date, {len(todo)} items to read")
    started = time.time()
    added, failed = read_into_index(stash, index, rows, todo)
    index.save(rows)
    retry = f", {failed} items failed and will be retried next update" if failed else ""
    log("i", f"search index: {len(rows)} pictures ({added} new from {len(todo) - failed} items in "
             f"{time.time() - started:.0f} s{retry})")
    return {"items": len(rows), "new": added, "failed": failed, **index.counts()}


def split_known(index, sources):
    """(rows still up to date, [(item, src, how)] to read): an item is read again when what it shows changed."""
    known = {}  # item -> [(key, src, vector)]; a scene has a row per frame
    for key, (src, vector) in index.known().items():
        known.setdefault(key.split("@")[0], []).append((key, src, vector))
    rows, todo = [], []
    for item, (src, how) in sources.items():
        stored = known.get(item)
        if stored and all(s == src for _, s, _ in stored):
            rows.extend(stored)
        else:
            todo.append((item, src, how))
    return rows, todo


def read_into_index(stash, index, rows, todo):
    """Reads each item of `todo` into `rows`, saving now and then; returns (pictures added, items failed)."""
    def read(entry):
        item, src, how = entry
        return [(key, src, ml_image_vector(image)) for key, image in search_pictures(stash, item, how)]

    failed, added = 0, 0
    with ThreadPoolExecutor(WORKERS) as pool:
        futures = [pool.submit(read, entry) for entry in todo]
        for n, future in enumerate(futures):
            if n % 50 == 0:
                log("p", n / max(len(futures), 1))
            try:
                new = future.result()
                rows.extend(new)
                added += len(new)
            except Exception as e:
                failed += 1
                log("w", f"search index: {todo[n][0]}: {e}")
            if n and n % 500 == 0:  # a long first update keeps what it has if it is stopped
                index.save(rows)
    return added, failed


DUPLICATE_TAG = "low quality duplicate"
DUPLICATE_LOOK = 0.92  # CLIP likeness above which two clips are compared frame by frame
DUPLICATE_FRAMES = (0.2, 0.4, 0.6, 0.8)  # where in each clip the frames are compared
DUPLICATE_BITS = 10  # most differing bits (of 64) for two frames to count as the same
DUPLICATE_LENGTH = 0.1  # clips within this much of each other's length count as equally long
DUPLICATE_RATE = 4  # frames per second read from the start of each clip to find cuts
DUPLICATE_WINDOW = 10  # seconds read from the start of each clip: a cut must start within this much of the longer
DUPLICATE_CUT_SECONDS = 3  # the opening a shorter clip must share with the longer one; shorter clips never count
DUPLICATE_SHARE = 0.8  # share of those opening frames that must match


def _dhash_rows(raw):
    """64-bit difference hashes of the 9x8 grey frames in `raw`: the same clip at another resolution or bitrate
    hashes alike."""
    px = np.frombuffer(raw, np.uint8)
    px = px[:px.size // 72 * 72].reshape(-1, 8, 9).astype(int)
    return [int("".join("1" if d else "0" for d in (f[:, 1:] > f[:, :-1]).ravel()), 2) for f in px]


def _dhash(path, at):
    """Hash of the frame at `at` seconds, None if it couldn't be read."""
    r = subprocess.run(["ffmpeg", "-v", "quiet", "-threads", "1", "-ss", f"{at:.2f}", "-i", path,
                        *ONE_FRAME, "-vf", "scale=9:8,format=gray", "-f", "rawvideo", "-"],
                       capture_output=True, timeout=60)
    return (_dhash_rows(r.stdout) or [None])[0] if len(r.stdout) == 72 else None


def frame_hashes(path, duration):
    """{"pct": hashes at DUPLICATE_FRAMES of the clip's length (None for a frame that couldn't be read),
    "seq": hex hashes of its first DUPLICATE_WINDOW seconds at DUPLICATE_RATE, 16 digits each}."""
    r = subprocess.run(["ffmpeg", "-v", "quiet", "-threads", "1", "-skip_loop_filter", "all", "-i", path,
                        "-t", str(DUPLICATE_WINDOW), "-vf", f"fps={DUPLICATE_RATE},scale=9:8,format=gray",
                        "-f", "rawvideo", "-"], capture_output=True, timeout=120)
    return {"pct": [_dhash(path, duration * frac) for frac in DUPLICATE_FRAMES],
            "seq": "".join(f"{h:016x}" for h in _dhash_rows(r.stdout))}


def same_clip(a, b):
    """Frames at the same fractions of two clips' lengths all match."""
    return None not in a + b and all(bin(x ^ y).count("1") <= DUPLICATE_BITS for x, y in zip(a, b))


def _seq(h):
    return np.array([int(h["seq"][i:i + 16], 16) for i in range(0, len(h["seq"]), 16)], np.uint64)


def is_cut(a, b, duration_a, duration_b):
    """The shorter of two clips is a cut of the longer one: its opening DUPLICATE_CUT_SECONDS turn up somewhere in
    the longer clip's first DUPLICATE_WINDOW seconds (DUPLICATE_SHARE of the frames matching). Catches a cut that
    starts a little later in the longer clip, not only one that opens the same way."""
    (_, short), (_, long) = sorted(((duration_a, _seq(a)), (duration_b, _seq(b))), key=lambda x: x[0])
    n = DUPLICATE_CUT_SECONDS * DUPLICATE_RATE
    if len(short) < n or len(long) < n:
        return False
    dist = np.unpackbits((short[:n, None] ^ long[None, :]).view(np.uint8), axis=-1).reshape(n, len(long), 64).sum(-1)
    rows = np.arange(n)
    return any((dist[rows, rows + k] <= DUPLICATE_BITS).mean() >= DUPLICATE_SHARE for k in range(len(long) - n + 1))


def find_duplicates(conn):
    """Clips (videos Stash lists as images) that are in the library more than once: [{keep, others}]. Candidates
    are clips that look alike in the search index. They count as the same when they're about as long (within 10 %)
    and their frames at 20/40/60/80 % match, or when one is a cut of the other (its opening turns up early in the longer one).
    Frame checks tell copies from other clips cut from the same video. keep is the longest clip (within 10 %), then
    the best copy (resolution, bitrate, size, length, lowest id). Frame hashes are kept between runs."""
    index = search.Index(np, data_dir(conn), CLIP_MODEL)
    clips = video_clips(Stash(conn))
    pairs = lookalike_pairs(index, clips)
    if pairs is None:
        return []
    hashes = clip_hashes(index.dir, clips, pairs)
    groups = same_clip_groups(pairs, clips, hashes)
    out = []
    for members in groups:
        longest = max(clips[c]["duration"] for c in members)
        members.sort(key=lambda c: (clips[c]["duration"] >= (1 - DUPLICATE_LENGTH) * longest,
                                    clip_quality(c, clips[c])), reverse=True)
        out.append({"keep": members[0], "others": members[1:]})
    return sorted(out, key=lambda g: int(g["keep"]))


def video_clips(stash):
    """{image id: video file} of every image that is a video clip."""
    clips = {}
    for i in stash.query("{ findImages(filter: {per_page: -1}) { images { id visual_files { ... on VideoFile { "
                         "path duration width height bit_rate size mod_time } } } } }")["findImages"]["images"]:
        f = (i.get("visual_files") or [None])[0] or {}
        if f.get("duration") and f.get("path"):
            clips[i["id"]] = f
    return clips


def lookalike_pairs(index, clips):
    """Pairs of clips whose search-index pictures look alike (DUPLICATE_LOOK), each pair once; None when no clip
    is in the index."""
    rows = [(n, key[len(IMAGE_KEY):]) for n, key in enumerate(index.keys)
            if key.startswith(IMAGE_KEY) and key[len(IMAGE_KEY):] in clips]
    if not rows:
        return None
    ids = [item_id for _, item_id in rows]
    vectors = index.vectors[[n for n, _ in rows]]
    pairs = []
    for start in range(0, len(ids), 2000):
        look = vectors[start:start + 2000] @ vectors.T
        for a, b in zip(*np.nonzero(look > DUPLICATE_LOOK)):
            if start + a < b:
                pairs.append((ids[start + a], ids[b]))
    return pairs


def clip_cache_key(f):
    return f"{f['path']}#{f.get('size')}#{f.get('mod_time')}"


def clip_hashes(folder, clips, pairs):
    """{clip id: its frame hashes} for the clips in `pairs`. Hashes are kept in frames.json between runs (only
    for clips that still exist); a clip that can't be read gets [None]."""
    cache_path = os.path.join(folder, "frames.json")
    try:
        with open(cache_path) as f:
            cache = json.load(f)
    except (OSError, ValueError):
        cache = {}
    todo = sorted({c for pair in pairs for c in pair
                   if "seq" not in (cache.get(clip_cache_key(clips[c])) or [])})  # older caches lack "seq"
    log("i", f"duplicates: {len(pairs)} look-alike pairs, {len(todo)} clips to read")
    with ThreadPoolExecutor(max(WORKERS, 8)) as pool:
        futures = {pool.submit(frame_hashes, clips[c]["path"], clips[c]["duration"]): c for c in todo}
        for n, future in enumerate(futures):
            if n % 100 == 0:
                log("p", n / max(len(todo), 1))
            try:
                cache[clip_cache_key(clips[futures[future]])] = future.result()
            except Exception as e:
                log("w", f"duplicates: image {futures[future]}: {e}")
    live = {clip_cache_key(f) for f in clips.values()}
    with open(cache_path + ".tmp", "w") as f:
        json.dump({k: v for k, v in cache.items() if k in live}, f)
    os.replace(cache_path + ".tmp", cache_path)
    return {c: cache.get(clip_cache_key(clips[c])) for pair in pairs for c in pair}


def same_clip_groups(pairs, clips, hashes):
    """Groups of clips that are the same clip, joined transitively: look-alike pairs about as long
    (DUPLICATE_LENGTH) whose frames match, or where the shorter is a cut of the longer."""
    parent = {}

    def root(x):
        while parent.setdefault(x, x) != x:
            x = parent[x]
        return x
    for a, b in pairs:
        ha, hb = hashes[a], hashes[b]
        if not ha or not hb:
            continue
        long, short = sorted((clips[a]["duration"], clips[b]["duration"]), reverse=True)
        if (long - short <= DUPLICATE_LENGTH * long and same_clip(ha["pct"], hb["pct"])) \
                or is_cut(ha, hb, clips[a]["duration"], clips[b]["duration"]):
            parent[root(a)] = root(b)
    groups = {}
    for c in parent:
        groups.setdefault(root(c), []).append(c)
    return list(groups.values())


def clip_quality(clip_id, f):
    """Which copy to keep: resolution, then bitrate, size, length, lowest id."""
    return ((f.get("width") or 0) * (f.get("height") or 0), f.get("bit_rate") or 0, f.get("size") or 0,
            f.get("duration") or 0, -int(clip_id))


def tag_duplicates(conn):
    """Task "Tag duplicate clips": adds DUPLICATE_TAG to every copy that isn't the best one. Only adds a tag;
    nothing is deleted and no tag is removed."""
    groups = find_duplicates(conn)
    others = sorted({c for g in groups for c in g["others"]}, key=int)
    if not others:
        log("i", "duplicates: none found")
        return {"groups": 0, "tagged": 0}
    stash = Stash(conn)
    name = json.dumps(DUPLICATE_TAG)
    found = stash.query(f"{{ findTags(tag_filter: {{name: {{value: {name}, modifier: EQUALS}}}}) {{ tags {{ id }} }} }}")
    tags = found["findTags"]["tags"]
    tag = tags[0]["id"] if tags else stash.query(f"mutation {{ tagCreate(input: {{name: {name}}}) {{ id }} }}")["tagCreate"]["id"]
    stash.query("mutation($ids: [ID!], $tag: ID!) { bulkImageUpdate(input: {ids: $ids, tag_ids: {ids: [$tag], "
                "mode: ADD}}) { id } }", {"ids": others, "tag": tag})
    log("i", f"duplicates: tagged {len(others)} clips \"{DUPLICATE_TAG}\" in {len(groups)} groups")
    return {"groups": len(groups), "tagged": len(others), "duplicates": groups}


def search_types(args):
    types = [t for t in args.get("types") or search.TYPES if t in search.TYPES]
    return tuple(types) or search.TYPES


def search_text(conn, args):
    """{text, types?, limit?} -> {problem, results: [{type, id, score, at?}]}, best match first."""
    text = str(args.get("text") or "").strip()
    if not text:
        raise ValueError("search needs a text")
    index = search.Index(np, data_dir(conn), CLIP_MODEL)
    if not len(index):
        return {"problem": "index_empty", "results": []}
    try:
        query = ml_text_vector(text)
    except (urllib.error.URLError, TimeoutError, ConnectionError):
        return {"problem": "ml_unreachable", "results": []}
    return {"problem": None, "results": index.rank(query, search_types(args), int(args.get("limit") or 500))}


def item_picture(stash, item):
    """A picture of an item that isn't in the index yet: the marker's screenshot, the image's thumbnail, or the
    scene's frame at `at` (else its middle)."""
    kind, item_id = item.get("type"), str(item.get("id") or "")
    if not item_id.isdigit():
        raise ValueError(f"unknown item {item}")
    read = {"marker": marker_picture, "image": image_picture, "scene": scene_picture}.get(kind)
    picture = read(stash, item_id, item) if read else None
    if picture is None:
        raise ValueError(f"no picture of {kind} {item_id}")
    return picture


def marker_picture(stash, item_id, _item):
    marker = stash.query(f"{{ findSceneMarkers(ids: [{item_id}]) {{ scene_markers {{ screenshot }} }} }}")
    found = marker["findSceneMarkers"]["scene_markers"]
    return stash.get(found[0]["screenshot"]) if found and found[0].get("screenshot") else None


def image_picture(stash, item_id, _item):
    image = stash.query(f"{{ findImage(id: {item_id}) {{ paths {{ thumbnail }} }} }}")["findImage"]
    return stash.get(image["paths"]["thumbnail"]) if image and image["paths"].get("thumbnail") else None


def scene_picture(stash, _item_id, item):
    """The scene's frame at `at`, else its middle."""
    file = item_file(stash, item)
    if not (file.get("path") and file.get("duration")):
        return None
    at = item.get("at")
    at = at if isinstance(at, (int, float)) and 0 <= at <= file["duration"] else file["duration"] / 2
    return extract_frame(file["path"], round(at, 1))


def same_scene(stash, kind, item_id):
    """The item and everything from its scene: the scene itself and all its markers. An image is only itself."""
    scene = None
    if kind == "marker":
        found = stash.query(f"{{ findSceneMarkers(ids: [{item_id}]) {{ scene_markers {{ scene {{ id scene_markers {{ id }} }} }} }} }}")
        scene = (found["findSceneMarkers"]["scene_markers"] or [{}])[0].get("scene")
    elif kind == "scene":
        scene = stash.query(f"{{ findScene(id: {item_id}) {{ id scene_markers {{ id }} }} }}")["findScene"]
    items = {(kind, item_id)}
    if scene:
        items |= {("scene", scene["id"])} | {("marker", m["id"]) for m in scene.get("scene_markers") or []}
    return items


def similar(conn, args):
    """{item: {type: marker|image|scene, id, at?} or a Stash link, types?, limit?} -> like search_text, ranked by
    how much each item looks like this one. The item's own scene and that scene's markers are left out, so the
    results come from other videos. With `image` (base64 JPEG, the frame on screen) that picture is compared;
    else a scene with `at` is compared by the frame nearest that moment, else by all its frames."""
    item = args.get("item")
    item = item if isinstance(item, dict) else parse_item(item)
    kind, item_id = item.get("type"), str(item.get("id") or "")
    if kind not in search.TYPES or not item_id:
        raise ValueError("similar needs an item: {type: marker|image|scene, id}")
    index = search.Index(np, data_dir(conn), CLIP_MODEL)
    if not len(index):
        return {"problem": "index_empty", "results": []}
    at = item.get("at") if isinstance(item.get("at"), (int, float)) else None
    stash = Stash(conn)
    query = None if args.get("image") else index.vector_of(kind, item_id, at)
    if query is None:
        try:
            picture = base64.b64decode(args["image"]) if args.get("image") else item_picture(stash, item)
            query = ml_image_vector(picture)
        except (urllib.error.URLError, TimeoutError, ConnectionError):
            return {"problem": "ml_unreachable", "results": []}
    exclude = same_scene(stash, kind, item_id)
    results = index.rank(query, search_types(args), int(args.get("limit") or 500), exclude=exclude)
    return {"problem": None, "results": results}


def search_health(conn):
    index = search.Index(np, data_dir(conn), CLIP_MODEL)
    return {"model": CLIP_MODEL, "items": len(index), "built_at": index.updated_at or None, **index.counts()}


FOR_YOU_LIMIT = 20
FOR_YOU_MAX_ENCODE = 400  # new words read from Immich ML per call; the rest follow on the next call
FOR_YOU_TAG_MIN = 5  # a tag is a candidate word once this many scenes or markers use it
FOR_YOU_SAMPLE = 100  # liked items picked at random per call, so the words change from call to call
FOR_YOU_TERMS = (
    "red dress", "black dress", "white dress", "summer dress", "short skirt", "school uniform", "nurse outfit",
    "maid outfit", "cheerleader", "business suit", "yoga pants", "leggings", "jeans", "denim shorts", "crop top",
    "tank top", "sweater", "hoodie", "bikini", "swimsuit", "lingerie", "red lingerie", "black lingerie",
    "white lingerie", "lace", "fishnet stockings", "stockings", "garter belt", "pantyhose", "high heels", "boots",
    "socks", "latex", "leather", "corset", "bodysuit", "robe", "towel", "glasses", "choker", "collar", "jewelry",
    "tattoos", "piercings", "makeup", "red lipstick", "blonde hair", "brunette", "black hair", "red hair",
    "pink hair", "short hair", "long hair", "ponytail", "pigtails", "braids", "curly hair", "pale skin", "tan skin",
    "dark skin", "freckles", "petite", "curvy", "athletic", "muscular", "slim", "big breasts", "small breasts",
    "big butt", "long legs", "close-up", "face close-up", "full body", "from behind", "from above", "from below",
    "point of view", "selfie", "mirror", "bedroom", "bed", "white sheets", "couch", "kitchen", "bathroom",
    "shower", "bathtub", "pool", "hot tub", "beach", "ocean", "forest", "outdoors", "garden", "balcony", "car",
    "office", "desk", "classroom", "gym", "locker room", "hotel room", "living room", "staircase", "window",
    "studio backdrop", "white background", "black background", "neon lights", "candlelight", "sunlight",
    "golden hour", "night", "dim lighting", "bright lighting", "soft focus", "black and white", "vintage film",
    "amateur video", "professional photo", "oil", "wet", "sweaty", "messy", "smiling", "eye contact", "kissing",
    "cuddling", "massage", "dancing", "stretching", "lying down", "kneeling", "sitting", "standing", "on all fours",
    "legs spread", "on top", "spooning", "two women", "two men", "group", "couple", "solo", "toys", "rope",
    "blindfold", "handcuffs", "fishnets", "cosplay", "anime", "cartoon",
)


def tidy_term(name):
    """A tag name as a plain search word: brackets dropped, the part before " - ", lower case; None when it ends up
    shorter than 3 or longer than 24 characters."""
    words = re.sub(r"\([^)]*\)|\[[^\]]*\]", " ", name or "")
    words = re.split(r"\s[-–|:/]\s|\s*/\s*", words)[0]
    words = " ".join(words.split()).lower()
    return words if 3 <= len(words) <= 24 else None


def liked_items(stash):
    """[(kind, id, weight)] for every scene and image rated above 60 or with an O-count: rating/100 + 0.3 per O
    (up to five), the weights StashGifs uses for "what you like"."""
    rated = "{rating100: {value: 60, modifier: GREATER_THAN}}"
    loved = "{o_counter: {value: 0, modifier: GREATER_THAN}}"
    every = "filter: {per_page: -1}"
    data = stash.query(
        "{ ratedScenes: findScenes(" + every + ", scene_filter: " + rated + ") { scenes { id rating100 o_counter } } "
        "lovedScenes: findScenes(" + every + ", scene_filter: " + loved + ") { scenes { id rating100 o_counter } } "
        "ratedImages: findImages(" + every + ", image_filter: " + rated + ") { images { id rating100 o_counter } } "
        "lovedImages: findImages(" + every + ", image_filter: " + loved + ") { images { id rating100 o_counter } } }")
    out = {}
    for field, kind, rows in (("ratedScenes", "scene", "scenes"), ("lovedScenes", "scene", "scenes"),
                              ("ratedImages", "image", "images"), ("lovedImages", "image", "images")):
        for row in (data.get(field) or {}).get(rows) or []:
            weight = (row.get("rating100") or 0) / 100 + 0.3 * min(row.get("o_counter") or 0, 5)
            if weight > 0:
                out[(kind, str(row["id"]))] = weight
    return [(kind, item_id, weight) for (kind, item_id), weight in out.items()]


def for_you_vocabulary(stash):
    """The built-in visual words, then your tags that are used often enough, as plain words, each once."""
    tags = stash.query("{ findTags(filter: {per_page: -1}, tag_filter: {scene_count: {value: "
                       f"{FOR_YOU_TAG_MIN - 1}, modifier: GREATER_THAN}}, OR: {{marker_count: {{value: "
                       f"{FOR_YOU_TAG_MIN - 1}, modifier: GREATER_THAN}}}}}}) {{ tags {{ name }} }} }}")
    words = list(FOR_YOU_TERMS) + [tidy_term(t.get("name")) for t in tags["findTags"]["tags"]]
    return list(dict.fromkeys(w for w in words if w))


def term_vectors(conn, terms):
    """{term: unit vector} for the terms Immich ML has read, kept in <data>/search/terms.json so a word is read
    once per CLIP model. Reads at most FOR_YOU_MAX_ENCODE new words a call; what was read is kept even when Immich
    ML stops answering part way."""
    path = os.path.join(data_dir(conn), "search", "terms.json")
    try:
        with open(path) as f:
            stored = json.load(f)
    except (OSError, ValueError):
        stored = {}
    cache = stored.get("vectors", {}) if stored.get("model") == CLIP_MODEL else {}
    missing = [t for t in terms if t not in cache][:FOR_YOU_MAX_ENCODE]
    try:
        for term in missing:
            cache[term] = base64.b64encode(np.asarray(ml_text_vector(term), "<f2").tobytes()).decode()
    finally:
        if missing:
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path + ".part", "w") as f:
                json.dump({"model": CLIP_MODEL, "vectors": cache}, f)
            os.replace(path + ".part", path)
    return {t: np.frombuffer(base64.b64decode(cache[t]), "<f2").astype(np.float32) for t in terms if t in cache}


def liked_sample(index, liked, rng, size=FOR_YOU_SAMPLE):
    """[(unit vector, weight)] of up to `size` liked items that are in the index, picked at random, a better liked
    item more often. A scene's vector is the average of its frames."""
    rows = {}
    for n, key in enumerate(index.keys):
        kind, item_id, _ = search.parse_key(key)
        rows.setdefault((kind, item_id), []).append(n)
    found = [(rows[(kind, item_id)], weight) for kind, item_id, weight in liked if (kind, item_id) in rows]
    if len(found) > size:
        weights = np.array([weight for _, weight in found])
        found = [found[i] for i in rng.choice(len(found), size, replace=False, p=weights / weights.sum())]
    return [(unit(index.vectors[r].mean(axis=0)), weight) for r, weight in found]


def for_you(conn, args):
    """{limit?, seed?} -> {problem, terms: [{term, score}]}: words whose CLIP meaning is closest to the pictures you
    like and furthest from your library as a whole (score = word·liked − word·library), best first. The liked
    pictures are a random pick each call (FOR_YOU_SAMPLE, a better liked one more often), so the words vary; the same
    `seed` gives the same pick."""
    index = search.Index(np, data_dir(conn), CLIP_MODEL)
    if not len(index):
        return {"problem": "index_empty", "terms": []}
    stash = Stash(conn)
    liked = liked_sample(index, liked_items(stash), np.random.default_rng(args.get("seed")))
    if not liked:
        return {"problem": "nothing_liked", "terms": []}
    taste = unit(sum(vector * weight for vector, weight in liked))
    library = unit(index.vectors.mean(axis=0))
    try:
        vectors = term_vectors(conn, for_you_vocabulary(stash))
    except (urllib.error.URLError, TimeoutError, ConnectionError):
        return {"problem": "ml_unreachable", "terms": []}
    if not vectors:
        return {"problem": "ml_unreachable", "terms": []}
    names = list(vectors)
    matrix = np.stack([vectors[name] for name in names])
    scores = matrix @ taste - matrix @ library
    limit = int(args.get("limit") or FOR_YOU_LIMIT)
    return {"problem": None,
            "terms": [{"term": names[i], "score": round(float(scores[i]), 4)} for i in np.argsort(-scores)[:limit]]}


def ml_reachable():
    try:
        with urllib.request.urlopen(f"{ML_URL}/ping", timeout=5) as resp:
            return resp.status == 200
    except Exception:
        return False


def health(conn):
    if np is None:
        return {"problem": "needs_numpy", "ml_url": ML_URL, "performers": 0, "faces": 0, "built_at": None,
                "external": [], "people": 0, "version": VERSION, "capabilities": CAPABILITIES}
    gallery = Gallery(conn)
    with_face = [row for row in gallery.rows if row["face"]]
    performers = len({row["id"] for row in with_face if not is_folder_person(row["id"])})
    index = None
    try:
        index = load_index(Stash(conn), gallery)
    except Exception as e:
        log("w", f"people database unavailable: {e}")
    problem = None
    if not ml_reachable():
        problem = "ml_unreachable"
    elif not performers:
        problem = "gallery_empty"
    if not problem:
        start_update_if_due(conn)  # health is asked whenever StashGifs opens
    with auto_state(conn) as state:
        last = max(state.get("started_at") or 0, state.get("finished_at") or 0)
        auto = {"hours": AUTO_UPDATE_HOURS,
                "next_at": (last + AUTO_UPDATE_HOURS * 3600) if AUTO_UPDATE_HOURS > 0 else None}
    return {"problem": problem, "ml_url": ML_URL, "performers": performers, "faces": len(with_face),
            "built_at": gallery.updated_at or None, "external": people.summary(gallery.root, MODEL),
            "people": index.manifest["people"] if index else performers, "version": VERSION,
            "capabilities": CAPABILITIES, "search": search_health(conn), "auto_update": auto}


def main():
    global np
    payload = json.load(sys.stdin)
    conn, args = payload.get("server_connection") or {}, payload.get("args") or {}
    mode = args.get("mode", "health")
    try:
        configure(Stash(conn))
        if args.get("hookContext") is not None:  # before numpy: a bulk edit runs one hook per item
            print(json.dumps({"output": hook(conn)}))
            return
        np = people.ensure_numpy(data_dir(conn))
        if np is None and mode != "health":
            raise RuntimeError("numpy couldn't be installed (pip needs internet on the first run)")
        handlers = {"identify": lambda: identify(conn, args), "refresh": lambda: refresh(conn),
                    "health": lambda: health(conn), "index": lambda: build_search(conn),
                    "search": lambda: search_text(conn, args), "similar": lambda: similar(conn, args),
                    "for_you": lambda: for_you(conn, args),
                    "duplicates": lambda: {"groups": find_duplicates(conn)},
                    "tag_duplicates": lambda: tag_duplicates(conn)}
        if mode not in handlers:
            raise ValueError(f"unknown mode {mode}")
        print(json.dumps({"output": handlers[mode]()}))
    except Exception as e:
        print(json.dumps({"error": f"StashNet: {e}"}))


if __name__ == "__main__":
    main()
