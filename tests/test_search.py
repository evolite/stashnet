"""Offline test of visual search: the index (search.py) and the plugin's index/search/similar modes, with Immich ML
and Stash faked. Run: python3 tests/test_search.py (needs numpy)."""
import time
import base64, os, shutil, sys, tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "stashnet"))
import numpy as np
import search
import stashnet as sn
sn.np = np

def check(c, m): print(("PASS " if c else "FAIL ") + m); assert c, m

rng = np.random.default_rng(1)
D = 32
CONCEPT = {w: sn.unit(rng.normal(size=D).astype(np.float32)) for w in ["beach", "snow", "kitchen"]}
def look(word, noise=0.3): return sn.unit(CONCEPT[word] + noise * rng.normal(size=D).astype(np.float32) / np.sqrt(D))

# what each picture shows: the fake "image bytes" are the concept's name
SHOWS = {"m1": "beach", "m2": "snow", "t1": "beach", "t2": "kitchen", "t3": "snow"}
SCENE_FRAMES = {"/v/1.mp4": ["kitchen", "kitchen", "beach"]}  # scene 7 has no sprite: decoded frames
SPRITE = ["snow", "snow", "kitchen", "snow"]  # scene 8's sprite tiles, 10 s each
VTT = "WEBVTT\n\n" + "".join(f"00:00:{10 * k:02d}.000 --> 00:00:{10 * k + 10:02d}.000\nsprite.jpg#xywh={k % 2 * 160},{k // 2 * 90},160,90\n\n"
                              for k in range(4))
reads = []

class FakeStash:
    def __init__(self, conn): pass
    def get(self, url):
        reads.append(url)
        if url.endswith("/vtt/thumbs"):
            return VTT.encode()
        return url.split("/")[-1].split("?")[0].encode()
    def query(self, q):
        if "configuration" in q:
            return {"configuration": {"plugins": {}}}
        if "findSceneMarkers(ids: [2])" in q:
            return {"findSceneMarkers": {"scene_markers": [{"scene": {"id": "8", "scene_markers": [{"id": "2"}]}}]}}
        if "findScene(id: 7)" in q:
            return {"findScene": {"id": "7", "scene_markers": [{"id": "1"}]}}
        if "findSceneMarkers" in q:
            return {"findSceneMarkers": {"scene_markers": [{"id": "1", "screenshot": "http://s/marker/m1?t=1"},
                                                           {"id": "2", "screenshot": "http://s/marker/m2?t=1"}]}}
        if "findImages" in q:
            return {"findImages": {"images": [{"id": str(n), "paths": {"thumbnail": f"http://s/image/t{n}?t=1"},
                                               "visual_files": [{"path": f"/i/{n}.jpg"}]} for n in (1, 2, 3)]}}
        if "findScenes" in q:
            return {"findScenes": {"scenes": [
                {"id": "7", "paths": {}, "files": [{"path": "/v/1.mp4", "duration": 150, "size": 9}]},
                {"id": "8", "paths": {"sprite": "http://s/scene/8/vtt/sprite", "vtt": "http://s/scene/8/vtt/thumbs"},
                 "files": [{"path": "/v/2.mp4", "duration": 40, "size": 5}]}]}}
        raise AssertionError(q)

def fake_frame(path, seconds, scale=None):
    reads.append(f"{path}@{seconds}")
    times = sn.scene_search_times(150)
    return SCENE_FRAMES[path][times.index(seconds)].encode()

FakeStash.search_sources = sn.Stash.search_sources  # the real query-to-sources mapping, on the fake queries
for _name in ("marker_sources", "image_sources", "scene_sources"):
    setattr(FakeStash, _name, getattr(sn.Stash, _name))
def fake_tiles(sprite, cues):
    assert sprite == b"sprite"
    return [(round((c[0] + c[1]) / 2, 1), SPRITE[i].encode()) for i, c in enumerate(cues)]
real_tiles = sn.sprite_tiles
sn.Stash, sn.extract_frame, sn.ml_reachable, sn.sprite_tiles = FakeStash, fake_frame, (lambda: True), fake_tiles
sn.ml_image_vector = lambda b: look(SHOWS.get(b.decode(), b.decode()))
sn.ml_text_vector = lambda text: CONCEPT[text]

check(sn.scene_search_times(150) == [25.0, 75.0, 125.0], "a short scene gets the 3-frame minimum, centred")
check(len(sn.scene_search_times(7200)) == 12, "a long scene is capped at 12 frames")
check(search.parse_key("scene:7@75.0") == ("scene", "7", 75.0) and search.parse_key("image:3") == ("image", "3", None),
      "keys parse")

tmp = tempfile.mkdtemp(); conn = {"Dir": tmp}
try:
    check(sn.search_text(conn, {"text": "beach"})["problem"] == "index_empty", "search before a build: index_empty")
    _text, _ml_text = sn.READ_TEXT, sn.ml_text
    sn.READ_TEXT, sn.ml_text = "files", (lambda picture: (_ for _ in ()).throw(AssertionError("text read")))
    r = sn.build_search(conn)
    sn.READ_TEXT, sn.ml_text = _text, _ml_text
    check(r["pictures"] == 12 and r["new"] == 12 and (r["marker"], r["image"], r["scene"]) == (2, 3, 2),
          f"build reads 2 markers, 3 thumbnails, 3 decoded frames and 4 sprite tiles ({r})")
    check("text_read" not in r and not os.path.exists(os.path.join(sn.data_dir(conn), "search", sn.TEXT_FILE)),
          "Update search index reads no text, even with Text reading on: Read text does")
    check(sorted(k for k in sn.search.Index(np, sn.data_dir(conn), sn.CLIP_MODEL).keys() if k.startswith("scene:8@"))
          == ["scene:8@15.0", "scene:8@25.0", "scene:8@35.0", "scene:8@5.0"], "sprite tiles keyed at their cue's middle")
    reads.clear()
    _prep = sn.prepare_duplicates; sn.prepare_duplicates = lambda c: (_ for _ in ()).throw(AssertionError("prepared"))
    r = sn.build_search(conn)
    sn.prepare_duplicates = _prep
    check(r["new"] == 0 and all(url.endswith("/vtt/thumbs") for url in reads),
          "a second build reads nothing unchanged, only asks whether a sprite has more")
    check("duplicate_groups" in r, "nothing new or gone: duplicates aren't prepared again, the last count is kept")

    found = sn.search_text(conn, {"text": "beach"})["results"]
    top = [(x["type"], x["id"]) for x in found[:3]]
    check(set(top) == {("marker", "1"), ("image", "1"), ("scene", "7")}, f"beach finds the beach pictures first ({top})")
    scene = next(x for x in found if x["type"] == "scene")
    check(scene["at"] == 125.0, "a scene is listed once, at its best-matching frame")
    check(len([x for x in found if x["type"] == "scene" and x["id"] == "7"]) == 1, "the scene appears once")
    kitchen = sn.search_text(conn, {"text": "kitchen", "types": ["scene"]})["results"]
    s8 = next(x for x in kitchen if x["id"] == "8")
    check(s8["at"] == 25.0, f"scene 8 matches kitchen at its kitchen tile ({s8})")
    only = sn.search_text(conn, {"text": "snow", "types": ["image"]})["results"]
    check({x["type"] for x in only} == {"image"} and only[0]["id"] == "3", "types limits what is returned")

    like = sn.similar(conn, {"item": {"type": "marker", "id": "2"}})["results"]
    real_picture, sn.item_picture = sn.item_picture, lambda stash, item: None
    check(sn.similar(conn, {"item": {"type": "image", "id": "404"}}) == {"problem": "unreadable", "results": []},
          "an item with no picture says so")
    sn.item_picture = real_picture
    try:
        sn.search_text(conn, {"text": "beach", "types": ["scenes"]})
        check(False, "an unknown type is refused")
    except ValueError:
        check(True, "an unknown type is refused")
    check(len(sn.search_text(conn, {"text": "beach", "limit": 2})["results"]) == 2, "limit caps the results")
    check(("marker", "2") not in [(x["type"], x["id"]) for x in like], "similar leaves the item itself out")
    check(like[0] == {**like[0], "type": "image", "id": "3"}, "similar to a snow marker: the snow image first")
    check(("scene", "8") not in [(x["type"], x["id"]) for x in like], "similar leaves out the marker's own scene")
    like = sn.similar(conn, {"item": {"type": "scene", "id": "7", "at": 30}, "types": ["image"]})["results"]
    check(like[0]["type"] == "image" and like[0]["id"] == "2", "a scene at a kitchen moment: the kitchen image first")
    like = sn.similar(conn, {"item": {"type": "scene", "id": "7", "at": 125}})["results"]
    check(not {("scene", "7"), ("marker", "1")} & {(x["type"], x["id"]) for x in like},
          "similar to a scene leaves out the scene and its markers")
    check(like[0]["type"] == "image" and like[0]["id"] == "1", "a scene at a beach moment: the beach image first")
    frame = base64.b64encode(b"kitchen").decode()
    like = sn.similar(conn, {"item": {"type": "marker", "id": "2"}, "image": frame, "types": ["image"]})["results"]
    check(like[0]["id"] == "2", "a frame from the caller is compared, not the snow marker's screenshot")
    like = sn.similar(conn, {"item": {"type": "scene", "id": "7", "at": 125}, "image": frame})["results"]
    check(not {("scene", "7"), ("marker", "1")} & {(x["type"], x["id"]) for x in like},
          "with a frame, the item's own scene is still left out")

    # a changed thumbnail is read again; a removed item leaves the index
    old = FakeStash.query
    def changed(self, q):
        out = old(self, q)
        if "findImages" in q:
            imgs = out["findImages"]["images"][:2]
            imgs[1]["paths"]["thumbnail"] = "http://s/image/t3?t=2"
            return {"findImages": {"images": imgs}}
        return out
    FakeStash.query = changed
    reads.clear()
    r = sn.build_search(conn)
    FakeStash.query = old
    check([u for u in reads if not u.endswith("/vtt/thumbs")] == ["http://s/image/t3?t=2"] and r["image"] == 2 and r["pictures"] == 11,
          f"only the changed thumbnail is read; the removed image is dropped ({reads}, {r})")
    health = sn.search_health(conn)
    check(health["pictures"] == 11 and health["model"] == sn.CLIP_MODEL and health["built_at"], "health reports the index")

    # a broken sprite falls back to decoded frames
    def broken(sprite, cues): raise RuntimeError("bad sprite")
    sn.sprite_tiles = broken
    pics = sn.search_pictures(FakeStash({}), "scene:9", ("sprite", "http://s/scene/9/vtt/sprite",
                                                         "http://s/scene/9/vtt/thumbs", "/v/1.mp4", 150))
    check([k for k, _, _ in pics] == ["scene:9@25.0", "scene:9@75.0", "scene:9@125.0"], "a broken sprite falls back to frames")
    sn.sprite_tiles = fake_tiles

    # levels: every 3rd or 9th tile of a scene, named by key so a change of level keeps the tiles it still reads
    how = ("sprite", "http://s/scene/9/vtt/sprite", "http://s/scene/9/vtt/thumbs", "/v/1.mp4", 150)
    full = sn.search_pictures(FakeStash({}), "scene:9", how)
    sn.SEARCH_LEVEL = "fewer"
    fewer = sn.search_pictures(FakeStash({}), "scene:9", how, reuse={full[1][1]: "v"})
    check([k for k, _, _ in fewer] == [k for k, _, _ in full][1::3] and all(p.startswith("/v/1.mp4#") for _, p, _ in fewer),
          f"fewer: every 3rd tile, each named by its file and second ({len(full)} tiles, {len(fewer)} read)")
    check(fewer[0][2] is None and all(b for _, _, b in fewer[1:]), "a tile read before isn't read again")
    check(sn.level_mark() == "#fewer" and all(src.endswith("#fewer") for k, (src, _) in sn.Stash.search_sources(FakeStash({})).items()
                                                  if k.startswith("scene:")),
          "a scene's src names the level, so a change of level reads it again")
    sn.SEARCH_LEVEL = "all"
    stored = {p for p in sn.search.Index(np, sn.data_dir(conn), sn.CLIP_MODEL).pictures()}
    check(any("#2@" in p for p in stored),
          "scene tiles are stored named by their file and second, so a change of level reuses them")
finally:
    sn.SEARCH_LEVEL = "all"
    shutil.rmtree(tmp, ignore_errors=True)

# failures: an unreadable item waits until it changes (or StashNet's version does); others are retried
import json, urllib.error
class FailStash(FakeStash):
    SRC = {"image:20": "bad"}
    def search_sources(self):
        return {"image:1": ("t1", ("url", "http://s/image/t1")),
                "image:20": (self.SRC["image:20"], ("frame", "/broken.mp4", None)),
                "image:21": ("flaky", ("url", "http://s/flaky"))}
    def get(self, url):
        reads.append(url)
        if url.endswith("flaky"):
            raise urllib.error.URLError("Immich ML restarting")
        return url.split("/")[-1].encode()
def broken_frame(path, seconds, scale=None):
    reads.append(path)
    raise sn.Unreadable("moov atom not found")
_stash, _frame = sn.Stash, sn.extract_frame
sn.Stash, sn.extract_frame = FailStash, broken_frame
tmp = tempfile.mkdtemp(); conn = {"Dir": tmp}
try:
    r = sn.build_search(conn)
    failed = json.load(open(os.path.join(sn.data_dir(conn), "search", "failed.json")))
    check(r["failed"] == 1 and r["unreadable"] == 1 and set(failed) == {"image:20"} and failed["image:20"]["src"] == "bad",
          f"an unreadable file is remembered, a network error isn't ({r}, {failed})")
    reads.clear()
    r = sn.build_search(conn)
    check("/broken.mp4" not in reads and "http://s/flaky" in reads and r["unreadable"] == 1,
          f"next update: the unreadable item is skipped, the other failure retried ({reads})")
    FailStash.SRC["image:20"] = "bad, replaced"
    reads.clear()
    sn.build_search(conn)
    check("/broken.mp4" in reads, "an unreadable item is read again once it changes")
    reads.clear()
    version, sn.VERSION = sn.VERSION, "99"
    sn.build_search(conn)
    sn.VERSION = version
    check("/broken.mp4" in reads, "and again after StashNet's version changes")
    sn.extract_frame = fake_frame
    sn.build_search(conn)
    failed = json.load(open(os.path.join(sn.data_dir(conn), "search", "failed.json")))
    check(failed == {}, f"an item read at last leaves failed.json ({failed})")
finally:
    sn.Stash, sn.extract_frame = _stash, _frame
    shutil.rmtree(tmp, ignore_errors=True)

# markers and clips: frames spread over them, not only their first moment
class ClipStash(FakeStash):
    def query(self, q):
        if "findSceneMarkers" in q:
            scene = {"files": [{"path": "/v/3.mp4", "duration": 600, "size": 7}]}
            return {"findSceneMarkers": {"scene_markers": [
                {"id": "5", "screenshot": "http://s/marker/m5", "stream": "http://s/marker/p5", "seconds": 100,
                 "end_seconds": None, "scene": scene},
                {"id": "6", "screenshot": "http://s/marker/m6", "seconds": 200, "end_seconds": 212, "scene": scene},
                {"id": "7", "screenshot": "http://s/marker/m7", "seconds": 590, "end_seconds": None, "scene": scene},
                {"id": "8", "screenshot": "http://s/marker/m8", "seconds": 5, "scene": {"files": []}},
                {"id": "9", "screenshot": None, "seconds": 5, "scene": {"files": []}}]}}
        if "findImages" in q:
            return {"findImages": {"images": [
                {"id": "4", "paths": {"thumbnail": "http://s/image/t4"},
                 "visual_files": [{"path": "/c/4.mp4", "duration": 60, "size": 3}]},
                {"id": "5", "paths": {}, "visual_files": [{"path": "/i/5.jpg"}]}]}}
        return super().query(q)
stash = ClipStash({})
sources = stash.marker_sources()
check(sources["marker:5"][1] == ("clip", "http://s/marker/m5", "http://s/marker/p5", "/v/3.mp4", 7, 100.0, 120.0),
      f"a marker without an end covers {sn.MARKER_LENGTH} s ({sources['marker:5']})")
check(sources["marker:6"][1][5:] == (200.0, 212.0) and sources["marker:7"][1][5:] == (590.0, 600),
      "a marker with an end covers up to it; none runs past the scene's end")
check(sources["marker:8"] == ("http://s/marker/m8", ("url", "http://s/marker/m8")) and "marker:9" not in sources,
      "a marker whose scene has no file keeps its screenshot alone")
check(sources["marker:5"][0] != sources["marker:6"][0] and "100.0-120.0" in sources["marker:5"][0],
      "a marker's src carries its range, so moving it reads it again")
images = stash.image_sources()
check(images["image:4"][1] == ("clip", None, None, "/c/4.mp4", 3, 0.0, 60)
      and images["image:5"][1] == ("frame", "/i/5.jpg", None),
      "an image that is a clip is read from frames over it, a still image without a thumbnail from its file")
check(sn.search_times(100, 120, 4, (3, 8)) == [102.0, 106.0, 110.0, 114.0, 118.0]
      and len(sn.search_times(0, 600, 4, (3, 8))) == 8 and len(sn.search_times(590, 600, 4, (3, 8))) == 3,
      "one frame per 4 s, 3 to 8 of them, centred")

runs = []
def fake_frames(path, times, start, end, keyframes=True):
    """The preview (a temp file) shows heels at 10 s in and two keyframe-like stills around it; videos show their
    second. A clip (/c/) has no keyframe at its times."""
    source = path if path.startswith(("/v/", "/c/")) else "preview"
    runs.append((source, start, end, keyframes))
    if source.startswith("/c/") and keyframes:
        return []
    if source == "preview":
        return [(t, b"heels" if t == 10.0 else (b"key-a" if t < 10 else b"key-b")) for t in times]
    return [(t, str(t).encode()) for t in times]
sn.extract_frames = fake_frames
pics = sn.clip_pictures(stash, "marker:5", sources["marker:5"][1])
check([k for k, _, _ in pics] == ["marker:5@100.0", "marker:5@102.0", "marker:5@110.0", "marker:5@114.0"]
      and runs == [("preview", 0, 20, False)],
      f"a marker's first 20 s come from its preview in one exact run; a frame like one already read is dropped ({pics}, {runs})")
check(pics[1][1] == "/v/3.mp4#7@102.0" and pics[0][1] == "http://s/marker/m5", "each picture names what it is")
runs.clear()
pics = sn.clip_pictures(stash, "marker:6", sources["marker:6"][1])
check(runs == [("/v/3.mp4", 200.0, 212.0, True)] and len(pics) == 4,
      f"without a preview, the scene's keyframes over the range in one run ({runs})")
runs.clear()
long = ("clip", "http://s/marker/m5", "http://s/marker/p5", "/v/3.mp4", 7, 100.0, 140.0)
pics = sn.clip_pictures(stash, "marker:5", long)
check(runs == [("preview", 0, 20, False), ("/v/3.mp4", 120.0, 140.0, True)]
      and [k for k, _, _ in pics][-1] == "marker:5@137.5",
      f"a marker longer than its preview: the rest from the scene ({runs}, {[k for k, _, _ in pics]})")
runs.clear()
sn.extract_frame = lambda path, seconds, scale=None: f"seek{seconds}".encode()
pics = sn.clip_pictures(stash, "marker:5", long[:5] + (100.0, 200.0))
check(runs == [("preview", 0, 20, False)] and len(pics) == 9,
      f"past 30 s of a scene, each frame is sought instead of decoding every keyframe ({runs})")
sn.extract_frame = fake_frame
runs.clear()
pics = sn.clip_pictures(stash, "image:4", images["image:4"][1])
check([k for k, _, _ in pics] == [f"image:4@{t}" for t in (3.8, 11.2, 18.8, 26.2, 33.8, 41.2, 48.8, 56.2)]
      and [r[3] for r in runs] == [True, False],
      f"a clip without a keyframe at its times: every frame decoded, 8 frames ({[k for k, _, _ in pics]}, {runs})")
reuse = {"http://s/marker/m5": "old shot", "/v/3.mp4#7@102.0": "old frame"}
pics = sn.clip_pictures(stash, "marker:5", sources["marker:5"][1], reuse)
check([p[2] for p in pics][:2] == [None, None] and all(p[2] for p in pics[2:]),
      "pictures already in the index aren't fetched or embedded again")
def no_keyframe(path, times, start, end, keyframes=True):
    if keyframes:
        raise sn.Unreadable("Conversion failed!")  # what ffmpeg says when no keyframe is at or after the times
    return [(t, str(t).encode()) for t in times]
sn.extract_frames = no_keyframe
check(len(sn.video_frames("/c/4.mp4", [1.0, 3.0], 0, 4.4, 120)) == 2,
      "a short clip whose keyframe pass fails is decoded frame by frame")
sn.extract_frames = lambda *a, **k: (_ for _ in ()).throw(RuntimeError("bad preview"))
try:
    sn.clip_pictures(stash, "marker:5", sources["marker:5"][1])
    check(False, "a failing decode fails the item")
except RuntimeError:
    check(True, "a failing preview falls back to the scene, and a failing scene fails the item (retried next update)")

idx = search.Index(np, tempfile.mkdtemp(), sn.CLIP_MODEL)
rows = [("marker:5@100.0", "s", look("kitchen"), "http://s/marker/m5"), ("marker:5@110.0", "s", look("beach", 0.05), "/v/3.mp4#7@110.0"),
        ("marker:6@200.0", "s", look("kitchen")), ("image:1", "t1", look("beach", 0.6))]
idx.save(rows)
idx = search.Index(np, os.path.dirname(idx.dir), sn.CLIP_MODEL)
found = idx.rank(CONCEPT["beach"])
check(found[0] == {**found[0], "type": "marker", "id": "5", "at": 110.0} and len([x for x in found if x["id"] == "5"]) == 1,
      f"a marker found by a later frame, listed once at that frame ({found})")
mean = idx.vector_of("marker", "5")
check(abs(float(np.linalg.norm(mean)) - 1) < 1e-3 and np.allclose(idx.vector_of("marker", "5", 109), rows[1][2], atol=1e-3),
      "a marker's vector: the average of its frames, or the frame nearest `at`")
check(set(idx.pictures()) == {"http://s/marker/m5", "/v/3.mp4#7@110.0", "t1"},
      f"stored pictures: frames by their pic, single pictures by their src ({set(idx.pictures())})")
check(set(idx.pictures(["marker:5"])) == {"http://s/marker/m5", "/v/3.mp4#7@110.0"}
      and np.allclose(idx.pictures()["/v/3.mp4#7@110.0"], rows[1][2], atol=1e-3),
      "a frame's pic is kept through a save and load, with its vector")
shutil.rmtree(os.path.dirname(idx.dir), ignore_errors=True)
sn.extract_frame = fake_frame

# the index on disk: segments, merged and compacted as updates pile up; a format-1 index is read, then converted
root = tempfile.mkdtemp()
try:
    folder = os.path.join(root, "search")
    os.makedirs(folder)
    old_rows = [{"key": "scene:3@5.0", "src": "s3"}, {"key": "scene:3@15.0", "src": "s3", "pic": "/v/3#1@15.0"},
                {"key": "image:4", "src": "t4"}]
    vecs = np.stack([look("snow"), look("beach", 0.05), look("kitchen")]).astype("<f2")
    vecs.tofile(os.path.join(folder, "vectors.f16"))
    with open(os.path.join(folder, "entries.jsonl"), "w") as f:
        f.write("".join(json.dumps(r) + "\n" for r in old_rows))
    with open(os.path.join(folder, "manifest.json"), "w") as f:
        json.dump({"format": 1, "model": sn.CLIP_MODEL, "dim": D, "items": 3, "updated_at": 1}, f)
    idx = search.Index(np, root, sn.CLIP_MODEL)
    found = idx.rank(CONCEPT["beach"])
    check(len(idx) == 3 and found[0] == {**found[0], "type": "scene", "id": "3", "at": 15.0}
          and idx.sources() == {"scene:3": "s3", "image:4": "t4"} and set(idx.pictures()) == {"/v/3#1@15.0", "t4", "s3@5.0"},
          f"a format-1 index is read as it is ({found})")
    idx.update([])
    check(not {"vectors.f16", "entries.jsonl"} & set(os.listdir(folder))
          and json.load(open(os.path.join(folder, "manifest.json")))["format"] == search.FORMAT,
          "the next update converts it to segments")
    idx = search.Index(np, root, sn.CLIP_MODEL)
    check(len(idx) == 3 and idx.rank(CONCEPT["beach"])[0]["at"] == 15.0 and set(idx.pictures()) == {"/v/3#1@15.0", "t4", "s3@5.0"},
          "converted, it ranks and remembers its pictures the same")

    for n in range(100, 160):  # updates of one item each: segments are merged as they pile up
        idx.update([(f"image:{n}", f"t{n}", [(f"image:{n}", look("kitchen"), None)])])
    segments = len(idx.segments)
    check(segments < 12 and len(idx) == 63 and idx.counts() == {"marker": 0, "image": 61, "scene": 1},
          f"60 updates leave a few segments ({segments}), and every row")
    idx.update([("image:4", "t4b", [("image:4", look("snow"), None)])], drop=[f"image:{n}" for n in range(100, 150)])
    idx = search.Index(np, root, sn.CLIP_MODEL)
    check(len(idx) == 13 and idx.sources()["image:4"] == "t4b" and "image:120" not in idx.sources()
          and sum(s.rows for s in idx.segments) < 13 / (1 - search.DEAD_SHARE) + 1,
          f"a replaced item keeps its new rows only; dropped rows are compacted away ({[s.rows for s in idx.segments]})")
    check(idx.rank(CONCEPT["snow"], ("image",))[0]["id"] == "4" and idx.vector_of("image", "120") is None,
          "a replaced item ranks by its new vector, a dropped one is gone")
    named = {f for f in os.listdir(folder) if f.startswith("s")}
    live = {f"{s.name}.{e}" for s in idx.segments for e in ("vectors.f16", "codes.npy", "at.npy", "items.jsonl")}
    live |= {f"{s.name}.del{s.deleted}.npy" for s in idx.segments if s.deleted}
    # on Windows, a vector file that an open index still maps stays until a later update (see Index._write_manifest)
    leftover = named - live
    check(leftover == set() or (os.name == "nt" and all(f.endswith(".vectors.f16") for f in leftover)),
          f"files of replaced segments are removed ({leftover})")
    with search.update_lock(root):
        try:
            with search.update_lock(root):
                check(False, "a second update while one runs is refused")
        except RuntimeError as e:
            check("already being updated" in str(e), f"a second update while one runs is refused ({e})")
    with search.update_lock(root):
        check(True, "the lock is free again once the update ends")
    reuse = idx.pictures(["scene:3"])
    idx.update([], drop=["scene:3"])
    check(np.allclose(reuse["/v/3#1@15.0"], vecs[1].astype(np.float32), atol=1e-3),
          "pictures taken before an update stay readable after it")
    many = search.Index(np, tempfile.mkdtemp(), sn.CLIP_MODEL)
    many.save([(f"marker:{n}@{t}.0", "m", look("kitchen" if n % 7 else "beach")) for n in range(1, 3000) for t in (1, 2)])
    old, search.CHUNK = search.CHUNK, 64  # several chunks per segment
    try:
        top = many.rank(CONCEPT["beach"], limit=10)
        names, means = many.item_vectors("marker")
        check(len(top) == 10 and all(int(r["id"]) % 7 == 0 for r in top) and len(names) == 2999
              and np.allclose(means[names.index(("marker", "7"))], many.vector_of("marker", "7"), atol=1e-3),
              "ranking and item averages read in chunks agree with the whole")
        threads, search.THREADS = search.THREADS, 4
        try:
            check(many.rank(CONCEPT["beach"], limit=10) == top, "a search on several threads ranks the same")
        finally:
            search.THREADS = threads
    finally:
        search.CHUNK = old
        shutil.rmtree(os.path.dirname(many.dir), ignore_errors=True)
finally:
    shutil.rmtree(root, ignore_errors=True)

# the real cutting, on a 2x2 sprite of solid colours (needs ffmpeg)
if shutil.which("ffmpeg"):
    import subprocess
    sprite = subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "color=red:s=160x90", "-f", "lavfi", "-i",
                             "color=blue:s=160x90", "-f", "lavfi", "-i", "color=green:s=160x90", "-filter_complex",
                             "[0][1][2][2]xstack=inputs=4:layout=0_0|w0_0|0_h0|w0_h0", "-frames:v", "1", "-f",
                             "image2pipe", "-c:v", "mjpeg", "-"], capture_output=True).stdout
    cues = sn.vtt_cues(VTT)[:3]  # the fourth tile has no cue
    tiles = real_tiles(sprite, cues)
    check([t for t, _ in tiles] == [5.0, 15.0, 25.0] and all(b[:2] == b"\xff\xd8" for _, b in tiles),
          "a real sprite is cut into one jpeg per cue, the cue-less tile skipped")
    check(sn.vtt_cues("WEBVTT\n\n01:02:03.500 --> 01:02:04.000\nx.jpg#xywh=0,0,160,90\n")[0][:2] == (3723.5, 3724.0),
          "vtt times with hours")

    # pictures for Immich ML: readable ones as they are, others converted, the rest refused with a reason
    check(sn.as_picture(sprite) is sprite, "a jpeg goes to Immich ML unchanged")
    tiff = subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "color=red:s=64x64", "-frames:v", "1",
                           "-f", "image2pipe", "-c:v", "tiff", "-"], capture_output=True).stdout
    check(sn.as_picture(tiff)[:3] == b"\xff\xd8\xff", "another format ffmpeg reads becomes a jpeg")
    for data, reason in ((b"<!DOCTYPE html><html><body>Login</body></html>", "web page"),
                         (b"\x00\x01garbage" * 8, "not a picture"), (b"", "empty")):
        try:
            sn.as_picture(data)
            check(False, f"{reason}: refused")
        except RuntimeError as e:
            check(reason in str(e), f"{reason}: refused before Immich ML ({e})")
    try:
        svg = sn.as_picture(b'<svg xmlns="http://www.w3.org/2000/svg" width="8" height="8"><rect width="8" height="8"/></svg>')
        check(svg[:3] == b"\xff\xd8\xff", "SVG becomes a jpeg where ffmpeg has librsvg")
    except RuntimeError as e:
        check("SVG" in str(e), f"SVG refused where ffmpeg can't read it ({e})")
print("all search tests passed")

# a scene read from decoded frames is read again once Stash has made its sprite
CUES = "\n\n".join(f"00:00:{i:02d}.000 --> 00:00:{i + 1:02d}.000\ns.jpg#xywh={i},0,1,1" for i in range(40))
class Sprited:
    def get(self, url):
        if url == "none": raise RuntimeError("404")
        return CUES.encode()
class Counted:
    def picture_counts(self, kind): return {"scene:1": 3, "scene:2": 3, "scene:3": 40}
how = lambda vtt: ("sprite", "s", vtt, "/v.mp4", 100)
sources = {"scene:1": ("a", how("vtt")), "scene:2": ("b", how("none")), "scene:3": ("c", how("vtt"))}
got = sn.scenes_with_new_sprite(Sprited(), Counted(), sources, {"scene:1": "a", "scene:2": "b", "scene:3": "c"})
assert got == {"scene:1"}, got
print("PASS only a scene read without the sprite it now has is read again")
class Markers(sn.Stash):
    def __init__(self): pass
    def query(self, q):
        video = {"files": [{"path": "/v.mp4", "duration": 100, "size": 1}]}
        return {"findSceneMarkers": {"scene_markers": [
            {"id": "1", "seconds": 150, "screenshot": "u1", "scene": video},
            {"id": "2", "seconds": 5, "screenshot": "u2", "scene": {"files": []}}]}}
assert list(Markers().marker_sources()) == ["marker:2"], list(Markers().marker_sources())
print("PASS a marker past the end of its video has nothing to read")

# a long update stores what it has read every SEARCH_SAVE_SECONDS, not only every 500 items: on a CPU 500 scenes
# take hours, and a stopped update would otherwise keep nothing of them
class SavingIndex:
    def __init__(self): self.saves = []
    def update(self, batch, drop=()): self.saves.append([item for item, _, _ in batch])
saving, real_pictures, real_save = SavingIndex(), sn.search_pictures, sn.SEARCH_SAVE_SECONDS
sn.search_pictures = lambda stash, item, how, reuse=(): [(f"{item}#0", item, b"img")]
real_vector, sn.ml_image_vector = sn.ml_image_vector, lambda image: np.zeros(4, np.float32)
todo = [(f"scene:{n}", f"src{n}", None) for n in range(5)]
sn.SEARCH_SAVE_SECONDS = 0
sn.read_into_index(None, saving, todo)
check(sorted(i for s in saving.saves for i in s) == sorted(t[0] for t in todo) and len(saving.saves) >= 2,
      f"with the save time passed, each item read is stored right away ({len(saving.saves)} saves)")
saving.saves.clear(); sn.SEARCH_SAVE_SECONDS = 3600
sn.read_into_index(None, saving, todo)
check(len([s for s in saving.saves if s]) == 1, "within the save time, the items are stored together at the end")

# one slow item doesn't hold back the others: they're stored while it is still being read, and it is named in the log
import threading
release, logged, real_log, real_slow = threading.Event(), [], sn.log, sn.SEARCH_SLOW_SECONDS
def slow_pictures(stash, item, how, reuse=()):
    if item == "scene:0":
        release.wait(10)
    return [(f"{item}#0", item, b"img")]
sn.search_pictures, sn.SEARCH_SAVE_SECONDS, sn.SEARCH_SLOW_SECONDS = slow_pictures, 0, 0
sn.log = lambda level, msg: logged.append((level, msg))
real_wait = sn.wait
def wait_then_release(fs, timeout=None, return_when=None):
    out = real_wait(fs, timeout=0.2, return_when=return_when)
    if len(fs) == 1:  # only the slow item is left
        release.set()
    return out
sn.wait = wait_then_release
saving.saves.clear()
sn.read_into_index(None, saving, todo)
sn.wait, sn.log, sn.SEARCH_SLOW_SECONDS = real_wait, real_log, real_slow
first = [i for s in saving.saves for i in s]
check(first[-1] == "scene:0" and sorted(first) == sorted(t[0] for t in todo),
      "the other items are stored before the slow one finishes")
check(any(level == "w" and "scene:0" in msg for level, msg in logged), "the slow item is named in the log")

# a save that fails ends the update at once: the queued items aren't all read first
import subprocess as _sp
class BrokenIndex:
    def update(self, batch, drop=()):
        if batch: raise OSError("No space left on device")
reads = []
def counted(stash, item, how, reuse=()):
    reads.append(item); time.sleep(0.01); return [(f"{item}#0", item, b"img")]
sn.search_pictures, sn.SEARCH_SAVE_SECONDS = counted, 0
many = [(f"image:{n}", f"src{n}", None) for n in range(400)]
try:
    sn.read_into_index(None, BrokenIndex(), many); raised = False
except OSError:
    raised = True
check(raised and len(reads) < 100, f"a failing save stops the update at once ({len(reads)} of 400 read)")

# the ML server going down stops the update after SEARCH_FAILS_IN_A_ROW, keeping what was read
saving.saves.clear(); reads.clear()
def down(image): raise ConnectionRefusedError("Connection refused")
sn.search_pictures, sn.ml_image_vector, sn.SEARCH_SAVE_SECONDS = counted, down, 3600
added, failed, stopped = sn.read_into_index(None, saving, many)
check(stopped and "Connection refused" in stopped and len(reads) < 100 and not any(lasting for *_, lasting in failed),
      f"the ML server down: the update stops ({len(reads)} of 400 read), nothing marked unreadable")

# a changed item keeps its old entry until its new one is stored; one read for good is dropped
saving.saves.clear(); sn.ml_image_vector = lambda image: np.zeros(4, np.float32)
class DropIndex:
    def __init__(self): self.drops = []
    def update(self, batch, drop=()): self.drops += list(drop)
def some_fail(stash, item, how, reuse=()):
    if item == "scene:1": raise ConnectionError("Stash went away")
    if item == "scene:2": raise sn.Unreadable("not a video")
    return [(f"{item}#0", item, b"img")]
sn.search_pictures, dropping = some_fail, DropIndex()
sn.read_into_index(None, dropping, todo, drop=["scene:0", "scene:1", "scene:2"])
check(sorted(dropping.drops) == ["scene:0", "scene:2"],
      f"old entries go when replaced or unreadable, not when a read may pass next time ({dropping.drops})")

# an ffmpeg timeout counts the updates in a row; after SEARCH_TIMEOUTS the item waits until it changes
def hangs(stash, item, how, reuse=()): raise _sp.TimeoutExpired(["ffmpeg"], 120)
sn.search_pictures = hangs
_, failed, _ = sn.read_into_index(None, saving, todo[:1])
error = failed[0][2]
check(error == "ffmpeg timed out after 120 s" and not failed[0][3], "an ffmpeg timeout is named and retried")
e1, l1 = sn.timed_out(error, None); e2, l2 = sn.timed_out(error, e1); e3, l3 = sn.timed_out(error, e2)
check(not l1 and not l2 and l3 and e3.endswith("(3 updates in a row)"), f"three updates in a row: unreadable ({e3})")
check(sn.timed_out("Connection refused", e2) == ("Connection refused", False), "other errors are always retried")
sn.search_pictures, sn.ml_image_vector, sn.SEARCH_SAVE_SECONDS = real_pictures, real_vector, real_save
print("all search save tests passed")
