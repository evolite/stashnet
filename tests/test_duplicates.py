"""Offline test of duplicate clips: which look-alike clips count as the same clip, which copy is kept, the frame
hash cache and the tagging. Stash and ffmpeg are faked. Run: python3 tests/test_duplicates.py (needs numpy)."""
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
# differ); 4: a third copy of 1, smaller; 5: unreadable; 6: looks different; 7: a longer clip whose frames at
# 20..80 % match 1 but which opens differently; 8: a shorter, sharper cut of 7 (same first seconds); 10: too short
# to tell (2 start frames); 11: opens like 7, then differs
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
}
VEC = {"1": near(look, 0.05), "2": near(look, 0.05), "3": near(look, 0.1), "4": near(look, 0.05),
       "5": near(look, 0.05), "6": unit(rng.normal(size=16)),
       "7": near(look, 0.05), "8": near(look, 0.05), "10": near(look, 0.05), "11": near(look, 0.05)}
A = [0x0F0F0F0F0F0F0F0F, 0x00FF00FF00FF00FF, 0x3333333333333333, 0x5555555555555555]
def frames(n): return [int(x) for x in rng.integers(0, 2**63, n)]
def seq(hashes): return "".join(f"{x:016x}" for x in hashes)
R, Q, T = frames(40), frames(40), frames(40)  # the openings of clip 1, of clip 3 and of clip 7
def h(pct, opening): return {"pct": pct, "seq": seq(opening)}
HASHES = {"/c/1.mp4": h(A, R), "/c/2.mp4": h([x ^ 0b111 for x in A], [x ^ 0b11 for x in R]),
          "/c/4.mp4": h([x ^ (1 << 40) for x in A], R),
          "/c/3.mp4": h([A[0], A[1] ^ 0xFFFF, A[2] ^ 0xFFFF, A[3] ^ 0xFFFF], Q), "/c/5.mp4": h([None] * 4, []),
          "/c/7.mp4": h(A, T), "/c/8.mp4": h([0] * 4, [x ^ 0b11 for x in T[4:20]]),  # 8 starts 1 s into 7
          "/c/10.mp4": h([0] * 4, T[4:14]), "/c/11.mp4": h([1] * 4, T[:4] + frames(36))}
reads, mutations = [], []
real_hashes = sn.frame_hashes
sn.frame_hashes = lambda path, duration: reads.append(path) or HASHES[path]

class FakeStash:
    tags = []
    def __init__(self, conn): pass
    def query(self, q, variables=None):
        if "findImages" in q:
            return {"findImages": {"images": [{"id": i, "visual_files": [f]} for i, f in CLIPS.items()]
                                   + [{"id": "9", "visual_files": [{"path": "/c/still.jpg"}]}]}}
        if "findTags" in q:
            return {"findTags": {"tags": FakeStash.tags}}
        if "tagCreate" in q:
            mutations.append(("create", q)); FakeStash.tags = [{"id": "77"}]
            return {"tagCreate": {"id": "77"}}
        if "bulkImageUpdate" in q:
            mutations.append(("tag", variables)); return {"bulkImageUpdate": []}
        raise AssertionError(q)
sn.Stash = FakeStash

tmp = tempfile.mkdtemp(); conn = {"Dir": tmp}
try:
    index = search.Index(np, sn.data_dir(conn), sn.CLIP_MODEL)
    index.save([(f"image:{i}", f"src{i}", v.astype(np.float32)) for i, v in VEC.items()]
               + [("marker:1", "m", VEC["1"].astype(np.float32))])
    pct = lambda p: HASHES[p]["pct"]
    check(sn.same_clip(A, pct("/c/2.mp4")) and not sn.same_clip(A, pct("/c/3.mp4"))
          and not sn.same_clip(A, pct("/c/5.mp4")), "same clip only when all 4 frames match")
    check(sn.is_cut(HASHES["/c/7.mp4"], HASHES["/c/8.mp4"], 17, 4)
          and not sn.is_cut(HASHES["/c/7.mp4"], HASHES["/c/10.mp4"], 17, 2.5)
          and not sn.is_cut(HASHES["/c/7.mp4"], HASHES["/c/11.mp4"], 17, 12)
          and not sn.is_cut(HASHES["/c/7.mp4"], HASHES["/c/5.mp4"], 17, 10),
          "a cut: the shorter clip's opening 3 s turn up in the longer clip's first seconds")
    groups = sn.find_duplicates(conn)
    check(groups == [{"keep": "2", "others": ["1", "4"]}, {"keep": "7", "others": ["8"]}],
          f"1, 2 and 4 are one clip, the 1080p copy kept; 8 is a cut of 7 starting 1 s in, and the longer 7 is "
          f"kept though 8 is sharper; 3 (other moments), 5 (unreadable), 10 (too short to tell) and 11 (diverges) "
          f"aren't, and neither is 7 with 1 (same frames at 20..80 % but a different opening) ({groups})")
    check(sorted(reads) == sorted(f"/c/{i}.mp4" for i in ("1", "2", "3", "4", "5", "7", "8", "10", "11")),
          "only look-alike clips are read, not the different one or still images")
    reads.clear()
    check(sn.find_duplicates(conn) == groups and not reads, "a second run reads nothing: hashes are cached")
    CLIPS["4"]["mod_time"] = "t2"
    sn.find_duplicates(conn)
    check(reads == ["/c/4.mp4"], "a changed file is read again")
    reads.clear()
    frames = os.path.join(sn.data_dir(conn), "search", "frames.json")
    with open(frames) as f:
        cache = json.load(f)
    cache[sn.clip_cache_key(CLIPS["1"])] = A  # the format before start frames
    with open(frames, "w") as f:
        json.dump(cache, f)
    sn.find_duplicates(conn)
    check(reads == ["/c/1.mp4"], "a hash cached in the old format is read again")

    r = sn.tag_duplicates(conn)
    check(r["tagged"] == 3 and r["groups"] == 2, f"tags the two lesser copies and the shorter cut ({r})")
    check(mutations[0][0] == "create" and '"low quality duplicate"' in mutations[0][1], "creates the tag when missing")
    check(mutations[1] == ("tag", {"ids": ["1", "4", "8"], "tag": "77"}), "one bulk update adds the tag")
    mutations.clear()
    sn.tag_duplicates(conn)
    check([m[0] for m in mutations] == ["tag"], "an existing tag is reused")
finally:
    shutil.rmtree(tmp)

# the real hashing (needs ffmpeg): one test clip at two sizes and bitrates hashes alike, a different one doesn't
if shutil.which("ffmpeg"):
    import subprocess
    tmp = tempfile.mkdtemp()
    try:
        def clip(name, size, src="testsrc2", extra=(), length=4):
            path = os.path.join(tmp, name)
            subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", f"{src}=size={size}:rate=10", "-t",
                            str(length), *extra, "-pix_fmt", "yuv420p", path], check=True)
            return real_hashes(path, length)
        big, small = clip("a.mp4", "1280x720"), clip("b.mp4", "320x180", extra=("-b:v", "50k"))
        other = clip("c.mp4", "1280x720", src="mandelbrot")
        check(None not in big["pct"] and sn.same_clip(big["pct"], small["pct"]),
              "a real clip at another size and bitrate matches")
        check(not sn.same_clip(big["pct"], other["pct"]), "a different real clip doesn't")
        longer = clip("d.mp4", "640x360", length=12)
        later = os.path.join(tmp, "e.mp4")  # 1.5 s to 6.5 s of the same video
        subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "testsrc2=size=1280x720:rate=10", "-ss", "1.5",
                        "-t", "5", "-pix_fmt", "yuv420p", later], check=True)
        check(sn.is_cut(longer, real_hashes(later, 5), 12, 5),
              "a real cut starting 1.5 s into a longer clip, at another size, is found")
        check(not sn.is_cut(longer, other, 12, 4), "a different real clip isn't a cut")
    finally:
        shutil.rmtree(tmp)
