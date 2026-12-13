import time
import json
"""Offline test of the StashNet plugin: settings, rebuild, identify, health, drop folder, premade databases.
Run: python3 tests/test_plugin.py (needs numpy)."""
import base64, json, math, os, random, shutil, sys, tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "stashnet"))
import numpy
import stashnet as sn
REAL_STASH = sn.Stash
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
        assert "configuration" in q
        assert sn.PLUGIN_ID in q
        return {"configuration": {"plugins": {sn.PLUGIN_ID: SETTINGS}}}
    def performers(self):
        return [{"id": "1", "name": "Ann", "image_path": "http://s/performer/1/image?t=a", "gender": "FEMALE"},
                {"id": "2", "name": "Bea", "image_path": "http://s/performer/2/image?t=b"}]
    def tagged_items(self, previews=True): raise AssertionError("scene learning must be skipped when LEARN_FROM_SCENES is off")

WHO = {b"1": "ann", b"2": "bea"}
def fake_ml(image, min_score=0.7):
    name = WHO.get(image) or image.decode()
    return [([0, 0, 200, 200, 40000, 0.95], face(name))]
sn.Stash, sn.ml_faces, sn.upscale_small, sn.ml_reachable = FakeStash, fake_ml, (lambda b: b), (lambda: True)
DEFAULTS = (sn.ML_URL, sn.MODEL, sn.MATCH_THRESHOLD, sn.WORKERS, sn.LEARN_FROM_SCENES)
def reset():
    sn.ML_URL, sn.MODEL, sn.MATCH_THRESHOLD, sn.WORKERS, sn.LEARN_FROM_SCENES = DEFAULTS
    sn.FACE_LEARNING = "all"  # these tests learn faces; a new install reads nothing until one is chosen
    sn.VISUAL_SEARCH, sn.READ_TEXT_CHOSEN, sn.READ_TEXT = None, False, False
    sn.MATCH_THRESHOLD_CLIP = DEFAULTS[2]

# settings: empty settings keep env/defaults; set values override them
reset(); SETTINGS.clear(); sn.configure(FakeStash({}))
check((sn.ML_URL, sn.MODEL, sn.WORKERS) == (DEFAULTS[0], DEFAULTS[1], DEFAULTS[3]), "empty settings keep env/defaults")
SETTINGS.update(mlUrl=" http://gpu-box:3003/ ", matchThreshold=0.4, workers=5, skipSceneLearning=True, faceModel="antelopev2")
sn.configure(FakeStash({}))
check(sn.ML_URL == "http://gpu-box:3003" and sn.MATCH_THRESHOLD == sn.MATCH_THRESHOLD_CLIP == 0.4 and sn.WORKERS == 5,
      "plugin settings override env (address trimmed, threshold for single and clip)")
check(sn.MODEL == DEFAULTS[1] and sn.LEARN_FROM_SCENES is True, "the face model is fixed and faces are always learned from scenes (old faceModel and skipSceneLearning settings are ignored)")
half = max(1, sn.available_cpus() // 2)
cg = tempfile.mkdtemp()
check(sn.cpu_limit(cg) is None, "no cgroup files: no limit")
open(os.path.join(cg, "cpu.max"), "w").write("max 100000\n")
check(sn.cpu_limit(cg) is None, "cgroup v2 without a quota: no limit")
open(os.path.join(cg, "cpu.max"), "w").write("250000 100000\n")
check(sn.cpu_limit(cg) == 3, "docker --cpus 2.5 counts as 3 cores")
os.remove(os.path.join(cg, "cpu.max")); os.makedirs(os.path.join(cg, "cpu"))
open(os.path.join(cg, "cpu", "cpu.cfs_quota_us"), "w").write("400000")
open(os.path.join(cg, "cpu", "cpu.cfs_period_us"), "w").write("100000")
check(sn.cpu_limit(cg) == 4, "cgroup v1 quota is read too")
shutil.rmtree(cg)
check(DEFAULTS[3] == half or "FACE_WORKERS" in os.environ, f"workers default to half the CPU cores ({DEFAULTS[3]})")
SETTINGS.update(workers=0); sn.configure(FakeStash({}))
check(sn.WORKERS == half and sn.worker_count("3") == 3, "workers 0 is half the CPU cores, any other number is itself")
class Broken(FakeStash):
    def query(self, q): raise RuntimeError("no session")
reset(); sn.configure(Broken({})); check(sn.ML_URL == DEFAULTS[0], "unreadable settings fall back to env")

tmp = tempfile.mkdtemp(); conn = {"Dir": tmp}; d = sn.data_dir(conn)

# rebuild (profile pictures only), health, identify
SETTINGS.clear(); reset(); sn.configure(FakeStash({})); sn.LEARN_FROM_SCENES = False
check(sn.health(conn)["faces"]["problem"] == "gallery_empty", "health: empty gallery reported")
only = {"Dir": tempfile.mkdtemp()}  # no performers of your own, one external database
source = os.path.join(sn.data_dir(only), "external", "my-db"); os.makedirs(source)
numpy.asarray(BASE["ann"], "<f2").tofile(f"{source}/vectors.f16")
open(f"{source}/centroids.jsonl", "w").write(json.dumps({"id": "g1", "name": "Gus", "offset": 0, "count": 1}) + "\n")
json.dump({"format": 1, "model": sn.MODEL, "dim": D, "site": "my-db", "performers": 1, "faces": 1,
           "updated_at": 0}, open(f"{source}/manifest.json", "w"))
state = sn.health(only)
check((state["faces"]["problem"], state["search"]["problem"]) == (None, "index_empty"),
      f"external databases alone are enough for faces ({state['faces']['problem']}, {state['search']['problem']})")
r = sn.refresh(conn)
check(r["performers"] == 2 and r["new"] == 0, f"rebuild learned 2 profile faces, no scene mining ({r})")
h = sn.health(conn)
check(h["faces"]["problem"] is None and h["faces"]["performers"] == 2 and (h["api"], h["version"]) == (1, sn.VERSION),
      "health: ready, with version")
check("update_faces" in h["capabilities"], "health: lists what callers can rely on")
img = lambda n: base64.b64encode(n.encode()).decode()
m = sn.identify(conn, {"image": img("ann"), "exclude_ids": []})["faces"][0]["matches"]
check(m and m[0]["name"] == "Ann" and m[0]["local"] is True, f"identify finds Ann ({m[:1]})")
m = sn.identify(conn, {"image": img("ann"), "exclude_ids": ["1"]})["faces"][0]["matches"]
check(all(x["id"] != "1" for x in m), "performers already on the post are excluded")
m = sn.identify(conn, {"image": img("zed"), "exclude_ids": []})["faces"][0]["matches"]
check(m == [], "a stranger matches nobody")
m = sn.identify(conn, {"image": img("ann"), "genders": ["male"]})["faces"][0]["matches"]
check(all(x["id"] != "1" for x in m), "genders: Ann (FEMALE) isn't suggested when only MALE is asked for")
m = sn.identify(conn, {"image": img("ann"), "genders": "female, Non Binary"})["faces"][0]["matches"]
check(m and m[0]["id"] == "1", "genders: any case and spacing, and Ann is suggested when FEMALE is asked for")
m = sn.identify(conn, {"image": img("bea"), "genders": ["MALE"]})["faces"][0]["matches"]
check(m and m[0]["id"] == "2", "genders: Bea has no gender set, so she's always suggested")
SETTINGS["suggestGenders"] = "MALE"; sn.configure(FakeStash({}))
m = sn.identify(conn, {"image": img("ann")})["faces"][0]["matches"]
check(all(x["id"] != "1" for x in m), "the Suggest genders setting filters too")
m = sn.identify(conn, {"image": img("ann"), "genders": ["FEMALE"]})["faces"][0]["matches"]
check(m and m[0]["id"] == "1", "a caller's genders override the setting")
del SETTINGS["suggestGenders"]; sn.SUGGEST_GENDERS = set()
try:
    sn.identify(conn, {"image": img("ann"), "genders": ["robot"]}); check(False, "an unknown gender is refused")
except ValueError:
    check(True, "an unknown gender is refused")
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
check(sn.health(conn)["faces"]["performers"] == 2, "folder people aren't counted as your performers")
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
sn.clip_faces([("/v.mp4", t) for t in range(7)])
sn.extract_frame, sn.WORKERS = _orig_extract, _orig_workers
check(_peak[0] == 7, f"identify reads all 7 clip frames at once, independent of the rebuild's WORKERS (peak {_peak[0]})")

# learning from tagged content: a solo scene of Ann adds a verified face of hers
class MiningStash(FakeStash):
    def tagged_items(self, previews=True): return [("scene:7", ["1"], [("http://s/frame/ann/0", None), ("http://s/frame/zed/1", None)])]
SETTINGS.clear(); reset(); sn.configure(FakeStash({})); sn.Stash = MiningStash
r = sn.refresh(conn)
rows = [json.loads(l) for l in open(os.path.join(d, "gallery", "entries.jsonl"))]
mined = [x for x in rows if x["source"] == "mined"]
check(r["new"] == 1 and len(mined) == 1 and mined[0]["id"] == "1", f"a tagged scene teaches Ann's face, not the stranger's ({r})")
check(sn.refresh(conn)["new"] == 0, "an examined scene isn't read again")
sn.Stash = FakeStash; sn.configure(FakeStash({})); sn.LEARN_FROM_SCENES = False

# Face learning: one (one item per performer, a scene first, solo first), databases (nothing read), or not chosen
sn.FACE_LEARNING = ""
check(sn.learning(d) == "all" and sn.learning(tempfile.mkdtemp()) is None,
      "not chosen: all where faces were learned before, else nothing is read")
SETTINGS.clear(); reset(); SETTINGS["faceLearning"] = " One "; sn.configure(FakeStash({}))
check(sn.FACE_LEARNING == "one" and sn.learning(d) == "one", "the faceLearning setting is read, case and spaces ignored")
SETTINGS["faceLearning"] = "some"; sn.configure(FakeStash({}))
check(sn.FACE_LEARNING == "one", "an unknown faceLearning value keeps the last one")
_items = [("image:1", ["1"], []), ("scene:2", ["1", "2"], []), ("scene:3", ["1"], []), ("image:4", ["1"], [])]
check([c[0] for c in sn.items_for("1", _items, {"1": [1]}, set(), "one")] == ["scene:3"],
      "one: a single item, a scene where she's alone first")
check([c[0] for c in sn.items_for("1", _items[:1] + _items[3:], {"1": [1]}, set(), "one")] in (["image:1"], ["image:4"]),
      "one: an image when she's in no scene")
check(sn.items_for("1", _items, {"1": [1]}, {"image:1"}, "one") == [], "one: nothing more once an item was read for her")
check(len(sn.items_for("1", _items, {"1": [1]}, set())) == 4, "all: every item within the caps")
check(len(sn.items_for("1", _items, {"1": [1]}, set(), "previews")) == 4, "previews: every item within the caps, as all")
check(sn.items_for("1", _items, {"1": [1]}, {"scene:3" + sn.PREVIEW_MARK}, "one") == [],
      "an item read from Stash's previews counts as read for one")
check("scene:3" in [c[0] for c in sn.items_for("1", _items, {"1": [1]}, {"scene:3" + sn.PREVIEW_MARK}, "all")]
      and "scene:3" not in [c[0] for c in sn.items_for("1", _items, {"1": [1]}, {"scene:3" + sn.PREVIEW_MARK}, "previews")],
      "all, full size, reads again what was read from previews; previews doesn't")
SETTINGS["faceLearning"] = "databases"; sn.configure(FakeStash({})); sn.Stash = FakeStash; sn.LEARN_FROM_SCENES = True
_before = open(os.path.join(d, "gallery", "entries.jsonl")).read()
_reads.clear(); sn.ml_faces = lambda image, min_score=0.7: (_reads.append(image), fake_ml(image, min_score))[1]
sn.ml_reachable = lambda: False
r = sn.refresh(conn)
check(_reads == [] and r["new"] == 0 and r["performers"] == 2, f"databases: nothing read, not even the ML server needed ({r})")
check(open(os.path.join(d, "gallery", "entries.jsonl")).read() == _before, "databases: faces learned before are kept")
check(sn.health(conn)["faces"]["learning"] == "databases", "health says how faces are learned")
sn.FACE_LEARNING = ""; _fresh = {"Dir": tempfile.mkdtemp()}; _reads.clear()
r = sn.refresh(_fresh)
check(_reads == [] and r["performers"] == 0 and sn.health(_fresh)["faces"]["learning"] is None,
      "not chosen, nothing learned before: the update reads nothing, and health says no choice is made")
sn.FACE_LEARNING = "databases"
_bare = {"Dir": tempfile.mkdtemp()}
check(sn.FACE_TASK not in sn.ever_run(_bare), "databases: no face database yet, nothing for auto-update to keep up to date")
os.makedirs(os.path.join(sn.data_dir(_bare), "external", "stashdb.org"))
check(sn.FACE_TASK in sn.ever_run(_bare), "databases: a face database added is enough for auto-update to keep it up to date")
sn.ml_faces, sn.ml_reachable = fake_ml, (lambda: True)
SETTINGS.clear(); reset(); sn.configure(FakeStash({})); sn.LEARN_FROM_SCENES = False

# features: Faces, Visual search and Text reading are chosen on Tools → StashNet; one that's off reads nothing
_new = tempfile.mkdtemp()
sn.FACE_LEARNING = ""
check(sn.features(_new) == {"faces": None, "search": None, "text": None}, "a new install has no feature chosen")
os.makedirs(os.path.join(_new, "search")); open(os.path.join(_new, "search", "manifest.json"), "w").write("{}")
check(sn.features(_new) == {"faces": None, "search": "all", "text": False},
      "a search index from before: Visual search on, Text reading as its setting was (off)")
SETTINGS.clear(); reset(); SETTINGS.update(visualSearch=False, readText=True, faceLearning="off"); sn.configure(FakeStash({}))
sn.apply_features(_new)
check(sn.features(_new) == {"faces": "off", "search": False, "text": "files"} and sn.READ_TEXT == "files",
      "Text reading stays on with Visual search off: it has its own task")
check(sn.text_feature(_new) == "files" and sn.feature_off(_new, "text") is None and sn.feature_off(_new, "studio") is None,
      "text_feature with search off: Text reading as chosen; the text and studio modes aren't turned off")
check(sn.feature_off(_new, "identify") == "faces_off" and sn.feature_off(_new, "similar") == "search_off"
      and sn.feature_off(_new, "health") is None, "a mode of a feature that's off answers why")
check(sn.empty_answer("identify", {}, "faces_off") == {"problem": "faces_off", "faces": [], "frames": 0},
      "identify with Faces off: an empty answer that says so")
_reads.clear(); sn.ml_faces = lambda image, min_score=0.7: (_reads.append(image), fake_ml(image, min_score))[1]
r = sn.refresh(conn)
check(_reads == [] and r["new"] == 0, f"Faces off: the update reads nothing ({r})")
check(sn.build_search(conn) == {"off": True}, "Visual search off: the update reads nothing")
check(sn.ever_run(conn) == [], "auto-update runs no feature that's off")
SETTINGS.update(visualSearch=True, readText=True); sn.configure(FakeStash({})); sn.apply_features(_new)
check(sn.features(_new)["text"] == "files" and sn.READ_TEXT == "files", "Text reading on (true) reads the files")
SETTINGS.update(readText="previews"); sn.configure(FakeStash({})); sn.apply_features(_new)
check(sn.features(_new)["text"] == "previews", "Text reading from Stash's previews")
check([sn.text_choice(v) for v in (True, "files", " Previews ", False, "nope")] == ["files", "files", "previews", False, False],
      "readText: true or files, previews, else off")

class _TextStash:
    def query(self, q):
        return {"findScenes": {"scenes": [
                    {"id": "1", "paths": {"preview": "http://s/p1.mp4"}, "files": [{"path": "/v/1.mp4", "duration": 600, "size": 5}]}]},
                "findImages": {"images": [
                    {"id": "2", "paths": {"thumbnail": "http://s/t2.jpg"}, "visual_files": [{"path": "/i/2.jpg", "size": 3}]},
                    {"id": "3", "paths": {"thumbnail": "http://s/t3.jpg"}, "visual_files": [{"path": "/c/3.mp4", "duration": 20, "size": 4}]}]}}
_got = REAL_STASH.text_sources(_TextStash())
check(_got["scene:1"][1] == ("http://s/p1.mp4", "preview") and _got["image:2"][1] == ("http://s/t2.jpg", "thumbnail")
      and _got["image:3"][1] == "/c/3.mp4" and _got["scene:1"][0].endswith("#preview"),
      "from previews: a scene's preview, a still's thumbnail, a clip's file; the src says so")
SETTINGS.update(readText=True); sn.configure(FakeStash({})); sn.apply_features(_new)
check(REAL_STASH.text_sources(_TextStash())["scene:1"][1] == "/v/1.mp4", "from files: the scene's file")
check(sn.features(_new)["search"] == "all" and sn.SEARCH_LEVEL == "all", "visualSearch true is the level all")
SETTINGS.update(visualSearch=" Quick "); sn.configure(FakeStash({})); sn.apply_features(_new)
check(sn.SEARCH_LEVEL == "quick" and sn.level_mark() == "#quick", "a visual search level is read, and marks the src")
SETTINGS.update(visualSearch="all"); sn.configure(FakeStash({})); sn.apply_features(_new)
check(sn.level_mark() == "", "level all leaves the src as before levels: nothing is read again")
sn.ml_faces = fake_ml
SETTINGS.clear(); reset(); sn.configure(FakeStash({})); sn.LEARN_FROM_SCENES = False
check(sn.check_ml({"url": "ftp://x"}) == {"reachable": False, "problem": "not_a_url"}, "check_ml: an address needs http(s)")
_asked = []; _was = sn.ml_reachable; sn.ml_reachable = lambda url=None: (_asked.append(url), False)[1]
check(sn.check_ml({"url": " http://box:3003/ "}) == {"reachable": False, "problem": None} and _asked == ["http://box:3003/"],
      "check_ml: asks the address given, not the saved one")
sn.ml_reachable = _was

# faces are learned from what Stash generated: previews, thumbnails; the file only when Stash made none
_scene = {"paths": {"screenshot": "http://s/cover", "preview": "http://s/preview.mp4"}, "scene_markers": []}
_f = sn.scene_frames(_scene, {"path": "/v.mp4", "duration": 100})
check(_f[0] == ("http://s/cover", None) and len(_f) == 5 and all(u == "http://s/preview.mp4" and isinstance(t, sn.PreviewAt)
                                                                  for u, t in _f[1:]), "a scene: its cover, then frames of its preview")
_f = sn.scene_frames({"paths": {"screenshot": "http://s/cover"}}, {"path": "/v.mp4", "duration": 100})
check([u for u, _ in _f[1:]] == ["/v.mp4"] * 4, "a scene without a preview: frames of its file")
check([u for u, _ in sn.scene_frames(_scene, {"path": "/v.mp4", "duration": 100}, previews=False)[1:]] == ["/v.mp4"] * 4
      and sn.image_frames({"paths": {"thumbnail": "http://s/t.jpg"}}, {"path": "/i.jpg"}, previews=False) == [("/i.jpg", None)],
      "all scenes and images: the files themselves")
check(sn.image_frames({"paths": {"thumbnail": "http://s/t.jpg"}}, {"path": "/i.jpg"}) == [("http://s/t.jpg", None)],
      "a still image: its thumbnail")
check(all(isinstance(t, sn.PreviewAt) for _, t in sn.image_frames({"paths": {"preview": "http://s/c.webm"}},
                                                                {"path": "/c.mp4", "duration": 30})), "a clip: its preview")
import subprocess as _sp
_fd, _mp4 = tempfile.mkstemp(suffix=".mp4"); os.close(_fd)
import shutil as _shutil
if not _shutil.which("ffmpeg"):
    print("SKIP reading frames from a preview: ffmpeg isn't installed")
elif _sp.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "testsrc=s=320x180:d=4:r=5", "-pix_fmt", "yuv420p", "-y", _mp4]).returncode == 0:
    class _PreviewStash:
        asked = []
        def get(self, url): self.asked.append(url); return open(_mp4, "rb").read()
    _seen = []; _was = sn.ml_faces
    sn.ml_faces = lambda image, min_score=0.7: (_seen.append(image[:3]), [])[1]
    _ps = _PreviewStash()
    sn.read_item(_ps, [("http://s/p.mp4", sn.PreviewAt(f)) for f in (0.2, 0.5, 0.8)])
    check(_ps.asked == ["http://s/p.mp4"] and len(_seen) == 3 and all(x == b"\xff\xd8\xff" for x in _seen),
          "a preview is downloaded once, and a frame read at each share of its length")
    sn.ml_faces = _was
    os.unlink(_mp4)

# the gallery is a source folder like any external database
_g = json.load(open(os.path.join(d, "gallery", "manifest.json")))
_c = [json.loads(l) for l in open(os.path.join(d, "gallery", "centroids.jsonl"))]
check(_g["format"] == 1 and _g["site"] == "local" and [c["id"] for c in _c] == ["1", "2"]
      and os.path.getsize(os.path.join(d, "gallery", "vectors.f16")) == _g["faces"] * _g["dim"] * 2,
      f"the gallery is stored in the external database format ({_g})")

# health {checks: true}: what an update or Stash's Generate would still have to do
class CheckStash(FakeStash):
    root = tempfile.mkdtemp()
    def query(self, q):
        video = {"duration": 100, "fingerprints": [{"type": "oshash", "value": "aa"}]}
        if "generatedPath" in q:
            return {"configuration": {"general": {"generatedPath": self.root, "videoFileNamingAlgorithm": "OSHASH"}}}
        if "primary_tag" in q:
            return {"findSceneMarkers": {"scene_markers": [
                {"id": "5", "title": "", "primary_tag": {"name": "Kiss"}, "scene": {"id": "1"}},
                {"id": "6", "title": "Intro", "primary_tag": {"name": "Kiss"}, "scene": {"id": "1"}},
                {"id": "7", "title": "", "primary_tag": {"name": "Outro"}, "scene": {"id": "1"}}]}}
        if "findSceneMarkers" in q:
            return {"findSceneMarkers": {"scene_markers": [
                {"id": i, "seconds": s, "scene": {"id": "1", "files": [video]}} for i, s in (("5", 10.5), ("6", 20), ("7", 150))]}}
        if "taggedScenes" in q:
            return {"scenes": {"count": 2}, "taggedScenes": {"count": 2}, "images": {"count": 4}, "taggedImages": {"count": 1}}
        if "is_missing" in q:
            return {"all": {"count": 2}, "missing": {"scenes": [{"id": "2"}]}}
        if "findImages" in q:
            still = lambda i, side, md5: {"id": i, "visual_files": [
                {"width": side, "height": 100, "fingerprints": [{"type": "md5", "value": md5}]}]}
            clip = lambda i, md5: {"id": i, "visual_files": [{"duration": 9, "fingerprints": [{"type": "md5", "value": md5}]}]}
            return {"findImages": {"images": [still("1", 900, "abcd1"), still("2", 900, "abcd2"), still("3", 300, "abcd3"),
                                              {"id": "4", "visual_files": [{}]}, clip("5", "ffee1"), clip("6", "ffee2")]}}
        if "configuration { ui }" in q:
            return {"configuration": {"ui": {"taskDefaults": {"scan": {"scanGenerateCovers": True,
                                                                       "scanGenerateSprites": True,
                                                                       "scanGeneratePreviews": True,
                                                                       "scanGenerateClipPreviews": True}}}}}
        if "findScenes" in q:
            other = {"duration": 100, "fingerprints": [{"type": "oshash", "value": "bb"}]}
            return {"findScenes": {"scenes": [{"id": "1", "files": [video]}, {"id": "2", "files": [other]}]}}
        return super().query(q)
    def performers(self):
        return super().performers() + [{"id": "3", "name": "Cat", "image_path": "http://s/performer/3/image?default=true"}]
    def search_sources(self): return {"scene:1": ("a", ("url", "a")), "marker:5": ("b", ("url", "b"))}
    def tagged_items(self, previews=True): return [("scene:9", ["1"], [])]

_real_vector, _real_faces = sn.ml_image_vector, sn.ml_faces
sn.ml_image_vector, sn.ml_faces = (lambda b: None), (lambda b, min_score=0.7: [])
sn.Stash, sn.LEARN_FROM_SCENES = CheckStash, True  # an earlier test turned scene learning off
check("checks" not in sn.health(conn), "health: no checks unless asked, as StashGifs calls it")
got = {c["id"]: c for c in sn.health(conn, {"checks": True})["checks"]}
check(got["scrubber_sprites"]["status"] == "unknown", "no vtt folder: sprites can't be checked, not missing")
for folder, names in (("vtt", ["aa_sprite.jpg", "aa_thumbs.vtt"]), ("markers/aa", ["10.jpg"]), ("thumbnails/ab/cd", ["abcd1_640.jpg"]),
                      ("screenshots", ["aa.mp4"]), ("thumbnails/ff/ee", ["ffee1_640.webm"])):
    os.makedirs(os.path.join(CheckStash.root, folder))
    for name in names:
        open(os.path.join(CheckStash.root, folder, name), "wb").close()
os.makedirs(os.path.join(d, "search"), exist_ok=True)
json.dump({"marker:5": {"src": "b", "version": sn.VERSION, "error": "gone"}},
          open(os.path.join(d, "search", "failed.json"), "w"))
got = {c["id"]: c for c in sn.health(conn, {"checks": True})["checks"]}
ids = lambda name: [i["id"] for i in got[name]["items"]]
check(ids("scrubber_sprites") == ["2"] and got["scrubber_sprites"]["ok"] == 1, "a scene without its sprite is named")
check(ids("marker_screenshots") == ["6"] and got["marker_screenshots"]["total"] == 2, "a missing marker screenshot is named")
check(ids("markers_past_end") == ["7"], "a marker starting after its video ends is named")
check([got[c]["items"][0]["name"] for c in ("markers_past_end", "marker_screenshots")] == ["Outro", "Intro"],
      "a marker is listed with its title, else its tag")
check(got["ml_models"]["status"] == "ok", "both models answer")
check(ids("faces_pending") == ["9"], f"a scene the face gallery hasn't read is named ({ids('faces_pending')})")
check(got["faces_pending"]["status"] == "info", "waiting for the next update is info, not a warning")
json.dump({"scene:9": "no frame"}, open(os.path.join(d, "gallery", "retry.json"), "w"))
json.dump({"scene:1": "ml timed out"}, open(os.path.join(d, "search", "retry.json"), "w"))
def _broken(b): raise RuntimeError("model missing")
sn.ml_image_vector = _broken
_only = {c["id"] for c in sn.health(conn, {"checks": ["scene_covers", "scan_options"]})["checks"]}
check(_only == {"scene_covers", "scan_options"}, f"checks: a list makes just those groups ({_only})")
again = {c["id"]: c for c in sn.health(conn, {"checks": True})["checks"]}
check(again["faces_failed"]["items"] == [{"type": "scene", "id": "9", "error": "no frame"}]
      and again["search_failed"]["items"] == [{"type": "scene", "id": "1", "error": "ml timed out"}],
      "why the last updates couldn't read something is reported")
check(again["ml_models"]["items"] == [{"type": "model", "id": "search", "error": "model missing"}],
      "a model that doesn't load is named, though Immich ML answers")
state = sn.health(conn, {"checks": True})
check((state["search"]["problem"], state["faces"]["problem"] == "search_model") == ("search_model", False),
      f"a search model that doesn't run is a problem for search, not faces ({state['faces']}, {state['search']})")
_working, sn.ml_faces = sn.ml_faces, lambda b, min_score=0.7: _broken(b)
state = sn.health(conn, {"checks": True})
check(state["faces"]["problem"] == "faces_model", "a face model too")
check({c["id"]: c["feature"] for c in state["checks"]}["search_pending"] == "search"
      and {c["feature"] for c in state["checks"]} == {"faces", "search", None}, "each check says which feature it is about")
sn.ml_faces = _working
import urllib.error
check([sn.ml_problem(urllib.error.HTTPError("u", code, "m", None, None), "search") for code in (422, 500, 503)]
      == ["search_model", "search_model", "ml_unreachable"], "a model error is told from Immich ML being away")
check(sn.missing_file(("s", ("clip", None, None, "/no/such.mp4", 1, 0, 5))) == "/no/such.mp4"
      and sn.missing_file(("s", ("sprite", None, None, __file__, 5))) is None
      and sn.missing_file(("s", ("url", "http://x"))) is None, "a file gone from disk is told from one that is there")
check(ids("scene_covers") == ["2"], "a scene without a cover is named")
check(ids("image_thumbnails") == ["2"] and got["image_thumbnails"]["total"] == 2,
      "only large still images need a thumbnail")
check(ids("scan_options") == ["scanGenerateThumbnails"], "a Scan option that is off is named")
check(got["scene_previews"]["total"] >= 1 and got["clip_previews"]["total"] == 2 and ids("clip_previews") == ["6"],
      f"scene and clip previews are looked up as files ({got['scene_previews']}, {got['clip_previews']})")
check(ids("search_pending") == ["1"] and got["search_unreadable"]["items"] == [{"type": "marker", "id": "5", "error": "gone", "name": "Kiss", "scene": "1"}],
      "not yet indexed and unreadable items are told apart")
check(got["search_pending"]["status"] == "info", "items the index will read next update are info, not a warning")
check(ids("performer_faces") == ["3"] and ids("performer_pictures") == ["3"], "a placeholder is no picture")
check((got["images_with_performers"]["ok"], got["images_with_performers"]["status"]) == (1, "info"),
      "images without performers are information, not a fault")
class NoQueries(CheckStash):
    def search_sources(self): raise RuntimeError("boom")
sn.Stash = NoQueries
got = {c["id"]: c["status"] for c in sn.health(conn, {"checks": True})["checks"]}
check(got["search_pending"] == "unknown" and got["scrubber_sprites"] == "warn", "a failing check doesn't fail the rest")
sn.Stash = FakeStash
sn.ml_image_vector, sn.ml_faces = _real_vector, _real_faces
shutil.rmtree(CheckStash.root, ignore_errors=True)

class NewStash(CheckStash):  # just installed: no performers, no thumbnail yet, Scan options never saved
    def query(self, q):
        if "configuration { ui }" in q:
            return {"configuration": {"ui": {}}}
        return super().query(q)
    def performers(self): return []
    def search_sources(self): return {}
CheckStash.root = tempfile.mkdtemp()
sn.Stash = NewStash
got = {c["id"]: c for c in sn.health(conn, {"checks": True})["checks"]}
check(got["image_thumbnails"]["status"] == "info" and got["image_thumbnails"]["ok"] == 0,
      "no thumbnail folder yet: thumbnails are missing, not unchecked")
check((got["scan_options"]["status"], got["scan_options"]["ok"]) == ("warn", 0), "unsaved Scan options are all off")
check(got["performer_faces"]["status"] == got["performer_pictures"]["status"] == "warn", "no performers is not a pass")
sn.Stash = FakeStash
shutil.rmtree(CheckStash.root, ignore_errors=True)

# without numpy, health names the problem
sn.np = None
h = sn.health(conn)
check((h["faces"]["problem"], h["search"]["problem"]) == ("needs_numpy", "needs_numpy"), "no numpy: needs_numpy reported")
check(sn.without_numpy("search", {}) == {"problem": "needs_numpy", "tag": None, "results": []}
      and sn.without_numpy("identify", {}) == {"problem": "needs_numpy", "faces": [], "frames": 0},
      "no numpy: the other modes answer in their own shape")
check(sn.health(conn)["capabilities"] == sn.CAPABILITIES, "no numpy: capabilities still reported")
sn.np = numpy
shutil.rmtree(tmp, ignore_errors=True)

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

# databases are added and removed in Tools → StashNet; the old setting's links are moved over once
dbs = {"Dir": tempfile.mkdtemp()}; dd = sn.data_dir(dbs)
_legacy = sn.LEGACY_DATABASE_URLS; sn.LEGACY_DATABASE_URLS = [f"{base}/good.zip"]
check(sn.linked_databases(dd) == [{"url": f"{base}/good.zip", "site": None}], "the old setting's links are moved over")
sn.LEGACY_DATABASE_URLS = []
check(sn.add_database(dbs, {"url": f"{base}/other.zip"}) == {"problem": "wrong_model", "site": None, "performers": 0, "index": None},
      "a database made with another model is refused at once")
check(sn.add_database(dbs, {"url": f"{base}/missing.zip"})["problem"] == "database_unreachable", "a dead link is reported")
open(os.path.join(srv_dir, "junk.zip"), "wb").write(b"not a zip")
check(sn.add_database(dbs, {"url": f"{base}/junk.zip"})["problem"] == "not_a_database", "a file that isn't a database is reported")
check(len(sn.linked_databases(dd)) == 1, "refused links aren't saved")
r = sn.add_database(dbs, {"url": f"{base}/good.zip"})
check(r == {"problem": None, "site": "shared-db", "performers": 1, "index": None} and sn.linked_databases(dd) == [{"url": f"{base}/good.zip", "site": "shared-db"}],
      f"a good link is downloaded at once and saved once ({r})")
def copy_db(site):
    folder = os.path.join(dd, "external", site); shutil.copytree(os.path.join(dd, "external", "shared-db"), folder)
    m = json.load(open(os.path.join(folder, "manifest.json"))); m["site"] = site
    json.dump(m, open(os.path.join(folder, "manifest.json"), "w")); return folder
src, hand = copy_db("stashdb.org"), copy_db("mine")
sources = {db["site"]: sn.database_source(dd, db["folder"]) for db in sn.people.summary(dd, sn.MODEL)}
check(sources == {"shared-db": "link", "stashdb.org": "stashnet", "mine": "folder"}, f"each database says where it came from ({sources})")
check(sn.remove_database(dbs, {"site": "mine"}) == {"problem": "not_removable"} and os.path.exists(hand),
      "a folder put there by hand is left alone")
check(sn.remove_database(dbs, {"site": "shared-db"}) == {"problem": None} and sn.linked_databases(dd) == []
      and not os.path.exists(os.path.join(dd, "external", "shared-db"))
      and not os.path.exists(sn.download_state_path(dd, f"{base}/good.zip")), "removing a link deletes it and its files")
json.dump({"stashdb.org": "abc"}, open(os.path.join(dd, "external", ".sources.json"), "w"))
_ls = sn.LEGACY_SOURCES; sn.LEGACY_SOURCES = ["stashdb.org", "fansdb.cc"]; os.remove(sn.sources_path(dd))
check(sn.subscribed_sources(dd) == ["stashdb.org", "fansdb.cc"], "sources turned on in the old settings are moved over")
sn.LEGACY_SOURCES = []
check(sn.remove_database(dbs, {"site": "stashdb.org"}) == {"problem": None} and not os.path.exists(src)
      and "stashdb.org" not in json.load(open(os.path.join(dd, "external", ".sources.json")))
      and sn.subscribed_sources(dd) == ["fansdb.cc"], "removing StashDB deletes its files and turns it off")
try:
    sn.remove_database(dbs, {"site": "nope"}); check(False, "an unknown site is refused")
except ValueError:
    check(True, "an unknown site is refused")

# external sources are listed and added in Tools → StashNet
src_zip = open(os.path.join(srv_dir, "good.zip"), "rb").read()
import hashlib
with zipfile.ZipFile(os.path.join(srv_dir, "fdb.zip"), "w") as z:
    z.writestr("db/manifest.json", json.dumps({"format": 1, "model": "buffalo_l", "dim": 512, "site": "fansdb.cc",
                                               "performers": 1, "faces": 1, "updated_at": 0, "genders": ["FEMALE"]}))
    z.writestr("db/centroids.jsonl", json.dumps({"id": "f1", "name": "Fay", "offset": 0, "count": 1}) + "\n")
    z.writestr("db/vectors.f16", b"\0" * 1024)
fdb = open(os.path.join(srv_dir, "fdb.zip"), "rb").read()
index = {"fansdb.cc": {"file": "fdb.zip", "sha256": hashlib.sha256(fdb).hexdigest(), "model": "buffalo_l",
                       "performers": 1, "bytes": len(fdb), "genders": ["FEMALE"]},
         "stashdb.org": {"file": "x.zip", "sha256": "0", "model": "buffalo_l", "performers": 9, "bytes": 5, "genders": ["FEMALE"]}}
_si, _sg, _cs = sn.source_index, sn.source_get, sn.connected_sites
sn.source_index = lambda: index; sn.source_get = lambda name, version=None: fdb
sn.connected_sites = lambda stash, sites: {"fansdb.cc"} & set(sites)
shutil.rmtree(os.path.join(dd, "external", "fansdb.cc"), ignore_errors=True)
sn.write_json_file(sn.sources_path(dd), [])
listed = sn.list_sources(dbs)["sources"]
check([(s["site"], s["name"], s["added"], s["connected"]) for s in listed]
      == [("fansdb.cc", "FansDB (female)", False, True), ("stashdb.org", "StashDB (female)", False, False)],
      f"sources lists what can be added, with its genders and whether Stash is connected ({listed})")
check(sn.add_database(dbs, {"source": "stashdb.org"})["problem"] == "not_connected" and sn.subscribed_sources(dd) == [],
      "a source Stash isn't connected to isn't added")
r = sn.add_database(dbs, {"source": "fansdb.cc"})
check(r == {"problem": None, "site": "fansdb.cc", "performers": 1, "index": None} and sn.subscribed_sources(dd) == ["fansdb.cc"]
      and os.path.exists(os.path.join(dd, "external", "fansdb.cc", "manifest.json")), f"adding a source downloads it now ({r})")
check(sn.external_entry(dd, {"site": "fansdb.cc", "folder": "fansdb.cc", "performers": 1, "genders": ["FEMALE"], "updated_at": 5})
      == {"site": "fansdb.cc", "name": "FansDB (female)", "performers": 1, "source": "stashnet", "version": None, "updated_at": 5}, "health names a source with its genders")
check(sn.source_label("fansdb.cc", {}) == "FansDB (female)", "an older build without genders is still named female")
check(sn.source_label("stashdb.org-male", {"genders": ["MALE"]}) == "StashDB (male)", "a site's male database is named after the site")
check(sn.source_label("fansdb.cc-other", {"genders": ["TRANSGENDER_FEMALE", "TRANSGENDER_MALE", "NON_BINARY", "INTERSEX", "UNKNOWN"]}) == "FansDB (other genders)", "the other database is named other genders")
sn.source_index = lambda: None
check(sn.list_sources(dbs) == {"problem": "sources_unreachable", "sources": [], "indexes": []}, "an unreachable download server is reported")
sn.source_index, sn.source_get, sn.connected_sites = _si, _sg, _cs

# database indexes: anyone can publish databases that stay up to date
def index_zip(name, site, people=1):
    with zipfile.ZipFile(os.path.join(srv_dir, name), "w") as z:
        z.writestr("db/manifest.json", json.dumps({"format": 1, "model": "buffalo_l", "dim": 512, "site": site,
                                                   "performers": people, "faces": people, "updated_at": 7}))
        z.writestr("db/centroids.jsonl", "".join(json.dumps({"id": f"i{n}", "name": f"I{n}", "offset": n, "count": 1}) + "\n"
                                                 for n in range(people)))
        z.writestr("db/vectors.f16", b"\0" * 1024 * people)
    return hashlib.sha256(open(os.path.join(srv_dir, name), "rb").read()).hexdigest()
def publish(entries):
    json.dump({"format": 1, "name": "Test index", "databases": entries}, open(os.path.join(srv_dir, "index.json"), "w"))
publish({"one": {"name": "One (female)", "file": "one.zip", "sha256": index_zip("one.zip", "one-site"), "model": "buffalo_l",
                 "performers": 1, "version": "1"},
         "bad": {"file": "bad.zip", "sha256": "0" * 64, "model": "buffalo_l"},
         "old": {"file": "x.zip", "sha256": "1" * 64, "model": "antelopev2"},
         "taken": {"file": "taken.zip", "sha256": index_zip("taken.zip", "fansdb.cc"), "model": "buffalo_l"}})
index_zip("bad.zip", "bad-site")
idx = f"{base}/index.json"
r = sn.add_database(dbs, {"url": idx})
check(r == {"problem": None, "site": None, "performers": 0, "index": {"url": idx, "name": "Test index", "databases": 4}}
      and sn.database_indexes(dd) == [{"url": idx, "name": "Test index"}], f"an index link is recognised and saved ({r})")
indexes, listed = sn.index_listing(dd)
check(indexes == [{"url": idx, "name": "Test index", "problem": None}]
      and [(s["site"], s["name"], s["added"], s["index"]) for s in listed][:2] == [("bad", "bad", False, idx), ("old", "old", False, idx)]
      and listed[2]["version"] == "1", f"sources lists an index's databases ({listed})")
r = sn.add_database(dbs, {"index": idx, "source": "one"})
check(r == {"problem": None, "site": "one-site", "performers": 1, "index": None}
      and os.path.exists(os.path.join(dd, "external", "one-site", "manifest.json")), f"a database from an index is downloaded at once ({r})")
entry = sn.external_entry(dd, {"site": "one-site", "folder": "one-site", "performers": 1, "genders": [], "updated_at": 7})
check(entry == {"site": "one-site", "name": "One (female)", "performers": 1, "source": "index", "version": "1", "updated_at": 7},
      f"health shows an index database's name and version ({entry})")
check(sn.add_database(dbs, {"index": idx, "source": "bad"})["problem"] == "database_damaged", "a download that fails its sha256 is refused")
check(sn.add_database(dbs, {"index": idx, "source": "old"})["problem"] == "wrong_model", "another model is refused before downloading")
check(sn.add_database(dbs, {"index": idx, "source": "taken"})["problem"] == "site_taken", "a database can't replace another's site")
check([e["id"] for e in sn.indexed_databases(dd)] == ["one"], "refused databases aren't saved")
check(sn.update_indexed(dd) == 0, "an unchanged database isn't downloaded again")
publish({"one": {"name": "One (female)", "file": "one.zip", "sha256": index_zip("one.zip", "one-site", 2), "model": "buffalo_l",
                 "version": "2"}})
check(sn.update_indexed(dd) == 1 and json.load(open(os.path.join(dd, "external", "one-site", "manifest.json")))["performers"] == 2
      and sn.indexed_databases(dd)[0]["version"] == "2", "a new version is downloaded on update")
os.remove(os.path.join(srv_dir, "index.json"))
check(sn.update_indexed(dd) == 0 and os.path.exists(os.path.join(dd, "external", "one-site")), "an unreachable index keeps what you have")
check(sn.index_listing(dd)[0][0]["problem"] == "index_unreachable", "an unreachable index is reported")
publish({"one": {"file": "one.zip", "sha256": sn.indexed_databases(dd)[0]["sha256"], "model": "buffalo_l"}})
check(sn.remove_database(dbs, {"site": "one-site"}) == {"problem": None} and sn.indexed_databases(dd) == []
      and not os.path.exists(os.path.join(dd, "external", "one-site")), "removing an index database deletes its files")
sn.add_database(dbs, {"index": idx, "source": "one"})
check(sn.remove_database(dbs, {"index": idx}) == {"problem": None} and sn.database_indexes(dd) == [] and sn.indexed_databases(dd) == []
      and not os.path.exists(os.path.join(dd, "external", "one-site")), "removing an index removes its databases")
sn.LEGACY_DATABASE_URLS, sn.LEGACY_SOURCES = _legacy, _ls
shutil.rmtree(dbs["Dir"], ignore_errors=True)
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
SETTINGS.clear(); reset(); sn.configure(FakeStash({})); sn.LEARN_FROM_SCENES = False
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
check(sn.identify(conn, {"item": {"type": "scene", "id": "x"}}) == {"problem": "unreadable", "faces": [], "frames": 0},
      "an item nothing can be read from says so")
sn.Stash, sn.extract_frame = FakeStash, _orig_extract

# identify: each face on screen is scored on its own track, so someone else filling the other frames can't win
_saved = (sn.ml_faces, sn.clip_faces, sn.clip_frames)
_box_a, _box_b = [0, 0, 200, 200, 40000, 0.95], [300, 0, 400, 100, 10000, 0.9]
sn.ml_faces = lambda image, min_score=0.7: [(_box_a, face("ann"))]
sn.clip_faces = lambda targets: [[(_box_b, face("bea"))]] * 7
sn.clip_frames = lambda stash, item: [("/v.mp4", t) for t in range(7)]
r = sn.identify(conn, {"image": "eA==", "item": {"type": "scene", "id": "1"}})
check(len(r["faces"]) == 1 and r["faces"][0]["box"] == _box_a[:4] and r["faces"][0]["matches"][0]["name"] == "Ann",
      f"Ann on screen stays Ann although Bea fills the other frames ({[m['name'] for m in r['faces'][0]['matches']]})")
check(all(m["name"] != "Bea" for m in r["faces"][0]["matches"]), "Bea, who isn't on screen, isn't suggested for Ann's face")
sn.ml_faces = lambda image, min_score=0.7: [(_box_b, face("bea")), (_box_a, face("ann"))]
sn.clip_faces = lambda targets: [[(_box_b, face("bea")), (_box_a, face("ann"))]] * 7
r = sn.identify(conn, {"image": "eA==", "item": {"type": "scene", "id": "1"}})
check([f["matches"][0]["name"] for f in r["faces"]] == ["Ann", "Bea"] and r["faces"][0]["box"] == _box_a[:4],
      "two people on screen: one entry each, biggest face first, each with its own box")
sn.ml_faces = lambda image, min_score=0.7: []
r = sn.identify(conn, {"image": "eA==", "item": {"type": "scene", "id": "1"}})
check(r["faces"][0]["box"] == [] and r["faces"][0]["matches"][0]["name"] == "Bea", "no face on screen: the clip's faces are pooled, without a box")
sn.ml_faces, sn.clip_faces, sn.clip_frames = _saved
shutil.rmtree(tmp, ignore_errors=True)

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
check(sn.connected_sites(bs, ["stashdb.org-male", "stashdb.org-other", "fansdb.cc-male"]) == {"stashdb.org-male", "stashdb.org-other"},
      "a site's male and other databases need the same connection as its female one")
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
shutil.rmtree(root, ignore_errors=True)

# auto-update: on, any edit queues the updates that have been run before; edits meanwhile queue them once more
class TaskStash:
    queued = []
    def __init__(self, conn): pass
    def query(self, q, variables=None):
        if "runPluginTask" in q:
            TaskStash.queued.append(variables["t"]); return {"runPluginTask": "1"}
        return {"configuration": {"plugins": {sn.PLUGIN_ID: SETTINGS}}}
_stash, _auto = sn.Stash, sn.AUTO_UPDATE; sn.Stash = TaskStash
tmp = tempfile.mkdtemp(); conn = {"Dir": tmp}; root = sn.data_dir(conn)
def ran(sub, name):
    os.makedirs(os.path.join(root, sub), exist_ok=True); open(os.path.join(root, sub, name), "w").write("{}")
def state():
    with sn.auto_state(conn) as st: return dict(st)
sn.AUTO_UPDATE = False
check(sn.hook(conn) == {"queued": False} and not TaskStash.queued, "off by default: a hook does nothing")
sn.AUTO_UPDATE = True
check(sn.hook(conn) == {"queued": False} and not TaskStash.queued, "never run by hand: nothing is queued")
ran("gallery", sn.MANIFEST)
check(sn.hook(conn) == {"queued": True} and TaskStash.queued == [sn.FACE_TASK],
      "the face gallery has been built: an edit queues it, the search index not yet")
sn.update_ended(conn, sn.FACE_TASK)
ran("search", "manifest.json")
TaskStash.queued.clear()
check(sn.hook(conn) == {"queued": True} and TaskStash.queued == [sn.FACE_TASK, sn.SEARCH_TASK],
      "both built: an edit queues both right away")
check(not sn.hook(conn)["queued"] and not sn.hook(conn)["queued"] and len(TaskStash.queued) == 2 and state()["again"],
      "edits while they wait or run aren't queued again, but remembered")
sn.run_task(conn, "update_faces", lambda c: {})
check(len(TaskStash.queued) == 2 and state()["round"]["left"] == [sn.SEARCH_TASK], "one ended, the other still runs")
sn.run_task(conn, "update_search", lambda c: {})
check(TaskStash.queued[2:] == [sn.FACE_TASK, sn.SEARCH_TASK] and not state()["again"],
      "when the last ends, the edits made meanwhile queue them once more")
sn.update_ended(conn, sn.FACE_TASK); sn.update_ended(conn, sn.SEARCH_TASK)
check(len(TaskStash.queued) == 4 and not state()["round"]["left"], "no edits meanwhile: nothing more")
check(not sn.start_update_if_due(conn), "health: just updated, nothing is due")
with sn.auto_state(conn) as st: st["round"]["at"] -= sn.AUTO_DAILY
check(sn.start_update_if_due(conn) and len(TaskStash.queued) == 6, "with no edits, health runs them once a day")
with sn.auto_state(conn) as st: st["round"]["at"] -= sn.AUTO_STALE; st["beat"] = time.time() - 60
check(not sn.hook(conn)["queued"] and len(TaskStash.queued) == 6,
      "queued long ago, but one of them beat a minute ago: still running")
with sn.auto_state(conn) as st: st["beat"] -= sn.AUTO_STALE
check(sn.hook(conn)["queued"] and len(TaskStash.queued) == 8,
      "queued long ago and not heard from since (killed or cancelled): taken as dead")
sn.run_task(conn, "update_faces", lambda c: {}); sn.run_task(conn, "update_search", lambda c: {})
sn.AUTO_UPDATE = False
with sn.auto_state(conn) as st: st["round"]["left"], st["again"] = [sn.FACE_TASK], True
sn.update_ended(conn, sn.FACE_TASK)
check(len(TaskStash.queued) == 8, "turned off meanwhile: nothing is queued again")
SETTINGS.clear(); SETTINGS["autoUpdate"] = True; sn.configure(TaskStash({}))
check(sn.AUTO_UPDATE is True, "the autoUpdate setting is read")
SETTINGS.clear(); SETTINGS["autoUpdateHours"] = 6; sn.AUTO_UPDATE = False; sn.configure(TaskStash({}))
check(sn.AUTO_UPDATE is True, "the old autoUpdateHours setting turns it on")
SETTINGS.clear(); SETTINGS.update(autoUpdate=False, autoUpdateHours=6); sn.configure(TaskStash({}))
check(sn.AUTO_UPDATE is False, "the new setting wins over the old one")
shutil.rmtree(tmp, ignore_errors=True)

# auto-update and Read text: queued once run by hand (text.json), after Update search index has ended, not beside it
_text = (sn.READ_TEXT, sn.READ_TEXT_CHOSEN, sn.VISUAL_SEARCH)
sn.READ_TEXT, sn.READ_TEXT_CHOSEN, sn.VISUAL_SEARCH, sn.AUTO_UPDATE = "files", True, "all", True
tmp = tempfile.mkdtemp(); conn = {"Dir": tmp}; root = sn.data_dir(conn); TaskStash.queued.clear()
ran("gallery", sn.MANIFEST); ran("search", sn.MANIFEST)
check(sn.TEXT_TASK not in sn.ever_run(conn) and sn.hook(conn)["queued"]
      and TaskStash.queued == [sn.FACE_TASK, sn.SEARCH_TASK], "Read text never run: auto-update doesn't queue it")
sn.update_ended(conn, sn.FACE_TASK); sn.update_ended(conn, sn.SEARCH_TASK); TaskStash.queued.clear()
open(os.path.join(root, "search", sn.TEXT_FILE), "w").write(
    json.dumps({"rules": 1, "items": {"scene:1": {"src": "a", "text": []}}}))
check(sn.ever_run(conn) == [sn.FACE_TASK, sn.SEARCH_TASK, sn.TEXT_TASK],
      "migration: a text.json with items, from when Update search index read text, counts as run by hand")
check(sn.hook(conn)["queued"] and TaskStash.queued == [sn.FACE_TASK, sn.SEARCH_TASK]
      and state()["round"]["left"] == [sn.FACE_TASK, sn.SEARCH_TASK, sn.TEXT_TASK],
      "an edit queues faces and search; Read text waits in the round")
sn.run_task(conn, "update_faces", lambda c: {})
check(TaskStash.queued == [sn.FACE_TASK, sn.SEARCH_TASK], "the face update ending doesn't start Read text")
sn.run_task(conn, "update_search", lambda c: {})
check(TaskStash.queued == [sn.FACE_TASK, sn.SEARCH_TASK, sn.TEXT_TASK] and state()["round"]["left"] == [sn.TEXT_TASK],
      "Update search index ended: Read text is queued after it")
check(not sn.hook(conn)["queued"] and state()["again"], "an edit while Read text runs is remembered")
sn.run_task(conn, "update_text", lambda c: {})
check(TaskStash.queued[3:] == [sn.FACE_TASK, sn.SEARCH_TASK] and state()["round"]["left"] == [sn.FACE_TASK, sn.SEARCH_TASK, sn.TEXT_TASK],
      "Read text was the last: the edits made meanwhile queue the round again, Read text after search")
sn.run_task(conn, "update_faces", lambda c: {}); sn.run_task(conn, "update_search", lambda c: {})
sn.run_task(conn, "update_text", lambda c: {}); TaskStash.queued.clear()
sn.VISUAL_SEARCH = False
check(sn.ever_run(conn) == [sn.FACE_TASK, sn.TEXT_TASK] and sn.hook(conn)["queued"]
      and TaskStash.queued == [sn.FACE_TASK, sn.TEXT_TASK], "Visual search off: Read text is queued at once")
sn.update_ended(conn, sn.FACE_TASK); sn.update_ended(conn, sn.TEXT_TASK)
sn.READ_TEXT = False
check(sn.TEXT_TASK not in sn.ever_run(conn), "Text reading off: Read text isn't queued")
sn.READ_TEXT, sn.READ_TEXT_CHOSEN, sn.VISUAL_SEARCH = _text
sn.Stash, sn.AUTO_UPDATE = _stash, _auto
SETTINGS.clear(); shutil.rmtree(tmp, ignore_errors=True)

# a failed task is kept for health until one succeeds
tmp = tempfile.mkdtemp()
def _fail(conn):
    raise RuntimeError("Immich ML isn't reachable")
try:
    sn.run_task({"Dir": tmp}, "index", _fail)
except RuntimeError:
    pass
with sn.auto_state({"Dir": tmp}) as state:
    check(state["errors"] == {"index": "Immich ML isn't reachable"}, "a failed task is kept")
sn.run_task({"Dir": tmp}, "index", lambda conn: {})
with sn.auto_state({"Dir": tmp}) as state:
    check(state["errors"] == {}, "and dropped once it succeeds")
try:
    sn.run_task({"Dir": tmp}, "update_text", _fail)
except RuntimeError:
    pass
check(sn.health({"Dir": tmp})["search"]["ocr"]["task_error"] == "Immich ML isn't reachable",
      "a failed Read text: health says why under search.ocr.task_error")
shutil.rmtree(tmp, ignore_errors=True)

# Stash refuses to load the plugin when its yml doesn't parse (e.g. an unquoted ": " in a description)
# a face update with nothing new writes no gallery and builds no people database (6 of 9 s on 59k people)
sn.np = numpy
gconn = {"Dir": tempfile.mkdtemp()}
face = numpy.ones(512, numpy.float32) / math.sqrt(512)
rows = [({"key": "p1", "id": "1", "name": "Ann", "source": "profile"}, face)]
mine = [{"id": "1", "name": "Ann", "alias_list": [], "stash_ids": [], "gender": "FEMALE"}]
g = sn.Gallery(gconn); g.save(rows, {}); first = g.updated_at
time.sleep(0.01); g = sn.Gallery(gconn); g.save(rows, {})
check(sn.Gallery(gconn).updated_at == first, "the same faces: the gallery isn't written again")
builds, real_build = [], sn.people.build
sn.people.build = lambda *a, **k: builds.append(1) or real_build(*a, **k)
sn.build_index(sn.Gallery(gconn), mine, reuse=True); sn.build_index(sn.Gallery(gconn), mine, reuse=True)
check(len(builds) == 1, "the same gallery and performers: the people database is built once")
sn.build_index(sn.Gallery(gconn), [{**mine[0], "alias_list": ["Annie"]}], reuse=True)
check(len(builds) == 2, "a performer's alias changed: built again")
g = sn.Gallery(gconn); g.save(rows + [({"key": "p2", "id": "1", "name": "Ann", "source": "profile"}, face)], {})
sn.build_index(sn.Gallery(gconn), [{**mine[0], "alias_list": ["Annie"]}], reuse=True)
check(len(builds) == 3 and sn.Gallery(gconn).updated_at > first, "a new face: the gallery is written and built again")
# requests that find the index stale at the same time: one builds, the others wait and use its index
g = sn.Gallery(gconn); g.save(rows + [({"key": "p3", "id": "1", "name": "Ann", "source": "profile"}, face)], {})
slow = lambda *a, **k: builds.append(1) or time.sleep(0.2) or real_build(*a, **k)
sn.people.build = slow
from concurrent.futures import ThreadPoolExecutor as _Pool
with _Pool(4) as _p:
    _got = list(_p.map(lambda _: sn.build_index(sn.Gallery(gconn), mine, if_stale=True), range(4)))
_state, _stale = sn.people.index_state(sn.Gallery(gconn).root, sn.MODEL)
check(len(builds) == 4 and _state and not _stale and len({m["centroids"] for m in _got}) == 1,
      f"4 requests find the index stale at once: one builds it, the others use it ({len(builds) - 3} builds)")
sn.people.build = real_build
shutil.rmtree(gconn["Dir"], ignore_errors=True)

try:
    import yaml
    manifest = yaml.safe_load(open(os.path.join(ROOT, "stashnet", "stashnet.yml")))
    check(manifest["name"] == "StashNet" and all(t.get("description") for t in manifest["tasks"]),
          "stashnet.yml parses, every task described")
    modes = {t["name"]: t["defaultArgs"]["mode"] for t in manifest["tasks"]}
    check(modes == {task: mode for mode, task in sn.TASKS.items()} and "update_text" in sn.CAPABILITIES,
          "the tasks: Update face gallery, Update search index and Read text (update_text, a capability)")
except ImportError:
    print("SKIP stashnet.yml parse (no PyYAML)")

# a face update saves what it has read every SAVE_SECONDS, appending only what's new; a stopped one leaves it, and
# the next reads only the rest, with the same results as reading everything
_rd = tempfile.mkdtemp()
_picked = {f"scene:{i}": (["1"], [(f"/v{i}.mp4", 1.0)], {"1"}) for i in range(5)}
_reads, _was = [], (sn.read_item, sn.SAVE_SECONDS, sn.WORKERS)
def _face_read(stash, frames):
    _reads.append(frames[0][0])
    if frames[0][0] == "/v3.mp4" and _down:
        raise OSError("ML down")
    i = int(frames[0][0][2])
    return [[([0, 0, 90, 120, 10800, 0.9], numpy.full(4, i + 1, numpy.float32))]]
sn.read_item, sn.SAVE_SECONDS, sn.WORKERS = _face_read, 0, 1
try:
    _down = True
    _r1 = sn.Reading(_rd, "")
    _read1, _failed1 = sn.read_picked(None, _picked, {}, {}, "", _r1)
    check(_failed1 == 1 and len(_read1) == 4 and os.path.exists(os.path.join(_rd, "reading.jsonl")),
          "a face update that fails partway keeps what it read in reading.jsonl")
    _size = os.path.getsize(os.path.join(_rd, "reading.f32"))
    check(_size == 4 * 4 * 4, f"each save appends only the new faces ({_size} bytes for 4 faces of 4 numbers)")
    with open(os.path.join(_rd, "reading.jsonl"), "a") as _f:
        _f.write('{"key": "scene:9", "spec": [], "dim": 4, "boxes"')  # a save cut off halfway
    _down, _reads[:] = False, []
    _r2 = sn.Reading(_rd, "")
    _mined = {}
    _read2, _failed2 = sn.read_picked(None, _picked, _mined, {}, "", _r2)
    check(_reads == ["/v3.mp4"] and _failed2 == 0 and len(_read2) == 5,
          f"the next update reads only what wasn't read; a cut-off line is ignored ({_reads})")
    check(sorted(_mined["1"]) == [f"scene:{i}" for i in range(5)], "items taken from the saved read count as examined")
    _fresh, _ = sn.read_picked(None, _picked, {}, {}, "")
    check([(k, t, w, [[(list(b), e.tolist()) for b, e in fr] for fr in f]) for k, t, w, f in _read2]
          == [(k, t, w, [[(list(b), e.tolist()) for b, e in fr] for fr in f]) for k, t, w, f in _fresh],
          "faces taken from the saved read are the same as faces read again, in the same order")
    _moved = dict(_picked, **{"scene:0": (["1"], [("/v0.mp4", 2.0)], {"1"})})
    _reads[:] = []
    sn.read_picked(None, _moved, {}, {}, "", sn.Reading(_rd, ""))
    check(_reads == ["/v0.mp4"], f"an item whose frames changed is read again ({_reads})")
    _reads[:] = []
    sn.read_picked(None, _picked, {}, {}, "", sn.Reading(_rd, sn.PREVIEW_MARK))
    check(len(_reads) == 5, "another Faces choice reads everything again (the saved read is of other pictures)")
    _r3 = sn.Reading(_rd, sn.PREVIEW_MARK)
    _r3.remove()
    check(not os.path.exists(os.path.join(_rd, "reading.jsonl")) and not os.path.exists(os.path.join(_rd, "reading.f32")),
          "the saved read is removed once the gallery is saved")
    sn.SAVE_SECONDS = 3600
    _r4 = sn.Reading(_rd, "")
    sn.read_picked(None, {"scene:1": _picked["scene:1"]}, {}, {}, "", _r4)
    check(os.path.exists(os.path.join(_rd, "reading.jsonl")), "what's still unsaved is saved when the reading ends")
finally:
    sn.read_item, sn.SAVE_SECONDS, sn.WORKERS = _was
    shutil.rmtree(_rd)
