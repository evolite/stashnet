"""Offline test of search by look: the index (search.py) and the plugin's index/search/similar modes, with Immich ML
and Stash faked. Run: python3 tests/test_search.py (needs numpy)."""
import os, shutil, sys, tempfile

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
SCENE_FRAMES = {"/v/1.mp4": ["kitchen", "kitchen", "beach"]}
reads = []

class FakeStash:
    def __init__(self, conn): pass
    def get(self, url):
        reads.append(url); return url.split("/")[-1].split("?")[0].encode()
    def query(self, q):
        if "configuration" in q:
            return {"configuration": {"plugins": {}}}
        if "findSceneMarkers" in q:
            return {"findSceneMarkers": {"scene_markers": [{"id": "1", "screenshot": "http://s/marker/m1?t=1"},
                                                           {"id": "2", "screenshot": "http://s/marker/m2?t=1"}]}}
        if "findImages" in q:
            return {"findImages": {"images": [{"id": str(n), "paths": {"thumbnail": f"http://s/image/t{n}?t=1"},
                                               "visual_files": [{"path": f"/i/{n}.jpg"}]} for n in (1, 2, 3)]}}
        if "findScenes" in q:
            return {"findScenes": {"scenes": [{"id": "7", "files": [{"path": "/v/1.mp4", "duration": 150, "size": 9}]}]}}
        raise AssertionError(q)

def fake_frame(path, seconds):
    reads.append(f"{path}@{seconds}")
    times = sn.scene_search_times(150)
    return SCENE_FRAMES[path][times.index(seconds)].encode()

FakeStash.search_sources = sn.Stash.search_sources  # the real query-to-sources mapping, on the fake queries
sn.Stash, sn.extract_frame, sn.ml_reachable = FakeStash, fake_frame, (lambda: True)
sn.ml_image_vector = lambda b: look(SHOWS.get(b.decode(), b.decode()))
sn.ml_text_vector = lambda text: CONCEPT[text]

check(sn.scene_search_times(150) == [25.0, 75.0, 125.0], "a short scene gets the 3-frame minimum, centred")
check(len(sn.scene_search_times(7200)) == 12, "a long scene is capped at 12 frames")
check(search.parse_key("scene:7@75.0") == ("scene", "7", 75.0) and search.parse_key("image:3") == ("image", "3", None),
      "keys parse")

tmp = tempfile.mkdtemp(); conn = {"Dir": tmp}
try:
    check(sn.search_text(conn, {"text": "beach"})["problem"] == "index_empty", "search before a build: index_empty")
    r = sn.build_search(conn)
    check(r["items"] == 8 and r["new"] == 8 and (r["marker"], r["image"], r["scene"]) == (2, 3, 1),
          f"build reads 2 markers, 3 thumbnails and 3 scene frames ({r})")
    reads.clear()
    r = sn.build_search(conn)
    check(r["new"] == 0 and not reads, "a second build reads nothing unchanged")

    found = sn.search_text(conn, {"text": "beach"})["results"]
    top = [(x["type"], x["id"]) for x in found[:3]]
    check(set(top) == {("marker", "1"), ("image", "1"), ("scene", "7")}, f"beach finds the beach pictures first ({top})")
    scene = next(x for x in found if x["type"] == "scene")
    check(scene["at"] == 125.0, "a scene is listed once, at its best-matching frame")
    check(len([x for x in found if x["type"] == "scene"]) == 1, "the scene appears once")
    only = sn.search_text(conn, {"text": "snow", "types": ["image"]})["results"]
    check({x["type"] for x in only} == {"image"} and only[0]["id"] == "3", "types limits what is returned")

    like = sn.similar(conn, {"item": {"type": "marker", "id": "2"}})["results"]
    check(("marker", "2") not in [(x["type"], x["id"]) for x in like], "similar leaves the item itself out")
    check((like[0]["type"], like[0]["id"]) == ("image", "3"), "similar to a snow marker: the snow image first")
    like = sn.similar(conn, {"item": {"type": "scene", "id": "7", "at": 30}})["results"]
    check(like[0]["type"] == "image" and like[0]["id"] == "2", "a scene at a kitchen moment: the kitchen image first")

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
    check(reads == ["http://s/image/t3?t=2"] and r["image"] == 2 and r["items"] == 7,
          f"only the changed thumbnail is read; the removed image is dropped ({reads}, {r})")
    health = sn.search_health(conn)
    check(health["items"] == 7 and health["model"] == sn.CLIP_MODEL and health["built_at"], "health reports the index")
finally:
    shutil.rmtree(tmp)
print("all search tests passed")
