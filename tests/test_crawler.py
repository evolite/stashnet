"""Offline test: fake stash-box site, fake Immich ML and fake Stash on localhost. Run: .venv/bin/python tests/test_crawler.py"""
import json, os, shutil, subprocess, sys, tempfile, threading, time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import numpy as np

rng = np.random.default_rng(1)
BASE = {n: (lambda v: v / np.linalg.norm(v))(rng.normal(size=512)) for n in ["ann", "bea", "cat", "man", "dee"]}
def face(name):
    v = BASE[name] + rng.normal(size=512) * 0.6 / np.sqrt(512) * 1.0
    return (v / np.linalg.norm(v)).tolist()

# images: url path -> list of (name, height)
IMAGES = {"/img/ann1": [("ann", 300)], "/img/bea1": [("bea", 300)], "/img/cat1": [("cat", 20)], "/img/cat2": [("cat", 200)],
          "/img/dee1": [],
          "/img/s1": [("ann", 200)], "/img/s2": [("ann", 150), ("man", 160)], "/img/s3": [("man", 200)],
          "/img/s4": [("bea", 200), ("bea", 190)]}
PERFORMERS = [{"id": "a", "name": "Ann", "images": ["/img/ann1"]}, {"id": "b", "name": "Bea", "images": ["/img/bea1"]},
              {"id": "c", "name": "Cat", "images": ["/img/cat1", "/img/cat2"]}, {"id": "d", "name": "Dee", "images": ["/img/dee1"]}]
SCENES = {"a": [("/img/s1", 1), ("/img/s2", 2), ("/img/s3", 2)], "b": [("/img/s4", 1)], "c": [], "d": []}
log = {"times": [], "gender": set(), "keys": set(), "img_keys": set(), "429": 0}

class Site(BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def send(self, body, code=200, ctype="application/json"):
        self.send_response(code); self.send_header("Content-Type", ctype); self.send_header("Content-Length", str(len(body)))
        if code == 429: self.send_header("Retry-After", "1")
        self.end_headers(); self.wfile.write(body)
    def do_GET(self):
        log["times"].append(time.monotonic()); log["img_keys"].add(self.headers.get("ApiKey"))
        self.send(json.dumps(IMAGES[self.path.split("?")[0]]).encode(), ctype="image/jpeg")
    def do_POST(self):
        log["times"].append(time.monotonic()); log["keys"].add(self.headers.get("ApiKey"))
        if log["429"] == 0:
            log["429"] += 1; return self.send(b"slow down", 429)
        req = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        inp = req["variables"]["input"]
        if "queryPerformers" in req["query"]:
            log["gender"].add(inp["gender"]); host = f"http://127.0.0.1:{self.server.server_port}"
            page = PERFORMERS[(inp["page"] - 1) * 2: inp["page"] * 2]  # tests set PAGE_SIZE via 2 per page
            out = {"count": len(PERFORMERS), "performers": [{**p, "disambiguation": "", "images": [{"url": host + i} for i in p["images"]]} for p in page]}
            return self.send(json.dumps({"data": {"queryPerformers": out}}).encode())
        host = f"http://127.0.0.1:{self.server.server_port}"
        scenes = [{"images": [{"url": host + u}], "performers": [{"performer": {"id": str(k)}} for k in range(n)]} for u, n in SCENES[inp["performers"]["value"][0]]]
        return self.send(json.dumps({"data": {"queryScenes": {"scenes": scenes}}}).encode())

class ML(BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def do_POST(self):
        body = self.rfile.read(int(self.headers["Content-Length"]))
        content = json.loads(body.split(b"\r\n\r\n")[2].rsplit(b"\r\n--", 1)[0])
        faces = [{"boundingBox": {"x1": 0, "y1": 0, "x2": h, "y2": h}, "score": 0.95, "embedding": json.dumps(face(n))} for n, h in content]
        out = json.dumps({"facial-recognition": faces}).encode()
        self.send_response(200); self.send_header("Content-Length", str(len(out))); self.end_headers(); self.wfile.write(out)

class Stash(BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def do_POST(self):
        site = self.server.site_endpoint
        out = json.dumps({"data": {"findPerformers": {"performers": [{"id": "77", "stash_ids": [{"endpoint": site, "stash_id": "b"}]}]}}}).encode()
        self.send_response(200); self.send_header("Content-Length", str(len(out))); self.end_headers(); self.wfile.write(out)

def serve(handler):
    s = ThreadingHTTPServer(("127.0.0.1", 0), handler); threading.Thread(target=s.serve_forever, daemon=True).start(); return s

site, ml, stash = serve(Site), serve(ML), serve(Stash)
endpoint = f"http://127.0.0.1:{site.server_port}/graphql"; stash.site_endpoint = endpoint
tmp = Path(tempfile.mkdtemp())
(tmp / "config.yml").write_text(f"api_key: stashkey\nstash_boxes:\n  - apikey: sitekey\n    endpoint: {endpoint}\n    name: Fake\n  - apikey: other\n    endpoint: https://theporndb.net/graphql\n    name: TPDB\n")
envs = {**os.environ, "STASH_CONFIG": str(tmp / "config.yml"), "STASH_URL": f"http://127.0.0.1:{stash.server_port}",
        "FACE_ML_URL": f"http://127.0.0.1:{ml.server_port}", "FACE_DB": str(tmp / "db"), "SITES": "127.0.0.1", "RPS": "20",
        "LINKS_EVERY": "1"}
code = Path(__file__).resolve().parent.parent / "crawler" / "crawler.py"
runner = f"import runpy,sys; sys.argv=['crawler.py','run']; import crawler; crawler.PAGE_SIZE=2; crawler.run()"

def check(cond, msg): print(("PASS " if cond else "FAIL ") + msg); assert cond, msg

p = subprocess.Popen([sys.executable, "-c", runner], cwd=code.parent, env=envs, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
db = tmp / "db" / "external" / "127.0.0.1"
deadline = time.time() + 30
while time.time() < deadline and not (db / "state.json").exists() or json.loads((db / "state.json").read_text()).get("mode") != "update":
    time.sleep(0.3)
    if time.time() > deadline: break
time.sleep(1.5)
p.terminate(); out = p.communicate(timeout=30)[0]

m = json.loads((db / "manifest.json").read_text())
entries = [json.loads(l) for l in (db / "entries.jsonl").read_text().splitlines()]
vec = np.frombuffer((db / "vectors.f16").read_bytes(), "<f2").reshape(-1, 512).astype(np.float32)
cents = [json.loads(l) for l in (db / "centroids.jsonl").read_text().splitlines()]
truth = {"a": "ann", "b": "bea", "c": "cat"}
check(log["gender"] == {"FEMALE"}, "gender filter FEMALE sent")
check(log["429"] == 1 and m["performers"] == 3, f"survived a 429 and learned 3 performers ({m['performers']})")
check(log["keys"] == {"sitekey"} and log["img_keys"] == {None}, "API key only sent to the site's GraphQL, not to images")
gaps = np.diff(sorted(log["times"])); check(gaps.min() >= 1 / 20 - 0.005, f"rate limit held (min gap {gaps.min():.3f}s at 20 req/s)")
check(all(float(v @ BASE[truth[e["stash_id"]]]) > 0.6 for e, v in zip(entries, vec)), "every learned face is the right performer")
check(all(float(v @ BASE["man"]) < 0.3 for v in vec), "male co-star never learned")
ann = [e["kind"] for e in entries if e["stash_id"] == "a"]; check(ann == ["profile", "cover", "cover"], f"Ann: profile + 2 verified covers ({ann})")
bea = [e["kind"] for e in entries if e["stash_id"] == "b"]; check(bea == ["profile"], f"Bea: two similar faces on one cover is ambiguous -> skipped ({bea})")
check([e["image_url"].rsplit("/", 1)[1] for e in entries if e["stash_id"] == "c"] == ["cat2"], "Cat: tiny face skipped, 2nd profile image used")
check("d" not in {e["stash_id"] for e in entries} and json.loads((db / "state.json").read_text())["done"].get("d") == 0, "Dee: no face, marked done")
check(len(vec) == m["faces"] and len(cents) == m["performers"] == len(np.frombuffer((db / "centroids.f16").read_bytes(), "<f2")) // 512, "file row counts match manifest")
check(json.loads((db / "links.json").read_text()) == {"b": "77"}, "links.json maps Bea to local performer 77")

# resume: a second run must not re-learn anything; and a partial append past the manifest is truncated
with open(db / "vectors.f16", "ab") as f: f.write(b"\0" * 1024)
before = len(log["times"]); p = subprocess.Popen([sys.executable, "-c", runner], cwd=code.parent, env=envs, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
time.sleep(3); p.terminate(); p.communicate(timeout=30)
check(len((db / "vectors.f16").read_bytes()) == m["faces"] * 1024, "partial write after the manifest was truncated on restart")
check(json.loads((db / "manifest.json").read_text())["faces"] == m["faces"], "restart didn't re-learn anything")
shutil.rmtree(tmp)
