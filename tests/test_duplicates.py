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
# differ); 4: a third copy of 1, smaller; 5: unreadable; 6: looks different
CLIPS = {
    "1": dict(path="/c/1.mp4", duration=10, width=1280, height=720, bit_rate=4000, size=900, mod_time="t"),
    "2": dict(path="/c/2.mp4", duration=10, width=1920, height=1080, bit_rate=3000, size=800, mod_time="t"),
    "3": dict(path="/c/3.mp4", duration=12, width=1920, height=1080, bit_rate=3000, size=800, mod_time="t"),
    "4": dict(path="/c/4.mp4", duration=10, width=1280, height=720, bit_rate=4000, size=500, mod_time="t"),
    "5": dict(path="/c/5.mp4", duration=10, width=1920, height=1080, bit_rate=9000, size=999, mod_time="t"),
    "6": dict(path="/c/6.mp4", duration=10, width=640, height=360, bit_rate=1000, size=100, mod_time="t"),
    "7": dict(path="/c/7.mp4", duration=17, width=1920, height=1080, bit_rate=2000, size=700, mod_time="t"),
}
VEC = {"1": near(look, 0.05), "2": near(look, 0.05), "3": near(look, 0.1), "4": near(look, 0.05),
       "5": near(look, 0.05), "6": unit(rng.normal(size=16)),
       "7": near(look, 0.05)}
A = [0x0F0F0F0F0F0F0F0F, 0x00FF00FF00FF00FF, 0x3333333333333333, 0x5555555555555555]
HASHES = {"/c/1.mp4": A, "/c/2.mp4": [h ^ 0b111 for h in A], "/c/4.mp4": [h ^ (1 << 40) for h in A],
          "/c/3.mp4": [A[0], A[1] ^ 0xFFFF, A[2] ^ 0xFFFF, A[3] ^ 0xFFFF], "/c/5.mp4": [None] * 4, "/c/7.mp4": A}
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
    check(sn.same_clip(A, HASHES["/c/2.mp4"]) and not sn.same_clip(A, HASHES["/c/3.mp4"])
          and not sn.same_clip(A, HASHES["/c/5.mp4"]), "same clip only when all 4 frames match")
    groups = sn.find_duplicates(conn)
    check(groups == [{"keep": "2", "others": ["1", "4"]}],
          f"1, 2 and 4 are one clip, the 1080p copy kept; 3 (other moments), 5 (unreadable) and 7 (a longer cut) "
          f"aren't ({groups})")
    check(sorted(reads) == ["/c/1.mp4", "/c/2.mp4", "/c/3.mp4", "/c/4.mp4", "/c/5.mp4", "/c/7.mp4"],
          "only look-alike clips are read, not the different one or still images")
    reads.clear()
    check(sn.find_duplicates(conn) == groups and not reads, "a second run reads nothing: hashes are cached")
    CLIPS["4"]["mod_time"] = "t2"
    sn.find_duplicates(conn)
    check(reads == ["/c/4.mp4"], "a changed file is read again")

    r = sn.tag_duplicates(conn)
    check(r["tagged"] == 2 and r["groups"] == 1, f"tags the two lesser copies ({r})")
    check(mutations[0][0] == "create" and '"low quality duplicate"' in mutations[0][1], "creates the tag when missing")
    check(mutations[1] == ("tag", {"ids": ["1", "4"], "tag": "77"}), "one bulk update adds the tag")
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
        def clip(name, size, src="testsrc2", extra=()):
            path = os.path.join(tmp, name)
            subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", f"{src}=size={size}:rate=10", "-t", "4",
                            *extra, "-pix_fmt", "yuv420p", path], check=True)
            return real_hashes(path, 4)
        big, small = clip("a.mp4", "1280x720"), clip("b.mp4", "320x180", extra=("-b:v", "50k"))
        other = clip("c.mp4", "1280x720", src="mandelbrot")
        check(None not in big and sn.same_clip(big, small), "a real clip at another size and bitrate matches")
        check(not sn.same_clip(big, other), "a different real clip doesn't")
    finally:
        shutil.rmtree(tmp)
