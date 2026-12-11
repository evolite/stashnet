"""Offline test of duplicate clips: which look-alike clips count as the same clip, which copy is kept and the frame
hash cache. Stash and ffmpeg are faked. Run: python3 tests/test_duplicates.py (needs numpy)."""
import json, os, shutil, sys, tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "stashnet"))
import numpy as np
import search
import stashnet as sn
sn.np = np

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
    return np.array(TIMELINE[path][first:first + seconds * sn.DUPLICATE_RATE], np.uint64)
sn.hashes_at = fake_at
BARS = set()  # paths of fake clips with black bars, whose picture inside them is another clip's
real_unboxed = sn.unboxed_hashes_at
sn.unboxed_hashes_at = lambda path, at, seconds: (fake_at(path if path not in BARS else "/c/3.mp4", at, seconds),
                                                  path in BARS)
h = lambda path: sn.frame_hashes(path)

class FakeStash:
    def __init__(self, conn): pass
    def query(self, q, variables=None):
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
    check(sn.middle_matches(CLIPS["8"], CLIPS["7"], 1.0) and not sn.middle_matches(CLIPS["12"], CLIPS["7"], 0),
          "further in, a cut still matches; a clip that only shares the opening doesn't")
    BARS.add("/c/8.mp4")
    check(not sn.middle_matches(CLIPS["8"], CLIPS["7"], 1.0),
          "inside black bars, a clip with another picture doesn't match, though the whole frames do")
    BARS.clear()
    reads.clear(); middles.clear()
    groups = sn.find_duplicates(conn)
    check(groups == [{"keep": "2", "others": ["1", "4"]}, {"keep": "7", "others": ["8"]}],
          f"1, 2 and 4 are one clip, the 1080p copy kept; 8 is a cut of 7 starting 1 s in, and the longer 7 is "
          f"kept though 8 is sharper; 3 (other moments), 5 (unreadable), 10 (too short to tell), 11 (diverges) "
          f"and 12 (only the opening is the same) aren't ({groups})")
    check(sorted(reads) == sorted(f"/c/{i}.mp4" for i in ("1", "2", "3", "4", "5", "7", "8", "10", "11", "12")),
          "only look-alike clips are read, not the different one or still images")
    check(set(middles) == {f"/c/{i}.mp4" for i in ("1", "2", "4", "7", "8", "12")},
          f"only pairs that open alike are read further in ({sorted(set(middles))})")
    reads.clear(); middles.clear()
    check(sn.find_duplicates(conn) == groups and not reads and not middles,
          "a second run reads nothing: hashes and pair verdicts are cached")
    CLIPS["4"]["mod_time"] = "t2"
    sn.find_duplicates(conn)
    check(reads == ["/c/4.mp4"] and set(middles) == {"/c/1.mp4", "/c/2.mp4", "/c/4.mp4"},
          f"a changed file is read again, and its pairs checked again ({sorted(set(middles))})")
    reads.clear()
    frames = os.path.join(sn.data_dir(conn), "search", "frames.json")
    with open(frames) as f:
        cache = json.load(f)
    cache[sn.clip_cache_key(CLIPS["1"])] = [1, 2, 3, 4]  # the format before start frames
    with open(frames, "w") as f:
        json.dump(cache, f)
    sn.find_duplicates(conn)
    check(reads == ["/c/1.mp4"], "a hash cached in the old format is read again")
    with open(frames) as f:
        cache = json.load(f)
    for k in cache:
        if "\n" in k:
            cache[k] = True  # a verdict from before the check inside black bars
    with open(frames, "w") as f:
        json.dump(cache, f)
    middles.clear()
    check(sn.find_duplicates(conn) == groups and middles, "verdicts of an older check are checked again")
    CLIPS["2"]["mod_time"] = "t3"
    reads.clear(); middles.clear()
    check(sn.prepare_duplicates(conn) == 2 and reads == ["/c/2.mp4"] and middles,
          "the search index update reads a changed clip and checks its pairs")
    reads.clear(); middles.clear()
    check(sn.find_duplicates(conn) == groups and not reads and not middles,
          "after that, the duplicates call only compares what's saved")
    real_find, sn.find_duplicates = sn.find_duplicates, lambda conn: 1 / 0
    check(sn.prepare_duplicates(conn) is None, "a failure there doesn't fail the search index update")
    sn.find_duplicates = real_find
    check("tag_duplicates" not in sn.CAPABILITIES and not hasattr(sn, "tag_duplicates"),
          "there's no tagging mode: what to do with the copies is up to the caller")
finally:
    shutil.rmtree(tmp)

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
        check(start == 0 and not sn.middle_matches(mixed, longer, start),
              "a real clip that only shares the opening isn't the same clip")
    finally:
        shutil.rmtree(tmp)
