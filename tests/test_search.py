"""Offline test of visual search: the index (search.py) and the plugin's index/search/similar modes, with Immich ML
and Stash faked. Run: python3 tests/test_search.py (needs numpy)."""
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

def fake_frame(path, seconds):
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
    r = sn.build_search(conn)
    check(r["items"] == 12 and r["new"] == 12 and (r["marker"], r["image"], r["scene"]) == (2, 3, 2),
          f"build reads 2 markers, 3 thumbnails, 3 decoded frames and 4 sprite tiles ({r})")
    check(sorted(k for k in sn.search.Index(np, sn.data_dir(conn), sn.CLIP_MODEL).keys if k.startswith("scene:8@"))
          == ["scene:8@15.0", "scene:8@25.0", "scene:8@35.0", "scene:8@5.0"], "sprite tiles keyed at their cue's middle")
    reads.clear()
    r = sn.build_search(conn)
    check(r["new"] == 0 and not reads, "a second build reads nothing unchanged")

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
    check(reads == ["http://s/image/t3?t=2"] and r["image"] == 2 and r["items"] == 11,
          f"only the changed thumbnail is read; the removed image is dropped ({reads}, {r})")
    health = sn.search_health(conn)
    check(health["items"] == 11 and health["model"] == sn.CLIP_MODEL and health["built_at"], "health reports the index")

    # a broken sprite falls back to decoded frames
    def broken(sprite, cues): raise RuntimeError("bad sprite")
    sn.sprite_tiles = broken
    pics = sn.search_pictures(FakeStash({}), "scene:9", ("sprite", "http://s/scene/9/vtt/sprite",
                                                         "http://s/scene/9/vtt/thumbs", "/v/1.mp4", 150))
    check([k for k, _ in pics] == ["scene:9@25.0", "scene:9@75.0", "scene:9@125.0"], "a broken sprite falls back to frames")
    sn.sprite_tiles = fake_tiles
finally:
    shutil.rmtree(tmp)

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
