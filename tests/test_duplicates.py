"""Offline test of duplicate clips: which look-alike clips count as the same clip, which copy is kept and the frame
hash cache. Stash and ffmpeg are faked. Run: python3 tests/test_duplicates.py (needs numpy)."""
import glob, json, os, shutil, sys, tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "stashnet"))
import numpy as np
import search
import stashnet as sn
sn.np = np

def clips(conn):
    return sn.duplicates(conn, {})["groups"]


def ids(groups):
    """[[kept, *others]] of groups of clips."""
    return [[g["keep"]["id"], *(r["id"] for r in g["copies"] + g["cuts"])] for g in groups]


def check(c, m): print(("PASS " if c else "FAIL ") + m); assert c, m

rng = np.random.default_rng(2)
def unit(v): return v / np.linalg.norm(v)
look = unit(rng.normal(size=16))
def near(v, noise): return unit(v + noise * unit(rng.normal(size=16)))

# 1 and 2: the same clip at two resolutions; 3: another clip cut from the same video (looks alike, frames
# differ); 4: a third copy of 1, smaller; 5: unreadable; 6: looks different; 7: a longer clip; 8: a shorter, sharper
# cut of 7 starting 1 s in; 10: too short to tell (2.5 s); 11: opens like 7 for 1 s, then differs; 12: opens like 7
# for 3 s, then differs (a compilation that starts with 7)
CLIPS = {
    "1": dict(path="/c/1.mp4", duration=10, width=1280, height=720, bit_rate=4000, size=900, mod_time="t"),
    "2": dict(path="/c/2.mp4", duration=10, width=1920, height=1080, bit_rate=3000, size=800, mod_time="t"),
    "3": dict(path="/c/3.mp4", duration=12, width=1920, height=1080, bit_rate=3000, size=800, mod_time="t"),
    "4": dict(path="/c/4.mp4", duration=10, width=1280, height=720, bit_rate=4000, size=500, mod_time="t"),
    "5": dict(path="/c/5.mp4", duration=10, width=1920, height=1080, bit_rate=9000, size=999, mod_time="t"),
    "6": dict(path="/c/6.mp4", duration=10, width=640, height=360, bit_rate=1000, size=100, mod_time="t"),
    "7": dict(path="/c/7.mp4", duration=17, width=1920, height=1080, bit_rate=2000, size=700, mod_time="t"),
    "8": dict(path="/c/8.mp4", duration=4, width=3840, height=2160, bit_rate=9000, size=900, mod_time="t"),
    "10": dict(path="/c/10.mp4", duration=2.5, width=1920, height=1080, bit_rate=2000, size=700, mod_time="t"),
    "11": dict(path="/c/11.mp4", duration=12, width=1920, height=1080, bit_rate=2000, size=700, mod_time="t"),
    "12": dict(path="/c/12.mp4", duration=12, width=1920, height=1080, bit_rate=2000, size=700, mod_time="t"),
}
VEC = {"1": near(look, 0.05), "2": near(look, 0.05), "3": near(look, 0.1), "4": near(look, 0.05),
       "5": near(look, 0.05), "6": unit(rng.normal(size=16)), "7": near(look, 0.05), "8": near(look, 0.05),
       "10": near(look, 0.05), "11": near(look, 0.05), "12": near(look, 0.05)}
def frames(n): return [int(x) for x in rng.integers(0, 2**63, n)]
R, T = frames(40), frames(68)  # every frame of clip 1 and of clip 7, 4 a second
TIMELINE = {"/c/1.mp4": R, "/c/2.mp4": [x ^ 0b11 for x in R], "/c/4.mp4": R, "/c/3.mp4": frames(48),
            "/c/5.mp4": [], "/c/6.mp4": frames(40), "/c/7.mp4": T, "/c/8.mp4": [x ^ 0b11 for x in T[4:20]],
            "/c/10.mp4": T[4:14], "/c/11.mp4": T[:4] + frames(44), "/c/12.mp4": T[:12] + frames(36)}
reads, middles = [], []
real_hashes, real_at = sn.frame_hashes, sn.hashes_at
sn.frame_hashes = lambda path: reads.append(path) or {"seq": "".join(f"{x:016x}" for x in TIMELINE[path][:40])}
def fake_at(path, at, seconds):
    middles.append(path)
    first = int(max(at, 0) * sn.DUPLICATE_RATE)
    return np.array(TIMELINE[path][first:first + int(seconds * sn.DUPLICATE_RATE)], np.uint64)
sn.hashes_at = fake_at
BARS = set()  # paths of fake clips with black bars, whose picture inside them is another clip's
real_unboxed = sn.unboxed_hashes_at
sn.unboxed_hashes_at = lambda path, at, seconds: (fake_at(path if path not in BARS else "/c/3.mp4", at, seconds),
                                                  path in BARS)
h = lambda path: sn.frame_hashes(path)

SCENES, MARKERS, QUERIES = {}, {}, []
class FakeStash:
    def __init__(self, conn): pass
    def get(self, url): raise OSError("no preview")
    def query(self, q, variables=None):
        QUERIES.append(q)
        assert q.count("{") == q.count("}"), f"unbalanced query: {q}"
        if "findScenes" in q:
            return {"findScenes": {"scenes": [{"id": i, "files": [f]} for i, f in SCENES.items()]}}
        if "findSceneMarkers" in q:
            return {"findSceneMarkers": {"scene_markers": [
                {**m, "scene": {"id": m["scene"], "files": [SCENES[m["scene"]]]}} for m in MARKERS.values()]}}
        if "findImages" in q:
            return {"findImages": {"images": [{"id": i, "visual_files": [f]} for i, f in CLIPS.items()]
                                   + [{"id": "9", "visual_files": [{"path": "/c/still.jpg"}]}]}}
        raise AssertionError(f"only reads clips, never changes the library: {q}")
sn.Stash = FakeStash

tmp = tempfile.mkdtemp(); conn = {"Dir": tmp}
try:
    index = search.Index(np, sn.data_dir(conn), sn.CLIP_MODEL)
    index.save([(f"image:{i}", f"src{i}", v.astype(np.float32)) for i, v in VEC.items() if i != "2"]
               + [(f"image:2@{t}", "src2", VEC["2"].astype(np.float32)) for t in (1.0, 3.0)]
               + [("marker:1", "m", VEC["1"].astype(np.float32))])
    check(sn.cut_start(h("/c/8.mp4"), h("/c/7.mp4")) == 1.0 and sn.cut_start(h("/c/2.mp4"), h("/c/1.mp4")) == 0
          and sn.cut_start(h("/c/10.mp4"), h("/c/7.mp4")) is None and sn.cut_start(h("/c/11.mp4"), h("/c/7.mp4")) is None
          and sn.cut_start(h("/c/5.mp4"), h("/c/7.mp4")) is None and sn.cut_start(h("/c/12.mp4"), h("/c/7.mp4")) == 0,
          "an opening: the shorter clip's first 3 s turn up in the longer clip's first seconds")
    seq = lambda hashes: {"seq": "".join(f"{x:016x}" for x in hashes)}
    logo, black = [0b11111] * 8, [0] * 4  # a studio's logo (5 bits set: flat) and a fade from black
    detailed = [int(x) for x in rng.integers(0, 2**63, 1)] * 10  # a still, detailed logo: not flat, doesn't change
    a, b = frames(32), frames(32)
    check(sn.cut_start(seq(black + logo + a[:28]), seq(black + logo + b[:28])) is None
          and sn.cut_start(seq(detailed + a[:30]), seq(detailed + b[:30])) is None,
          "two scenes that only share their studio's intro (a fade, a flat or a still logo) don't open alike")
    check(sn.cut_start(seq(black + logo + a[:28]), seq(black + logo + [x ^ 1 for x in a[:28]])) == 0
          and sn.cut_start(seq(a[8:]), seq(black + logo + a)) == 5.0,
          "a copy with the same intro still opens alike, and a cut without the intro is found after it")
    check(sn.cut_start(seq([0] * 8 + [0b1111] * 32), seq([0] * 8 + [0b1111] * 32)) is None,
          "an opening that's flat all the way (black, then a dim plain picture) is no clue")
    intro = frames(12)  # a studio's animated intro, 3 s, in 14 scenes; scene 0 and 1 are the same scene
    scenes = [intro + frames(28) for _ in range(14)]
    scenes[1] = intro + [x ^ 1 for x in scenes[0][12:]]
    openings = {f"scene:{n}": seq(h) for n, h in enumerate(scenes)}
    pairs = {(f"scene:{a}", f"scene:{b}"): None for a in range(14) for b in range(14) if a != b}
    starts = sn.opening_starts(pairs, openings)
    check({p for p, start in starts.items() if start is not None} == {("scene:0", "scene:1"), ("scene:1", "scene:0")},
          "an intro many scenes share is looked past: only the scene that's the same after it still opens alike")
    check(sn.middle_matches(CLIPS["8"], CLIPS["7"], 1.0) and not sn.middle_matches(CLIPS["12"], CLIPS["7"], 0),
          "further in, a cut still matches; a clip that only shares the opening doesn't")
    BARS.add("/c/8.mp4")
    check(not sn.middle_matches(CLIPS["8"], CLIPS["7"], 1.0),
          "inside black bars, a clip with another picture doesn't match, though the whole frames do")
    BARS.clear()
    reads.clear(); middles.clear()
    groups = clips(conn)
    check(ids(groups) == [["2", "1", "4"], ["7", "8"]],
          f"1, 2 and 4 are one clip, the 1080p copy kept; 8 is a cut of 7 starting 1 s in, and the longer 7 is "
          f"kept though 8 is sharper; 3 (other moments), 5 (unreadable), 10 (too short to tell), 11 (diverges) "
          f"and 12 (only the opening is the same) aren't ({groups})")
    check(sorted(reads) == sorted(f"/c/{i}.mp4" for i in ("1", "2", "3", "4", "5", "7", "8", "10", "11", "12")),
          "only look-alike clips are read, not the different one or still images")
    check(set(middles) == {f"/c/{i}.mp4" for i in ("1", "2", "4", "7", "8", "12")},
          f"only pairs that open alike are read further in ({sorted(set(middles))})")
    reads.clear(); middles.clear()
    check(clips(conn) == groups and not reads and not middles,
          "a second run reads nothing: hashes and pair verdicts are cached")
    CLIPS["4"]["mod_time"] = "t2"
    clips(conn)
    check(reads == ["/c/4.mp4"] and set(middles) == {"/c/1.mp4", "/c/2.mp4", "/c/4.mp4"},
          f"a changed file is read again, and its pairs checked again ({sorted(set(middles))})")
    reads.clear()
    frames = os.path.join(sn.data_dir(conn), "search", "frames.json")
    with open(frames) as f:
        cache = json.load(f)
    cache[sn.clip_cache_key(CLIPS["1"])] = [1, 2, 3, 4]  # the format before start frames
    with open(frames, "w") as f:
        json.dump(cache, f)
    clips(conn)
    check(reads == ["/c/1.mp4"], "a hash cached in the old format is read again")
    with open(frames) as f:
        cache = json.load(f)
    for k in cache:
        if "\n" in k:
            cache[k] = True  # a verdict from before the check inside black bars
    with open(frames, "w") as f:
        json.dump(cache, f)
    middles.clear()
    check(clips(conn) == groups and middles, "verdicts of an older check are checked again")
    CLIPS["2"]["mod_time"] = "t3"
    reads.clear(); middles.clear()
    check(sn.prepare_duplicates(conn) == 2 and reads == ["/c/2.mp4"] and middles,
          "the search index update reads a changed clip and checks its pairs")
    reads.clear(); middles.clear()
    check(clips(conn) == groups and not reads and not middles,
          "after that, the duplicates call only compares what's saved")
    for f in glob.glob(os.path.join(sn.data_dir(conn), "search", "lookalikes", "unlike-*.npy")):
        os.remove(f)
    compared, real_cut = [], sn.cut_start
    sn.cut_start = lambda *a, **k: compared.append(1) or real_cut(*a, **k)
    first = clips(conn); before = len(compared); compared.clear()
    second = clips(conn); sn.cut_start = real_cut
    check(first == second == groups and len(compared) < before,
          f"pairs that don't open alike are remembered, so their openings aren't compared again ({before} -> {len(compared)})")
    real_typed, sn.typed_duplicates = sn.typed_duplicates, lambda conn, of, against: 1 / 0
    check(sn.prepare_duplicates(conn) is None, "a failure there doesn't fail the search index update")
    sn.typed_duplicates = real_typed
    check("tag_duplicates" not in sn.CAPABILITIES and not hasattr(sn, "tag_duplicates"),
          "there's no tagging mode: what to do with the copies is up to the caller")
finally:
    shutil.rmtree(tmp, ignore_errors=True)

# scenes and markers: scene 20 is clip 1 again (as sharp as clip 2, so it's kept over it); scene 21 is a long scene
# with clip 7 at 30 s, marked twice (markers 30 and 31); scene 22 shows something else
SCENES.update({
    "20": dict(path="/c/s20.mp4", duration=10, width=1920, height=1080, bit_rate=3000, size=800, mod_time="t"),
    "21": dict(path="/c/s21.mp4", duration=60, width=1920, height=1080, bit_rate=3000, size=9000, mod_time="t"),
    "22": dict(path="/c/s22.mp4", duration=10, width=1920, height=1080, bit_rate=3000, size=800, mod_time="t")})
MARKERS.update({"30": {"id": "30", "seconds": 30, "end_seconds": 47, "stream": "http://x/30.mp4", "scene": "21"},
                "31": {"id": "31", "seconds": 30, "end_seconds": None, "stream": None, "scene": "21"}})
def fresh(n): return [int(x) for x in rng.integers(0, 2**63, n)]
TIMELINE.update({"/c/s20.mp4": R, "/c/s21.mp4": fresh(120) + T + fresh(52), "/c/s22.mp4": fresh(40)})
for c in CLIPS.values():
    c["mod_time"] = "t"
tmp = tempfile.mkdtemp(); conn = {"Dir": tmp}
try:
    index = search.Index(np, sn.data_dir(conn), sn.CLIP_MODEL)
    index.save([(f"image:{i}", f"src{i}", v.astype(np.float32)) for i, v in VEC.items()]
               + [(f"{k}", k, near(look, 0.05).astype(np.float32))
                  for k in ("scene:20", "scene:21", "scene:22", "marker:30", "marker:31")])
    QUERIES.clear()
    legacy = sn.duplicates(conn, {})
    check(legacy["problem"] is None and ids(legacy["groups"]) == [["2", "1", "4"], ["7", "8"]]
          and not any("findScenes" in q or "findSceneMarkers" in q for q in QUERIES),
          "without of/against/item: clips against clips, and scenes and markers aren't even asked for")
    items = sn.duplicate_items(FakeStash(None), {"image", "scene", "marker"})
    check(items["marker:30"]["offset"] == 30 and items["marker:30"]["duration"] == 17
          and items["marker:31"]["duration"] == sn.MARKER_LENGTH and "image:9" not in items,
          "a marker is its span of the scene's file (20 s without an end); still images aren't items")
    pairs = sn.lookalike_pairs(index, items, set(items), set(items))
    check(("marker:30", "marker:31") not in pairs and ("marker:30", "scene:21") not in pairs
          and ("marker:31", "scene:21") not in pairs and ("image:7", "marker:30") in pairs,
          "two markers of one scene, and a marker and its own scene, are never compared")
    check(sn.lookalike_pairs(index, items, {"image:1"}, {k for k in items if k.startswith("scene:")})
          == [("image:1", "scene:20"), ("image:1", "scene:21"), ("image:1", "scene:22")],
          "only pairs between `of` and `against` are compared")
    saved = os.path.join(tmp, "lookalikes.json")
    every = set(items)
    check(sn.lookalike_pairs(index, items, every, every, saved) == pairs and os.path.exists(saved),
          "look-alike pairs are saved, the same as without saving")
    check(any("scene:22" in p for p in pairs), "scene 22 looks like others at first")
    index.update([("scene:22", "changed", [("scene:22", unit(rng.normal(size=16)).astype(np.float32), None)])],
                 drop=["image:6"])
    index = search.Index(np, sn.data_dir(conn), sn.CLIP_MODEL)
    full = sn.lookalike_pairs(index, items, every, every)
    again = sn.lookalike_pairs(index, items, every, every, saved)
    check(again == full and not any("scene:22" in p or "image:6" in p for p in again),
          "next run: a changed item's old pairs are gone and a removed item's too, as in a full compare")
    check(sn.lookalike_pairs(index, items, every, every, saved) == full, "and with nothing changed, the same")
    reads.clear(); middles.clear()
    groups = sn.duplicates(conn, {"of": ["image"], "against": ["image", "scene", "marker"]})["groups"]
    check(groups == [
        {"keep": {"type": "image", "id": "7"}, "copies": [], "cuts": [{"type": "image", "id": "8", "at": 1.0}],
         "markers": [{"type": "marker", "id": "30"}, {"type": "marker", "id": "31"}]},
        {"keep": {"type": "scene", "id": "20"},
         "copies": [{"type": "image", "id": "2"}, {"type": "image", "id": "1"}, {"type": "image", "id": "4"}],
         "cuts": [], "markers": []}],
        f"clips against everything: scene 20 kept over the equally sharp clip 2, 8 a cut of 7 at 1 s, and both "
        f"markers of 7's moment listed, never kept ({groups})")
    check("/c/s21.mp4" in reads or "/c/s21.mp4" in middles, "a marker is read from its scene's file at its start")
    reads.clear(); middles.clear()
    check(sn.duplicates(conn, {"of": ["scene"]}) == {"problem": None, "groups": []} and not middles,
          "scenes against scenes: scene 20 and 22 aren't the same, and nothing else is compared")
    with open(os.path.join(sn.data_dir(conn), "search", "frames.json")) as f:
        before = json.load(f)
    sn.duplicates(conn, {})
    with open(os.path.join(sn.data_dir(conn), "search", "frames.json")) as f:
        after = json.load(f)
    check(any(k.startswith("marker:") for k in after) and before.keys() == after.keys(),
          "a call for clips only keeps what's saved for scenes and markers")
    check(sn.asked_duplicates(conn) == [[["image"], ["image", "marker", "scene"]], [["scene"], ["scene"]]],
          "the combinations callers asked for are remembered")
    reads.clear(); middles.clear()
    check(sn.prepare_duplicates(conn) == 2 and not reads and not middles,
          "Update search index prepares them too, reading only what changed")
    check(sn.duplicates(conn, {"item": {"type": "image", "id": "7"}, "against": ["image", "marker"]})
          == {"problem": None, "copies": [], "cut_of": [], "cuts": [{"type": "image", "id": "8", "at": 1.0}],
              "markers": [{"type": "marker", "id": "30"}, {"type": "marker", "id": "31"}]},
          "one item: what's a cut of it, and the markers showing it")
    check(sn.duplicates(conn, {"item": {"type": "image", "id": "8"}})
          == {"problem": None, "copies": [], "cut_of": [{"type": "image", "id": "7", "at": 1.0}], "cuts": [], "markers": []},
          "one item, against its own type by default: what it's a cut of, and where")
    check(sn.duplicates(conn, {"item": {"type": "marker", "id": "30"}, "against": ["image", "scene"]})
          == {"problem": None, "copies": [{"type": "image", "id": "7"}], "cut_of": [],
              "cuts": [{"type": "image", "id": "8", "at": 1.0}], "markers": []},
          "a marker as the item: clip 7 is a copy of it, 8 a cut, its own scene isn't listed")
    check(sn.duplicates(conn, {"item": {"type": "image", "id": "9"}})["problem"] == "not_video"
          and sn.duplicates(conn, {"item": "http://stash/images/1", "against": "scene"})["copies"]
          == [{"type": "scene", "id": "20"}], "a still image is no item; a Stash link is")
    CLIPS["13"] = dict(CLIPS["1"])
    check(sn.duplicates(conn, {"item": {"type": "image", "id": "13"}})["problem"] == "not_indexed",
          "a clip added since the last index update says so")
    del CLIPS["13"]
    moved = dict(items["marker:30"], offset=31)
    check(sn.clip_cache_key(moved) != sn.clip_cache_key(items["marker:30"])
          and sn.clip_cache_key(items["scene:20"]) != sn.clip_cache_key(dict(items["scene:20"], type="image")),
          "a moved marker is read again; a scene's hashes are kept apart from a clip's")
    try:
        sn.duplicates(conn, {"of": ["gallery"]})
        check(False, "an unknown type is refused")
    except ValueError:
        check(True, "an unknown type is refused")
finally:
    shutil.rmtree(tmp, ignore_errors=True)

# the real hashing (needs ffmpeg): one test clip at two sizes and bitrates matches, a cut of it later in a longer
# clip matches, a different clip and one that only shares the opening don't
if shutil.which("ffmpeg"):
    import subprocess
    sn.hashes_at, sn.unboxed_hashes_at = real_at, real_unboxed
    tmp = tempfile.mkdtemp()
    try:
        def clip(name, size, src="testsrc2", extra=(), length=6):
            path = os.path.join(tmp, name)
            subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", f"{src}=size={size}:rate=10", "-t",
                            str(length), *extra, "-pix_fmt", "yuv420p", path], check=True)
            return dict(path=path, duration=length)
        big, small = clip("a.mp4", "1280x720"), clip("b.mp4", "320x180", extra=("-b:v", "50k"))
        other = clip("c.mp4", "1280x720", src="mandelbrot")
        hb, hs, ho = (real_hashes(c["path"]) for c in (big, small, other))
        check(sn.cut_start(hs, hb) == 0 and sn.middle_matches(small, big, 0),
              "a real clip at another size and bitrate matches")
        check(sn.cut_start(ho, hb) is None, "a different real clip doesn't")
        longer = clip("d.mp4", "640x360", length=12)
        later = dict(path=os.path.join(tmp, "e.mp4"), duration=5)  # 1.5 s to 6.5 s of the same video
        subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "testsrc2=size=1280x720:rate=10", "-ss", "1.5",
                        "-t", "5", "-pix_fmt", "yuv420p", later["path"]], check=True)
        start = sn.cut_start(real_hashes(later["path"]), real_hashes(longer["path"]))
        check(start is not None and sn.middle_matches(later, longer, start),
              f"a real cut starting 1.5 s into a longer clip, at another size, is found ({start})")
        def boxed(name, src):  # a 160x360 portrait picture in the middle of a black 640x360 frame
            path = os.path.join(tmp, name)
            subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", f"{src}=size=160x360:rate=10", "-t", "6",
                            "-vf", "pad=640:360:240:0", "-pix_fmt", "yuv420p", path], check=True)
            return real_unboxed(path, 1, 2)
        (inside, bars), (narrow, _) = boxed("g.mp4", "testsrc2"), boxed("h.mp4", "mandelbrot")
        (whole, no_bars) = real_unboxed(big["path"], 1, 2)
        check(bars and not no_bars, "black bars are found, and a full picture has none")
        check(not sn._close(inside, narrow), "inside the bars, two different pictures don't match")
        mixed = dict(path=os.path.join(tmp, "f.mp4"), duration=10)  # 4 s of the same video, then another
        subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "testsrc2=size=640x360:rate=10:duration=4",
                        "-f", "lavfi", "-i", "mandelbrot=size=640x360:rate=10:end_pts=60", "-filter_complex",
                        "[0:v][1:v]concat=n=2", "-t", "10", "-pix_fmt", "yuv420p", mixed["path"]], check=True)
        start = sn.cut_start(real_hashes(mixed["path"]), real_hashes(longer["path"]))
        check(start in (None, 0) and not sn.middle_matches(mixed, longer, 0),
              f"a real clip that only shares the opening isn't the same clip ({start})")
        preview = os.path.join(tmp, "p.mp4")  # Stash's marker preview: a small copy of the marker's span
        subprocess.run(["ffmpeg", "-v", "error", "-ss", "3", "-i", longer["path"], "-t", "5", "-vf", "scale=320:180",
                        "-pix_fmt", "yuv420p", preview], check=True)
        class PreviewStash:
            def get(self, url):
                with open(preview, "rb") as f:
                    return f.read()
        marker = dict(longer, type="marker", id="1", offset=3.0, duration=5.0, preview="p")
        from_preview = sn.opening_hashes(PreviewStash(), marker)
        from_scene = sn.opening_hashes(PreviewStash(), dict(marker, preview=None))
        check(sn.cut_start(from_preview, from_scene) == 0 and sn.cut_start(from_scene, real_hashes(later["path"]))
              is not None, "a marker read from its preview matches the same span read from the scene")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
