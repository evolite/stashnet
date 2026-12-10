import json
"""Offline test of the StashNet plugin: settings, rebuild, identify, health, drop folder, premade databases.
Run: python3 tests/test_plugin.py (needs numpy)."""
import base64, json, math, os, random, shutil, sys, tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "stashnet"))
import numpy
import stashnet as sn
sn.np = numpy

random.seed(1)
D = 512
def unit(v):
    n = math.sqrt(sum(x * x for x in v)); return [x / n for x in v]
BASE = {n: unit([random.gauss(0, 1) for _ in range(D)]) for n in ["ann", "bea", "zed"]}
def face(n): return numpy.asarray(unit([b + random.gauss(0, 0.6) / math.sqrt(D) for b in BASE[n]]), numpy.float32)
def check(c, m): print(("PASS " if c else "FAIL ") + m); assert c, m

SETTINGS = {}
class FakeStash:
    def __init__(self, conn): pass
    def get(self, url): return url.split("/")[-2].encode()  # "image bytes" = performer id
    def query(self, q):
        assert "configuration" in q and sn.PLUGIN_ID in q
        return {"configuration": {"plugins": {sn.PLUGIN_ID: SETTINGS}}}
    def performers(self):
        return [{"id": "1", "name": "Ann", "image_path": "http://s/performer/1/image?t=a"},
                {"id": "2", "name": "Bea", "image_path": "http://s/performer/2/image?t=b"}]
    def tagged_items(self): raise AssertionError("scene learning must be skipped when skipSceneLearning is set")

WHO = {b"1": "ann", b"2": "bea"}
def fake_ml(image, min_score=0.7):
    name = WHO.get(image) or image.decode()
    return [([0, 0, 200, 200, 40000, 0.95], face(name))]
sn.Stash, sn.ml_faces, sn.upscale_small, sn.ml_reachable = FakeStash, fake_ml, (lambda b: b), (lambda: True)
DEFAULTS = (sn.ML_URL, sn.MODEL, sn.MATCH_THRESHOLD, sn.WORKERS, sn.LEARN_FROM_SCENES)
def reset():
    sn.ML_URL, sn.MODEL, sn.MATCH_THRESHOLD, sn.WORKERS, sn.LEARN_FROM_SCENES = DEFAULTS
    sn.MATCH_THRESHOLD_CLIP = DEFAULTS[2]

# settings: empty settings keep env/defaults; set values override them
reset(); SETTINGS.clear(); sn.configure(FakeStash({}))
check((sn.ML_URL, sn.MODEL, sn.WORKERS) == (DEFAULTS[0], DEFAULTS[1], DEFAULTS[3]), "empty settings keep env/defaults")
SETTINGS.update(mlUrl=" http://gpu-box:3003/ ", matchThreshold=0.4, workers=5, skipSceneLearning=True, faceModel="antelopev2")
sn.configure(FakeStash({}))
check(sn.ML_URL == "http://gpu-box:3003" and sn.MATCH_THRESHOLD == sn.MATCH_THRESHOLD_CLIP == 0.4 and sn.WORKERS == 5,
      "plugin settings override env (address trimmed, threshold for single and clip)")
check(sn.MODEL == DEFAULTS[1] and sn.LEARN_FROM_SCENES is False, "the face model is fixed (a faceModel setting is ignored); skipSceneLearning applies")
class Broken(FakeStash):
    def query(self, q): raise RuntimeError("no session")
reset(); sn.configure(Broken({})); check(sn.ML_URL == DEFAULTS[0], "unreadable settings fall back to env")

tmp = tempfile.mkdtemp(); conn = {"Dir": tmp}; d = sn.data_dir(conn)

# rebuild (profile pictures only), health, identify
SETTINGS.clear(); SETTINGS.update(skipSceneLearning=True); reset(); sn.configure(FakeStash({}))
check(sn.health(conn)["problem"] == "gallery_empty", "health: empty gallery reported")
r = sn.refresh(conn)
check(r["performers"] == 2 and r["new"] == 0, f"rebuild learned 2 profile faces, no scene mining ({r})")
h = sn.health(conn)
check(h["problem"] is None and h["performers"] == 2 and h["version"] == sn.VERSION, "health: ready, with version")
img = lambda n: base64.b64encode(n.encode()).decode()
m = sn.identify(conn, {"image": img("ann"), "exclude_ids": []})["faces"][0]["matches"]
check(m and m[0]["name"] == "Ann" and m[0]["local"] is True, f"identify finds Ann ({m[:1]})")
m = sn.identify(conn, {"image": img("ann"), "exclude_ids": ["1"]})["faces"][0]["matches"]
check(all(x["id"] != "1" for x in m), "performers already on the post are excluded")
m = sn.identify(conn, {"image": img("zed"), "exclude_ids": []})["faces"][0]["matches"]
check(m == [], "a stranger matches nobody")
check(os.path.exists(os.path.join(d, "index", "manifest.json")), "rebuild also built the people database")
_idx = json.load(open(os.path.join(d, "index", "manifest.json")))
check(_idx["local"] == 2, f"the people database built during a rebuild holds the new gallery's performers ({_idx['local']})")

# faces/ drop folder: a folder named after a performer adds to her faces, any other name is a new person
for folder, photo, who in [("ann", "beach.jpg", "ann"), ("Zed Person", "1.png", "zed"), ("Zed Person", "notes.txt", "zed")]:
    os.makedirs(os.path.join(d, "faces", folder), exist_ok=True)
    open(os.path.join(d, "faces", folder, photo), "wb").write(who.encode())
_reads = []
sn.ml_faces = lambda image, min_score=0.7: (_reads.append(image), fake_ml(image, min_score))[1]
sn.refresh(conn)
rows = [json.loads(l) for l in open(os.path.join(d, "gallery", "entries.jsonl"))]
check(sum(1 for r in rows if r["id"] == "1") == 2 and any(r["source"] == "folder" and r["id"] == "1" for r in rows),
      "a faces/ folder named after a performer (case ignored) adds to her faces")
check(sorted(_reads) == [b"ann", b"zed"], f"only the two photos were read, not notes.txt ({_reads})")
check(sn.health(conn)["performers"] == 2, "folder people aren't counted as your performers")
m = sn.identify(conn, {"image": img("zed"), "exclude_ids": []})["faces"][0]["matches"]
check(m and m[0]["name"] == "Zed Person" and m[0]["local"] is False and m[0]["stash_ids"] == []
      and m[0]["id"] == "person:folder:Zed Person", f"a folder with a new name is suggested as a new person ({m[:1]})")
_reads.clear(); sn.refresh(conn)
check(_reads == [b"1", b"2"] or _reads == [], f"an unchanged folder isn't read again ({_reads})")
shutil.rmtree(os.path.join(d, "faces")); sn.ml_faces = fake_ml; sn.refresh(conn)

# clip frames are fetched in one round, whatever the rebuild worker count is
import threading, time as _time
_live, _peak, _lock = [0], [0], threading.Lock()
def _slow_extract(path, seconds):
    with _lock:
        _live[0] += 1; _peak[0] = max(_peak[0], _live[0])
    _time.sleep(0.05)
    with _lock:
        _live[0] -= 1
    raise RuntimeError("no frame")
_orig_extract, _orig_workers = sn.extract_frame, sn.WORKERS
sn.extract_frame, sn.WORKERS = _slow_extract, 1
sn.clip_faces(None, [("/v.mp4", t) for t in range(7)])
sn.extract_frame, sn.WORKERS = _orig_extract, _orig_workers
check(_peak[0] == 7, f"identify reads all 7 clip frames at once, independent of the rebuild's WORKERS (peak {_peak[0]})")

# learning from tagged content: a solo scene of Ann adds a verified face of hers
class MiningStash(FakeStash):
    def tagged_items(self): return [("scene:7", ["1"], [("http://s/frame/ann/0", None), ("http://s/frame/zed/1", None)])]
SETTINGS.clear(); reset(); sn.configure(FakeStash({})); sn.Stash = MiningStash
r = sn.refresh(conn)
rows = [json.loads(l) for l in open(os.path.join(d, "gallery", "entries.jsonl"))]
mined = [x for x in rows if x["source"] == "mined"]
check(r["new"] == 1 and len(mined) == 1 and mined[0]["id"] == "1", f"a tagged scene teaches Ann's face, not the stranger's ({r})")
check(sn.refresh(conn)["new"] == 0, "an examined scene isn't read again")
sn.Stash = FakeStash; SETTINGS.update(skipSceneLearning=True); sn.configure(FakeStash({}))

# the gallery is a source folder like any external database
_g = json.load(open(os.path.join(d, "gallery", "manifest.json")))
_c = [json.loads(l) for l in open(os.path.join(d, "gallery", "centroids.jsonl"))]
check(_g["format"] == 1 and _g["site"] == "local" and [c["id"] for c in _c] == ["1", "2"]
      and os.path.getsize(os.path.join(d, "gallery", "vectors.f16")) == _g["faces"] * _g["dim"] * 2,
      f"the gallery is stored in the external database format ({_g})")

# without numpy, health names the problem
sn.np = None
check(sn.health(conn)["problem"] == "needs_numpy", "no numpy: needs_numpy reported")
sn.np = numpy
shutil.rmtree(tmp)

# premade databases: downloaded from a URL into external/, again only when changed
import http.server, threading, zipfile, functools
srv_dir = tempfile.mkdtemp()
def make_zip(name, model="buffalo_l", evil=False):
    with zipfile.ZipFile(os.path.join(srv_dir, name), "w") as z:
        z.writestr("db/manifest.json", json.dumps({"format": 1, "model": model, "dim": 512, "site": "shared-db",
                                                   "performers": 1, "faces": 1, "updated_at": 0}))
        z.writestr("db/centroids.jsonl", json.dumps({"id": "z1", "name": "Zed", "offset": 0, "count": 1}) + "\n")
        z.writestr("db/vectors.f16", b"\0" * 1024)
        if evil:
            z.writestr("db/../../escape.txt", b"x")
make_zip("good.zip"); make_zip("other.zip", model="antelopev2"); make_zip("evil.zip", evil=True)
handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=srv_dir)
handler.log_message = lambda *a: None
httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
threading.Thread(target=httpd.serve_forever, daemon=True).start()
base = f"http://127.0.0.1:{httpd.server_port}"
root = tempfile.mkdtemp(); os.makedirs(os.path.join(root, "external"))
check(sn.download_databases(root, [f"{base}/good.zip"]) == 1
      and os.path.exists(os.path.join(root, "external", "shared-db", "manifest.json")), "a premade database is downloaded into external/")
check(sn.download_databases(root, [f"{base}/good.zip"]) == 0, "an unchanged database isn't downloaded again")
check(sn.download_databases(root, [f"{base}/other.zip"]) == 0, "a database made with another model is refused")
sn.download_databases(root, [f"{base}/evil.zip"])
check(not os.path.exists(os.path.join(root, "escape.txt")) and not os.path.exists(os.path.join(os.path.dirname(root), "escape.txt")),
      "files can't escape the database folder")
check(sn.download_databases(root, [f"{base}/missing.zip"]) == 0, "a missing database is skipped")
httpd.shutdown()

# identify: frames come from around the moment on screen, and that frame counts double
class _OneFile:
    def query(self, q):
        return {"findScene": {"files": [{"path": "/v.mp4", "duration": 600.0}]}}
around = [t for _, t in sn.clip_frames(_OneFile(), {"type": "scene", "id": "1", "start": 100, "end": 200, "at": 150})]
check(len(around) == sn.CLIP_FRAMES - 1 and min(around) >= 144 and max(around) <= 156, f"frames sit around the moment on screen: {around}")
edge = [t for _, t in sn.clip_frames(_OneFile(), {"type": "scene", "id": "1", "start": 100, "end": 200, "at": 101})]
check(min(edge) >= 100 and max(edge) <= 112, f"the window stays inside the played range: {edge}")
spread = [t for _, t in sn.clip_frames(_OneFile(), {"type": "scene", "id": "1", "start": 100, "end": 200})]
check(min(spread) < 110 and max(spread) > 190, f"without a moment, frames spread over the range: {spread}")
outside = [t for _, t in sn.clip_frames(_OneFile(), {"type": "scene", "id": "1", "start": 100, "end": 200, "at": 500})]
check(outside == spread, "a moment outside the range is ignored")

import people as _people
_idx = _people.Index.__new__(_people.Index)
_idx.np = numpy
_idx.lines = ["a", "b"]
_idx.centroids = numpy.eye(2, dtype=numpy.float32)
_fa, _fb = [([0, 0, 1, 1, 0.9], numpy.array([1, 0], numpy.float32))], [([0, 0, 1, 1, 0.9], numpy.array([0, 1], numpy.float32))]
_s = _idx.score([_fa, _fb, []], [2, 1, 1])
check(abs(_s[0] - 2 / 3) < 1e-6 and abs(_s[1] - 1 / 3) < 1e-6, f"the weighted frame counts double, empty frames don't count: {_s}")

# identify without an image: frames come from the item's own file; a Stash link works as the item
check(sn.parse_item("http://stash:9999/scenes/123?t=312") == {"type": "scene", "id": "123", "at": 312.0}
      and sn.parse_item("/images/45") == {"type": "image", "id": "45"} and sn.parse_item("nope") == {},
      "Stash links are read as items")
class ItemStash(FakeStash):
    def query(self, q):
        if "findScene(" in q:
            return {"findScene": {"files": [{"path": "/v.mp4", "duration": 600.0}]}}
        if "findImage(" in q:
            return {"findImage": {"visual_files": [{"path": "/still.jpg"}]}}
        return super().query(q)
reads = []
def _extract(path, seconds):
    reads.append((path, seconds)); return b"1"  # every frame shows Ann
tmp = tempfile.mkdtemp(); conn = {"Dir": tmp}
SETTINGS.clear(); SETTINGS.update(skipSceneLearning=True); reset(); sn.configure(FakeStash({}))
sn.refresh(conn)
sn.Stash, sn.extract_frame = ItemStash, _extract
r = sn.identify(conn, {"item": "http://stash:9999/scenes/9?t=300"})
check(len(reads) == sn.CLIP_FRAMES and all(294 <= t <= 306 for _, t in reads) and r["frames"] == sn.CLIP_FRAMES
      and r["faces"][0]["box"] == [] and r["faces"][0]["matches"][0]["name"] == "Ann",
      f"a scene link alone reads CLIP_FRAMES frames around t and finds Ann ({reads}, {r})")
reads.clear()
r = sn.identify(conn, {"item": {"type": "image", "id": "4"}})
check(reads == [("/still.jpg", None)] and r["faces"][0]["matches"][0]["name"] == "Ann", "a still image is read from its file")
try:
    sn.identify(conn, {}); check(False, "identify without image or item fails")
except ValueError:
    check(True, "identify without image or item fails")
sn.Stash, sn.extract_frame = FakeStash, _orig_extract

# identify: each face on screen is scored on its own track, so someone else filling the other frames can't win
_saved = (sn.ml_faces, sn.clip_faces, sn.clip_frames)
_box_a, _box_b = [0, 0, 200, 200, 40000, 0.95], [300, 0, 400, 100, 10000, 0.9]
sn.ml_faces = lambda image, min_score=0.7: [(_box_a, face("ann"))]
sn.clip_faces = lambda stash, targets: [[(_box_b, face("bea"))]] * 7
sn.clip_frames = lambda stash, item: [("/v.mp4", t) for t in range(7)]
r = sn.identify(conn, {"image": "eA==", "item": {"type": "scene", "id": "1"}})
check(len(r["faces"]) == 1 and r["faces"][0]["box"] == _box_a[:4] and r["faces"][0]["matches"][0]["name"] == "Ann",
      f"Ann on screen stays Ann although Bea fills the other frames ({[m['name'] for m in r['faces'][0]['matches']]})")
check(all(m["name"] != "Bea" for m in r["faces"][0]["matches"]), "Bea, who isn't on screen, isn't suggested for Ann's face")
sn.ml_faces = lambda image, min_score=0.7: [(_box_b, face("bea")), (_box_a, face("ann"))]
sn.clip_faces = lambda stash, targets: [[(_box_b, face("bea")), (_box_a, face("ann"))]] * 7
r = sn.identify(conn, {"image": "eA==", "item": {"type": "scene", "id": "1"}})
check([f["matches"][0]["name"] for f in r["faces"]] == ["Ann", "Bea"] and r["faces"][0]["box"] == _box_a[:4],
      "two people on screen: one entry each, biggest face first, each with its own box")
sn.ml_faces = lambda image, min_score=0.7: []
r = sn.identify(conn, {"image": "eA==", "item": {"type": "scene", "id": "1"}})
check(r["faces"][0]["box"] == [] and r["faces"][0]["matches"][0]["name"] == "Bea", "no face on screen: the clip's faces are pooled, without a box")
sn.ml_faces, sn.clip_faces, sn.clip_frames = _saved
shutil.rmtree(tmp)

# external sources: only fetched while Stash is connected to the site (Settings > Metadata Providers)
class BoxStash:
    def __init__(self, boxes, valid): self.boxes, self.valid, self.checked = boxes, valid, []
    def query(self, q, variables=None):
        if "stashBoxes" in q:
            return {"configuration": {"general": {"stashBoxes": self.boxes}}}
        self.checked.append(variables["i"]["endpoint"])
        return {"validateStashBoxCredentials": {"valid": variables["i"]["endpoint"] in self.valid, "status": ""}}
boxes = [{"endpoint": "https://stashdb.org/graphql", "api_key": "k1", "name": "StashDB"},
         {"endpoint": "https://fansdb.cc/graphql", "api_key": "bad", "name": "FansDB"},
         {"endpoint": "https://theporndb.net/graphql", "api_key": "k3", "name": "TPDB"}]
bs = BoxStash(boxes, {"https://stashdb.org/graphql"})
check(sn.connected_sites(bs, ["stashdb.org", "fansdb.cc"]) == {"stashdb.org"}, "a site counts as connected only when Stash validates its key")
check("https://theporndb.net/graphql" not in bs.checked, "other metadata providers aren't checked")
check(sn.connected_sites(BoxStash([], set()), ["stashdb.org"]) == set(), "no metadata provider: not connected")
root = tempfile.mkdtemp(); os.makedirs(os.path.join(root, "external", "fansdb.cc"))
open(os.path.join(root, "external", "fansdb.cc", "manifest.json"), "w").write("{}")
json.dump({"fansdb.cc": "old"}, open(os.path.join(root, "external", ".sources.json"), "w"))
_api = sn.SOURCE_API; sn.SOURCE_API = "http://127.0.0.1:9"  # nothing listens: any download attempt would fail loudly
check(sn.subscribe(root, ["fansdb.cc"], set()) == 0 and os.path.exists(os.path.join(root, "external", "fansdb.cc", "manifest.json")),
      "not connected: nothing is fetched and the copy you have is kept")
check(sn.subscribe(root, [], set()) == 0 and not os.path.exists(os.path.join(root, "external", "fansdb.cc")),
      "turned off: the source is removed")
sn.SOURCE_API = _api
shutil.rmtree(root)

# auto-update: hooks note edits the gallery should learn and queue "Update face gallery" at most every N hours
class TaskStash:
    queued = []
    def __init__(self, conn): pass
    def query(self, q, variables=None):
        if "runPluginTask" in q:
            TaskStash.queued.append(variables["t"]); return {"runPluginTask": "1"}
        return {"configuration": {"plugins": {sn.PLUGIN_ID: SETTINGS}}}
_stash, _hours = sn.Stash, sn.AUTO_UPDATE_HOURS; sn.Stash = TaskStash
tmp = tempfile.mkdtemp(); conn = {"Dir": tmp}
tagged = {"type": "Scene.Update.Post", "id": 5, "inputFields": ["id", "performer_ids"]}
sn.AUTO_UPDATE_HOURS = 0
check(sn.hook(conn, tagged) == {"queued": False} and not TaskStash.queued, "off by default: a hook does nothing")
sn.AUTO_UPDATE_HOURS = 6
check(sn.face_change({"type": "Performer.Create.Post"}) and sn.face_change({"type": "Performer.Update.Post", "inputFields": ["image"]})
      and sn.face_change({"type": "Image.Update.Post", "inputFields": ["performer_ids"]}), "new performer, new picture, tagged item: something to learn")
check(not sn.face_change({"type": "Performer.Update.Post", "inputFields": ["rating100"]})
      and not sn.face_change({"type": "Scene.Update.Post", "inputFields": ["tag_ids"]}), "other edits are ignored")
check(sn.hook(conn, {"type": "Scene.Update.Post", "inputFields": ["tag_ids"]}) == {"queued": False}
      and not os.path.exists(os.path.join(sn.data_dir(conn), "auto_update.json")), "an ignored edit doesn't mark anything")
check(sn.hook(conn, tagged) == {"queued": True} and TaskStash.queued == [sn.FACE_TASK], "first change: the update is queued")
check(sn.hook(conn, tagged) == {"queued": False} and len(TaskStash.queued) == 1, "queued or running: not queued again")
with sn.auto_state(conn) as st: st.update(started_at=st["started_at"] - 3600, finished_at=st["started_at"] - 3600 + 60)
check(sn.hook(conn, tagged) == {"queued": False} and len(TaskStash.queued) == 1, "within N hours of the last update: waits")
with sn.auto_state(conn) as st:
    check(st["changed_at"], "the change is remembered while waiting")
    st.update(started_at=st["started_at"] - 6 * 3600, finished_at=st["finished_at"] - 6 * 3600)
SETTINGS.clear(); SETTINGS["autoUpdateHours"] = 6; sn.configure(TaskStash({}))
check(sn.AUTO_UPDATE_HOURS == 6, "autoUpdateHours setting is read")
check(sn.start_update_if_due(conn) and len(TaskStash.queued) == 2, "N hours later something else (health) starts the waiting update")
_upd = sn.update_gallery; sn.update_gallery = lambda c: {"ok": 1}
sn.refresh(conn)
with sn.auto_state(conn) as st:
    check(st["changed_at"] is None and st["finished_at"] >= st["started_at"], "a finished update clears the change")
check(not sn.start_update_if_due(conn), "nothing changed since: nothing to do")
def failing(c): raise RuntimeError("ml down")
sn.update_gallery = failing
sn.hook(conn, tagged)
try: sn.refresh(conn)
except RuntimeError: pass
with sn.auto_state(conn) as st:
    check(st["changed_at"] and st["finished_at"] >= st["started_at"], "a failed update keeps the change for the next try")
sn.update_gallery, sn.Stash, sn.AUTO_UPDATE_HOURS = _upd, _stash, _hours
SETTINGS.clear(); shutil.rmtree(tmp)
