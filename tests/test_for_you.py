"""Offline test of the for_you mode: what looks like your liked items, with those left out, and Stash faked.
Run: python3 tests/test_for_you.py (needs numpy)."""
import os, shutil, sys, tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "stashnet"))
import numpy as np
import search
import stashnet as sn
sn.np = np

def check(c, m): print(("PASS " if c else "FAIL ") + m); assert c, m

rng = np.random.default_rng(2)
D = 32
CONCEPT = {w: sn.unit(rng.normal(size=D).astype(np.float32)) for w in ["beach", "snow", "kitchen", "pool"]}
def look(word): return sn.unit(CONCEPT[word] + 0.2 * rng.normal(size=D).astype(np.float32) / np.sqrt(D))

LIKED = {"ratedScenes": {"scenes": [{"id": "1", "rating100": 100, "o_counter": 0, "scene_markers": [{"id": "5"}]}]},
         "lovedScenes": {"scenes": [{"id": "2", "rating100": None, "o_counter": 3, "scene_markers": []}]},
         "ratedImages": {"images": []}, "lovedImages": {"images": [{"id": "9", "rating100": 0, "o_counter": 0}]}}
queries = []

class FakeStash:
    def __init__(self, conn): pass
    def query(self, q, variables=None):
        queries.append(q)
        if "ratedScenes" in q:
            return LIKED
        raise AssertionError(q)

sn.Stash = FakeStash

tmp = tempfile.mkdtemp(); conn = {"Dir": tmp}
try:
    check(sn.for_you(conn, {})["problem"] == "index_empty", "before an index build: index_empty")
    index = search.Index(np, sn.data_dir(conn), sn.CLIP_MODEL)
    index.save([("scene:1@5.0", "s", look("beach")), ("scene:1@15.0", "s", look("pool")),
                ("scene:2@5.0", "s", look("beach")), ("marker:5", "m", look("beach")),
                ("marker:6", "m", look("beach")), ("image:20", "i", look("pool")), ("scene:3@5.0", "s", look("snow"))]
               + [(f"image:{n}", "i", look("kitchen")) for n in range(10, 16)] + [("image:9", "i", look("snow"))])

    out = sn.for_you(conn, {"seed": 1})
    found = [(r["type"], r["id"]) for r in out["results"]]
    check(out["problem"] is None, f"results come back ({out['problem']})")
    check(set(found[:2]) == {("marker", "6"), ("image", "20")}, f"look-alikes of the liked beach and pool come first ({found})")
    check(not {("scene", "1"), ("scene", "2"), ("marker", "5")} & set(found) and ("image", "9") in found,
          "liked items and the markers of liked scenes are left out; an unrated item is not")
    check([(r["type"], r["id"]) for r in sn.for_you(conn, {"seed": 1, "types": ["image"]})["results"]][0] == ("image", "20"),
          "types limits what is returned")
    check(next(q for q in queries if "ratedScenes" in q).count("per_page: -1") == 4, "every liked item is read")

    liked = [("image", str(n), 0.1) for n in range(10, 16)] + [("image", "9", 3.0), ("scene", "1", 1.0)]
    pick = lambda seed: sorted(round(float(v[0]), 5) for v in sn.liked_sample(index, liked, np.random.default_rng(seed), 3))
    check(len(pick(1)) == 3 and pick(1) == pick(1), "the same seed gives the same sample")
    check(len({tuple(pick(seed)) for seed in range(20)}) > 1, "different calls sample differently")
    snow = index.vector_of("image", "9")
    has_snow = lambda seed: any(np.allclose(v, snow, atol=1e-3)
                                for v in sn.liked_sample(index, liked, np.random.default_rng(seed), 3))
    check(sum(has_snow(seed) for seed in range(200)) > 150, "a better liked item is sampled more often")

    for k in LIKED:
        LIKED[k] = {"scenes": []} if "Scenes" in k else {"images": []}
    check(sn.for_you(conn, {})["problem"] == "nothing_liked", "no rated or O-counted picture: nothing_liked")
finally:
    shutil.rmtree(tmp, ignore_errors=True)
print("for_you: all passed")
