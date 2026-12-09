import json
"""Offline test of the StashNet plugin: settings, data folder migration, rebuild, identify, health.
Run: python3 tests/test_plugin.py (stdlib only, like the plugin)."""
import base64, json, math, os, random, shutil, sys, tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "stashnet"))
import stashnet as sn

random.seed(1)
D = 512
def unit(v):
    n = math.sqrt(sum(x * x for x in v)); return [x / n for x in v]
BASE = {n: unit([random.gauss(0, 1) for _ in range(D)]) for n in ["ann", "bea", "zed"]}
def face(n): return unit([b + random.gauss(0, 0.6) / math.sqrt(D) for b in BASE[n]])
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
SETTINGS.update(mlUrl=" http://gpu-box:3003/ ", matchThreshold=0.4, workers=5, skipSceneLearning=True, faceModel="")
sn.configure(FakeStash({}))
check(sn.ML_URL == "http://gpu-box:3003" and sn.MATCH_THRESHOLD == sn.MATCH_THRESHOLD_CLIP == 0.4 and sn.WORKERS == 5,
      "plugin settings override env (address trimmed, threshold for single and clip)")
check(sn.MODEL == DEFAULTS[1] and sn.LEARN_FROM_SCENES is False, "empty model keeps default; skipSceneLearning applies")
class Broken(FakeStash):
    def query(self, q): raise RuntimeError("no session")
reset(); sn.configure(Broken({})); check(sn.ML_URL == DEFAULTS[0], "unreadable settings fall back to env")

# migration: an old stashgifs-faces folder is moved to stashnet once, data intact
tmp = tempfile.mkdtemp(); conn = {"Dir": tmp}
os.makedirs(os.path.join(tmp, "stashgifs-faces", "external", "stashdb.org"))
open(os.path.join(tmp, "stashgifs-faces", "external", "stashdb.org", "keep"), "w").write("x")
d = sn.data_dir(conn)
check(d.endswith("/stashnet") and not os.path.exists(os.path.join(tmp, "stashgifs-faces"))
      and os.path.exists(os.path.join(d, "external", "stashdb.org", "keep")), "legacy folder moved with its data")
os.makedirs(os.path.join(tmp, "stashgifs-faces"))
check(sn.data_dir(conn) == d and os.path.isdir(os.path.join(tmp, "stashgifs-faces")), "second run leaves things alone")
shutil.rmtree(os.path.join(d, "external"))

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
rows = json.load(open(os.path.join(d, "meta.json")))["entries"]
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

# without numpy: stdlib matching over your performers still works, and health doesn't complain (no crawled data)
real = sn.people.ensure_numpy
sn.people.ensure_numpy = lambda db_dir: None
m = sn.identify(conn, {"image": img("ann"), "exclude_ids": []})["faces"][0]["matches"]
check(m and m[0]["name"] == "Ann" and m[0]["local"] is True, "fallback without numpy still finds Ann")
check(sn.health(conn)["problem"] is None, "fallback: no problem reported when nothing was crawled")
os.makedirs(os.path.join(d, "external", "stashdb.org"))
json.dump({"model": sn.MODEL, "performers": 1, "faces": 1, "site": "stashdb.org", "endpoint": "e", "dim": 512},
          open(os.path.join(d, "external", "stashdb.org", "manifest.json"), "w"))
check(sn.health(conn)["problem"] == "needs_numpy", "crawled faces but no numpy: needs_numpy reported")
sn.people.ensure_numpy = real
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
