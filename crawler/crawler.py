"""StashNet crawler: learns faces of performers on stash-box sites (StashDB, FansDB) into the StashNet face database.

Usage:  crawler.py run      crawl forever (full pass by popularity, then daily checks for new performers)
        crawler.py status   print progress per site

Output, per site, in $FACE_DB/external/<site host>/ (read by the StashNet plugin):
  manifest.json   {format, model, dim, site, endpoint, performers, faces, updated_at}; only the first
                  `faces` / `performers` rows of the files below are valid (files are append-only)
  entries.jsonl   one line per face: {stash_id, name, disambiguation, image_url, kind}
  vectors.f16     float16 little-endian, dim values per face, same order as entries.jsonl
  centroids.jsonl one line per performer: {stash_id, name, disambiguation, image_url, offset, count}; her faces
                  are rows offset..offset+count-1 of vectors.f16
  centroids.f16   the performer's average face, same order as centroids.jsonl
  links.json      {stash_id: local Stash performer id} for performers you already have (refreshed hourly)
  state.json      crawler progress (private to the crawler)
"""

import json
import os
import signal
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from pathlib import Path

import numpy as np
import yaml


def env(name, default, kind=str):
    return kind(os.environ.get(name, default))


STASH_CONFIG = Path(env("STASH_CONFIG", "~/Services/containers/data/stash/config.yml")).expanduser()
STASH_URL = env("STASH_URL", "http://localhost:9999").rstrip("/")
FACE_ML_URL = env("FACE_ML_URL", "http://127.0.0.1:3003").rstrip("/")
FACE_DB = Path(env("FACE_DB", "~/Services/containers/data/stash/stashnet")).expanduser()
SITES = [s.strip() for s in env("SITES", "stashdb.org,fansdb.cc").split(",") if s.strip()]
RPS = env("RPS", "1", float)
COVERS = env("COVERS", "2", int)
GENDER = env("GENDER", "FEMALE")
MODEL = env("FACE_MODEL", "buffalo_l")
PROFILE_SIZE = env("PROFILE_SIZE", "600")
COVER_SIZE = env("COVER_SIZE", "1280")
UPDATE_EVERY = env("UPDATE_EVERY", str(24 * 3600), int)
LINKS_EVERY = env("LINKS_EVERY", "3600", int)
USER_AGENT = "face-crawler (personal, 1 req/s)"
DIM = 512
MIN_DETECTION = 0.8
MIN_FACE_HEIGHT = 60
COVER_SOLO = 0.50
COVER_MULTI = 0.55
AMBIGUOUS = 0.05
DUPLICATE = 0.92
PAGE_SIZE = 100

stop = threading.Event()


def log(site, msg):
    print(f"{time.strftime('%H:%M:%S')} [{site}] {msg}", flush=True)


def stash_config():
    cfg = yaml.safe_load(STASH_CONFIG.read_text())
    return cfg.get("stash_boxes") or [], cfg.get("api_key") or ""


class RateLimiter:
    def __init__(self, per_second):
        self.interval, self.next, self.lock = 1.0 / per_second, 0.0, threading.Lock()

    def wait(self):
        with self.lock:
            now = time.monotonic()
            delay = max(0.0, self.next - now)
            self.next = max(now, self.next) + self.interval
        if delay:
            stop.wait(delay)


class Http:
    """All requests to one site (API and images) share one limiter; 429/5xx/network errors back off."""

    def __init__(self, limiter):
        self.limiter = limiter

    def fetch(self, url, data=None, headers=None, attempts=6):
        backoff = 5.0
        for attempt in range(attempts):
            if stop.is_set():
                raise InterruptedError
            self.limiter.wait()
            req = urllib.request.Request(url, data=data, headers={"User-Agent": USER_AGENT, **(headers or {})})
            try:
                with urllib.request.urlopen(req, timeout=60) as resp:
                    return resp.read()
            except urllib.error.HTTPError as e:
                if e.code != 429 and e.code < 500:
                    raise
                retry_after = e.headers.get("Retry-After")
                wait = float(retry_after) if retry_after and retry_after.isdigit() else backoff
            except (urllib.error.URLError, TimeoutError, ConnectionError):
                wait = backoff
            if attempt + 1 < attempts:
                stop.wait(wait)
                backoff = min(backoff * 2, 600)
        raise RuntimeError(f"giving up on {url.split('?')[0]}")


def ml_faces(image):
    """[(height, detection score, unit embedding)] for each face Immich finds."""
    entries = {"facial-recognition": {"detection": {"modelName": MODEL, "options": {"minScore": 0.7}},
                                      "recognition": {"modelName": MODEL}}}
    boundary = uuid.uuid4().hex
    body = (f'--{boundary}\r\nContent-Disposition: form-data; name="entries"\r\n\r\n{json.dumps(entries)}\r\n'
            f'--{boundary}\r\nContent-Disposition: form-data; name="image"; filename="i.jpg"\r\n'
            "Content-Type: application/octet-stream\r\n\r\n").encode() + image + f"\r\n--{boundary}--\r\n".encode()
    req = urllib.request.Request(f"{FACE_ML_URL}/predict", data=body,
                                 headers={"Content-Type": f"multipart/form-data; boundary={boundary}"})
    with urllib.request.urlopen(req, timeout=120) as resp:
        faces = json.load(resp).get("facial-recognition") or []
    out = []
    for f in faces:
        emb = np.asarray(json.loads(f["embedding"]) if isinstance(f["embedding"], str) else f["embedding"], np.float32)
        b = f["boundingBox"]
        out.append((b["y2"] - b["y1"], f.get("score", 0.0), emb / (np.linalg.norm(emb) or 1.0)))
    return out


def good_faces(faces):
    return [f for f in faces if f[0] >= MIN_FACE_HEIGHT and f[1] >= MIN_DETECTION]


def sized(url, size):
    return f"{url}{'&' if '?' in url else '?'}size={size}"


class Store:
    """Append-only face files for one site, plus its state. Readers trust only the counts in manifest.json."""

    def __init__(self, site, endpoint):
        self.site, self.endpoint = site, endpoint
        self.dir = FACE_DB / "external" / site
        self.dir.mkdir(parents=True, exist_ok=True)
        self.state = self._load("state.json", {"mode": "full", "page": 1, "done": {}, "last_update": 0})
        self.manifest = self._load("manifest.json", {})
        if self.manifest and self.manifest.get("model") != MODEL:
            raise SystemExit(f"{self.dir} was built with {self.manifest.get('model')}, not {MODEL}")
        self.faces, self.performers = self.manifest.get("faces", 0), self.manifest.get("performers", 0)
        self._truncate()

    def _load(self, name, default):
        path = self.dir / name
        return json.loads(path.read_text()) if path.exists() else default

    def _write_json(self, name, value):
        tmp = self.dir / f".{name}.part"
        tmp.write_text(json.dumps(value))
        os.replace(tmp, self.dir / name)

    def _truncate(self):
        """Drops rows written after the last manifest (a crash between append and manifest)."""
        for name, rows, width in (("vectors.f16", self.faces, DIM * 2), ("centroids.f16", self.performers, DIM * 2)):
            path = self.dir / name
            if path.exists():
                with open(path, "r+b") as f:
                    f.truncate(rows * width)
        for name, rows in (("entries.jsonl", self.faces), ("centroids.jsonl", self.performers)):
            path = self.dir / name
            if path.exists():
                lines = path.read_text().splitlines(keepends=True)[:rows]
                path.write_text("".join(lines))

    def add_performer(self, performer, faces):
        """faces: [(kind, image_url, embedding)]; appends them and the performer's average face."""
        info = {"stash_id": performer["id"], "name": performer["name"],
                "disambiguation": performer.get("disambiguation") or "", "image_url": faces[0][1]}
        with open(self.dir / "vectors.f16", "ab") as v, open(self.dir / "entries.jsonl", "a") as e:
            for kind, url, emb in faces:
                v.write(emb.astype("<f2").tobytes())
                e.write(json.dumps({**info, "image_url": url, "kind": kind}) + "\n")
        mean = np.mean([emb for _, _, emb in faces], axis=0)
        with open(self.dir / "centroids.f16", "ab") as v, open(self.dir / "centroids.jsonl", "a") as e:
            v.write((mean / (np.linalg.norm(mean) or 1.0)).astype("<f2").tobytes())
            e.write(json.dumps({**info, "offset": self.faces, "count": len(faces)}) + "\n")
        self.faces += len(faces)
        self.performers += 1
        self.commit()

    def commit(self):
        self._write_json("manifest.json", {"format": 1, "model": MODEL, "dim": DIM, "site": self.site,
                                           "endpoint": self.endpoint, "performers": self.performers,
                                           "faces": self.faces, "updated_at": time.time()})
        self._write_json("state.json", self.state)

    def write_links(self, links):
        self._write_json("links.json", links)


class Site:
    def __init__(self, box):
        self.endpoint = box["endpoint"]
        self.site = urllib.parse.urlparse(self.endpoint).hostname
        self.key = box.get("apikey") or ""
        per_minute = box.get("maxrequestsperminute") or 0
        self.http = Http(RateLimiter(min(RPS, per_minute / 60) if per_minute else RPS))
        self.store = Store(self.site, self.endpoint)

    def gql(self, query, variables):
        body = json.dumps({"query": query, "variables": variables}).encode()
        data = json.loads(self.http.fetch(self.endpoint, body, {"Content-Type": "application/json", "ApiKey": self.key}))
        if data.get("errors"):
            raise RuntimeError(data["errors"][0].get("message", "graphql error"))
        return data["data"]

    def performers_page(self, page, sort):
        q = """query($input: PerformerQueryInput!) { queryPerformers(input: $input) {
                 count performers { id name disambiguation images { url } } } }"""
        r = self.gql(q, {"input": {"gender": GENDER, "sort": sort, "direction": "DESC",
                                   "per_page": PAGE_SIZE, "page": page}})["queryPerformers"]
        return r["count"], r["performers"]

    def covers(self, performer_id):
        q = """query($input: SceneQueryInput!) { queryScenes(input: $input) {
                 scenes { images { url } performers { performer { id } } } } }"""
        scenes = self.gql(q, {"input": {"performers": {"value": [performer_id], "modifier": "INCLUDES"},
                                        "per_page": COVERS * 3, "page": 1}})["queryScenes"]["scenes"]
        scenes = [s for s in scenes if s.get("images")]
        scenes.sort(key=lambda s: len(s.get("performers") or []))
        return [(s["images"][0]["url"], len(s.get("performers") or [])) for s in scenes[:COVERS]]

    def learn(self, performer):
        """Faces for one performer, or [] when her pictures have no usable face."""
        faces = []
        for image in (performer.get("images") or [])[:2]:
            found = good_faces(ml_faces(self.http.fetch(sized(image["url"], PROFILE_SIZE))))
            if found:
                faces.append(("profile", image["url"], max(found, key=lambda f: f[0])[2]))
                break
        if not faces:
            return []
        profile = faces[0][2]
        for url, performer_count in self.covers(performer["id"]):
            found = good_faces(ml_faces(self.http.fetch(sized(url, COVER_SIZE))))
            scored = sorted((float(profile @ f[2]), f[2]) for f in found)[::-1]
            if not scored:
                continue
            score, emb = scored[0]
            runner_up = scored[1][0] if len(scored) > 1 else -1.0
            threshold = COVER_SOLO if performer_count <= 1 else COVER_MULTI
            fresh = all(float(emb @ e) < DUPLICATE for _, _, e in faces)
            if score >= threshold and score - runner_up >= AMBIGUOUS and fresh:
                faces.append(("cover", url, emb))
        return faces

    def crawl_pages(self, sort, stop_at_known):
        page = self.store.state["page"] if sort == "POPULARITY" else 1
        while not stop.is_set():
            total, performers = self.performers_page(page, sort)
            if not performers:
                return True
            new = [p for p in performers if p["id"] not in self.store.state["done"]]
            for performer in new:
                if stop.is_set():
                    return False
                try:
                    faces = self.learn(performer)
                except InterruptedError:
                    return False
                except Exception as e:
                    log(self.site, f"{performer['name']}: {e} (will retry next pass)")
                    continue
                self.store.state["done"][performer["id"]] = len(faces)
                if faces:
                    self.store.add_performer(performer, faces)
                else:
                    self.store.commit()
            if stop_at_known and not new:
                return True
            page += 1
            if sort == "POPULARITY":
                self.store.state["page"] = page
                self.store.commit()
                log(self.site, f"page {page - 1}/{-(-total // PAGE_SIZE)} · {self.store.performers} performers · "
                               f"{self.store.faces} faces")
        return False

    def run(self):
        while not stop.is_set():
            state = self.store.state
            try:
                if state["mode"] == "full":
                    if self.crawl_pages("POPULARITY", stop_at_known=False):
                        state.update(mode="update", last_update=time.time())
                        self.store.commit()
                        log(self.site, "full pass done; checking daily for new performers")
                elif time.time() - state["last_update"] >= UPDATE_EVERY:
                    if self.crawl_pages("CREATED_AT", stop_at_known=True):
                        state["last_update"] = time.time()
                        self.store.commit()
                else:
                    stop.wait(min(600, UPDATE_EVERY))
            except Exception as e:
                log(self.site, f"error: {e}; retrying in 5 min")
                stop.wait(300)


def refresh_links(sites, api_key):
    q = "{ findPerformers(filter: {per_page: -1}) { performers { id stash_ids { endpoint stash_id } } } }"
    req = urllib.request.Request(f"{STASH_URL}/graphql", data=json.dumps({"query": q}).encode(),
                                 headers={"Content-Type": "application/json", **({"ApiKey": api_key} if api_key else {})})
    with urllib.request.urlopen(req, timeout=120) as resp:
        performers = json.load(resp)["data"]["findPerformers"]["performers"]
    for site in sites:
        links = {s["stash_id"]: p["id"] for p in performers for s in p.get("stash_ids") or []
                 if s["endpoint"].rstrip("/") == site.endpoint.rstrip("/")}
        site.store.write_links(links)


def move_legacy_db():
    """The database used to live in stashgifs-faces/ (before StashNet); move it like the plugin does, once."""
    legacy = FACE_DB.parent / "stashgifs-faces"
    if not FACE_DB.exists() and legacy.is_dir():
        legacy.rename(FACE_DB)
        log("main", f"moved {legacy} to {FACE_DB}")


def run():
    move_legacy_db()
    boxes, api_key = stash_config()
    chosen = [b for b in boxes if urllib.parse.urlparse(b["endpoint"]).hostname in SITES and b.get("apikey")]
    if not chosen:
        raise SystemExit(f"none of {SITES} is set up with an API key in {STASH_CONFIG}")
    sites = [Site(b) for b in chosen]
    for sig in (signal.SIGTERM, signal.SIGINT):
        signal.signal(sig, lambda *_: stop.set())
    threads = [threading.Thread(target=s.run, name=s.site, daemon=True) for s in sites]
    for t in threads:
        t.start()
    log("main", f"crawling {', '.join(s.site for s in sites)} at {RPS} req/s each; faces go to {FACE_DB / 'external'}")
    while not stop.is_set():
        try:
            refresh_links(sites, api_key)
        except Exception as e:
            log("main", f"couldn't refresh links to your Stash performers: {e}")
        stop.wait(LINKS_EVERY)
    for t in threads:
        t.join(timeout=120)
    log("main", "stopped")


def status():
    root = FACE_DB / "external"
    for site_dir in sorted(root.iterdir()) if root.exists() else []:
        m = json.loads((site_dir / "manifest.json").read_text()) if (site_dir / "manifest.json").exists() else {}
        s = json.loads((site_dir / "state.json").read_text()) if (site_dir / "state.json").exists() else {}
        links = json.loads((site_dir / "links.json").read_text()) if (site_dir / "links.json").exists() else {}
        age = time.time() - m.get("updated_at", 0)
        print(f"{site_dir.name}: {s.get('mode', '?')} mode, page {s.get('page', '?')}, "
              f"{len(s.get('done', {}))} checked, {m.get('performers', 0)} with faces, {m.get('faces', 0)} faces, "
              f"{len(links)} linked to your Stash, last write {age / 60:.0f} min ago")


if __name__ == "__main__":
    {"run": run, "status": status}.get(sys.argv[1] if len(sys.argv) > 1 else "", lambda: sys.exit(__doc__))()
