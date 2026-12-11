"""Offline test of the for_you mode: liked pictures against the library, words from a built-in list and your tags,
with Immich ML and Stash faked. Run: python3 tests/test_for_you.py (needs numpy)."""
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

LIKED = {"ratedScenes": {"scenes": [{"id": "1", "rating100": 100, "o_counter": 0}]},
         "lovedScenes": {"scenes": [{"id": "2", "rating100": None, "o_counter": 3}]},
         "ratedImages": {"images": []}, "lovedImages": {"images": [{"id": "9", "rating100": 0, "o_counter": 0}]}}
TAGS = [{"name": "Beach (Outdoor)"}, {"name": "Pool - POV"}, {"name": "XX"}]
queries = []

class FakeStash:
    def __init__(self, conn): pass
    def query(self, q, variables=None):
        queries.append(q)
        if "ratedScenes" in q:
            return LIKED
        if "findTags" in q:
            return {"findTags": {"tags": TAGS}}
        raise AssertionError(q)

encoded = []
def fake_text(text):
    encoded.append(text)
    return CONCEPT.get(text, sn.unit(rng.normal(size=D).astype(np.float32)))

sn.Stash, sn.ml_text_vector = FakeStash, fake_text
sn.FOR_YOU_TERMS = ("snow", "kitchen", "beach")

check(sn.tidy_term("Multiple Blowjobs (2+ Mouths)") == "multiple blowjobs", "brackets are dropped")
check(sn.tidy_term("Cowgirl - POV") == "cowgirl", "the part after ' - ' is dropped")
check(sn.tidy_term("XX") is None and sn.tidy_term("a" * 30) is None, "too short or too long words are skipped")

tmp = tempfile.mkdtemp(); conn = {"Dir": tmp}
try:
    check(sn.for_you(conn, {})["problem"] == "index_empty", "before an index build: index_empty")
    index = search.Index(np, sn.data_dir(conn), sn.CLIP_MODEL)
    rows = ([("scene:1@5.0", "s", look("beach")), ("scene:1@15.0", "s", look("pool")), ("scene:2@5.0", "s", look("beach"))]
            + [(f"image:{n}", "i", look("kitchen")) for n in range(10, 16)] + [("image:9", "i", look("snow"))])
    index.save(rows)

    out = sn.for_you(conn, {"limit": 3})
    words = [t["term"] for t in out["terms"]]
    check(out["problem"] is None and len(words) == 3, f"three words come back ({out})")
    check(words[0] in ("beach", "pool"), f"what the liked scenes show ranks first, not the common kitchen ({words})")
    check("kitchen" not in words[:2], "a word that fits the whole library is not what sets your favourites apart")
    check(set(encoded) == {"snow", "kitchen", "beach", "pool"}, f"built-in words and tidied tags are read ({encoded})")
    tag_query = next(q for q in queries if "findTags" in q)
    check("scene_count: {value: 4, modifier: GREATER_THAN}, OR: {marker_count: {value: 4, modifier: GREATER_THAN}}"
          in tag_query, f"tags used by 5+ scenes or markers ({tag_query})")

    encoded.clear()
    sn.for_you(conn, {})
    check(encoded == [], "words already read are taken from terms.json")
    sn.FOR_YOU_TERMS = ("snow", "kitchen", "beach", "sunset")
    sn.for_you(conn, {})
    check(encoded == ["sunset"], "only a new word is read")

    check(next(q for q in queries if "ratedScenes" in q).count("per_page: -1") == 4, "every liked item is read")

    # the random pick: different picks on different calls, the same with the same seed, a better liked item likelier
    liked = [("image", str(n), 0.1) for n in range(10, 16)] + [("image", "9", 3.0), ("scene", "1", 1.0)]
    pick = lambda seed: sorted(round(float(v[0]), 5) for v, _ in sn.liked_sample(index, liked, np.random.default_rng(seed), 3))
    check(len(pick(1)) == 3 and pick(1) == pick(1), "the same seed gives the same pick")
    check(len({tuple(pick(seed)) for seed in range(20)}) > 1, "different calls pick differently")
    snow = round(float(index.vector_of("image", "9")[0]), 5)
    hits = sum(snow in pick(seed) for seed in range(200))
    check(hits > 180, f"a much better liked item is nearly always picked ({hits}/200)")
    scene = sn.liked_sample(index, [("scene", "1", 1.0), ("image", "404", 1.0)], np.random.default_rng(0))
    check(len(scene) == 1 and np.allclose(scene[0][0], index.vector_of("scene", "1")),
          "a scene is the average of its frames; an item missing from the index is skipped")
    out1, out2 = sn.for_you(conn, {"seed": 7}), sn.for_you(conn, {"seed": 7})
    check(out1 == out2, "for_you with the same seed gives the same words")

    LIKED["ratedScenes"]["scenes"], LIKED["lovedScenes"]["scenes"] = [], []
    check(sn.for_you(conn, {})["problem"] == "nothing_liked", "no rated or O-counted picture: nothing_liked")
finally:
    shutil.rmtree(tmp)
print("for_you: all passed")
