"""Offline test of learned tag queries (learned.py): training, saving and finding them, ranking the index with them,
and the plugin learning them in Update search index and using them in search. Run: python3 tests/test_learned.py
(needs numpy)."""
import os, shutil, sys, tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "stashnet"))
import numpy as np
import learned
import search
import stashnet as sn
sn.np = np

def check(c, m): print(("PASS " if c else "FAIL ") + m); assert c, m

rng = np.random.default_rng(3)
D = 32
LOOKS = {w: sn.unit(rng.normal(size=D).astype(np.float32)) for w in ["beach", "snow", "kitchen", "night"]}


def picture(words, noise=0.4):
    v = sum(LOOKS[w] for w in words) + noise * rng.normal(size=D).astype(np.float32)
    return sn.unit(v.astype(np.float32))


# 600 items; "Beach" and "Snow" (one alias each) on many, "Night" on too few to learn
labels, X = [], []
for n in range(600):
    shows = [w for w, share in (("beach", 0.3), ("snow", 0.2), ("kitchen", 0.3)) if rng.random() < share]
    if n < 10:
        shows.append("night")
    labels.append({w.capitalize() for w in shows if w != "kitchen"} | ({"Kitchen"} if "kitchen" in shows else set()))
    X.append(picture(shows or ["kitchen"]))
X = np.stack(X)
labels = [names or {"Other"} for names in labels]

check(learned.learnable([{"a"}] * 40 + [{"b"}] * 29 + [{"c"}]) == ["a"] and learned.learnable([{"a"}] * 60) == [],
      "a tag needs 30 items with it and 30 without")
family = learned.with_parents(
    {"a": {"Sloppy Blowjob"}, "b": {"Blowjob"}, "c": {"Big Ass", "Brown Hair"}, "d": {"Loop"}},
    {"Sloppy Blowjob": ["Blowjob"], "Blowjob": ["Acts"], "Big Ass": ["Ass"], "Ass": ["Body", "Big Ass"],
     "Loop": ["Loop"]})
check(family == {"a": {"Sloppy Blowjob", "Blowjob"}, "b": {"Blowjob"}, "c": {"Big Ass", "Brown Hair"}, "d": {"Loop"}},
      f"a tag counts as its parents that are in use, not categories ({family})")
check(learned.with_parents({"a": {"A"}, "b": {"B"}}, {"A": ["B"], "B": ["A"]}) == {"a": {"A", "B"}, "b": {"A", "B"}},
      "a loop in the tree ends")
names, Q, bias, counts = learned.fit(np, X, labels)
check("Night" not in names and {"Beach", "Snow", "Kitchen"} <= set(names), f"too rare a tag isn't learned ({names})")
check(counts[names.index("Beach")] == sum("Beach" in l for l in labels), "the item count per tag is kept")
beach = names.index("Beach")
score = X @ Q[beach] + bias[beach]
has = np.array(["Beach" in l for l in labels])
check(score[has].mean() > 0 > score[~has].mean(), "a learned query scores its tag's items above 0, the rest below")

tmp = tempfile.mkdtemp()
try:
    learned.save(np, tmp, "m", names, Q, bias, counts, {"Beach": ["Seaside"], "Snow": ["beach"]})
    found = learned.Learned(np, tmp, "m")
    check(len(found) == len(names), "saved and loaded")
    check(found.find("  BEACH ")[0] == "Beach" and found.find("seaside")[0] == "Beach",
          "found by name or alias, any case and spacing")
    check(found.find("beach")[0] == "Beach", "a tag's name wins over another tag's alias")
    check(np.allclose(found.find("Snow")[1], Q[names.index("Snow")]), "the query vector comes back")
    check(found.find("red dress") is None, "a text that isn't a learned tag isn't found")
    check(len(learned.Learned(np, tmp, "other model")) == 0, "queries learned with another model aren't used")
    check(len(learned.Learned(np, os.path.join(tmp, "missing"), "m")) == 0, "no saved queries: none")

    # ranking the index by average frame
    index = search.Index(np, tmp, "m")
    items = []
    for n, v in enumerate(X[:200]):  # scenes of three frames, one of them the item's look
        frames = [picture(["kitchen"]), v, picture(["kitchen"])] if n % 2 else [v]
        kind = "scene" if n % 2 else "image"
        keys = [f"{kind}:{n}@{10 * k}.0" for k in range(3)] if n % 2 else [f"{kind}:{n}"]
        items.append((f"{kind}:{n}", f"src{n}", [(k, f, None) for k, f in zip(keys, frames)]))
    index.update(items)
    index = search.Index(np, tmp, "m")
    ranked = index.rank_average(Q[beach], bias[beach], limit=200)
    top = [int(r["id"]) for r in ranked[:20]]
    check(np.mean([("Beach" in labels[n]) for n in top]) >= 0.8, f"the learned query ranks beach items first ({top})")
    check(all(0 < r["score"] < 1 for r in ranked) and ranked[0]["score"] >= ranked[-1]["score"],
          "scores are likelihoods, best first")
    scene = next(r for r in ranked if r["type"] == "scene")
    check(scene["at"] == 10.0, "a scene's `at` is its best-matching frame")
    check({r["type"] for r in index.rank_average(Q[beach], bias[beach], ("image",))} == {"image"},
          "types limits what is returned")
    check(len(index.rank_average(Q[beach], bias[beach], limit=5)) == 5, "limit caps the results")
finally:
    shutil.rmtree(tmp, ignore_errors=True)

# the plugin: learned in Update search index, used by search for a tag's name
class FakeStash:
    def __init__(self, conn): pass
    def item_tags(self):
        return ({f"image:{n}": labels[n] for n in range(len(labels))}, {"Beach": ["Seaside"]})

class FakeIndex:
    def __init__(self, directory): self.dir = directory
    def sources(self): return {f"image:{n}": f"s{n}" for n in range(len(X))}
    def item_vectors(self): return [("image", str(n)) for n in range(len(X))] + [("scene", "1")], np.vstack([X, X[:1]])

tmp = tempfile.mkdtemp()
try:
    conn = {"Dir": tmp}
    index_dir = os.path.join(sn.data_dir(conn), "search")
    check(sn.learn_tags(FakeStash(conn), FakeIndex(index_dir)) == len(names), "the update learns every learnable tag")
    _fit = learned.fit; learned.fit = lambda *a, **k: (_ for _ in ()).throw(AssertionError("learned again"))
    check(sn.learn_tags(FakeStash(conn), FakeIndex(index_dir)) == len(names), "nothing changed: nothing is learned again")
    learned.fit = _fit
    index = search.Index(np, sn.data_dir(conn), sn.CLIP_MODEL)
    index.update([(f"image:{n}", f"s{n}", [(f"image:{n}", X[n], None)]) for n in range(200)])
    asked = []
    sn.ml_text_vector = lambda text: asked.append(text) or LOOKS["snow"]
    r = sn.search_text(conn, {"text": "seaside", "limit": 20})
    top = [int(x["id"]) for x in r["results"]]
    check(r["tag"] == "Beach" and not asked and np.mean([("Beach" in labels[n]) for n in top]) >= 0.8,
          f"searching a tag's alias uses its learned query, without the ML server ({r['tag']}, {top})")
    r = sn.search_text(conn, {"text": "Beach", "learned": False, "limit": 20})
    check(r["tag"] is None and asked == ["Beach"], "learned: false searches by the text")
    r = sn.search_text(conn, {"text": "red dress"})
    check(r["tag"] is None and asked[-1] == "red dress", "any other text searches by the text")
    check(sn.search_health(conn)["learned_tags"] == len(names), "health counts the learned tags")
    totals = sn.search_totals(FakeStash(conn), index.sources(), {**index.sources(), "scene:9": "s", "marker:1": "m"})
    check(totals == {"marker": 1, "image": 200, "scene": 1, "tags": len(learned.learnable(
        [FakeStash(conn).item_tags()[0][k] for k in index.sources() if k in FakeStash(conn).item_tags()[0]]))},
          f"Info's totals: the items the update reads, and the tags that can be learned now ({totals})")
    sn.LEARN_TAGS = False
    learned.fit = lambda *a, **k: (_ for _ in ()).throw(AssertionError("learned while off"))
    check(sn.learn_tags(FakeStash(conn), FakeIndex(index_dir)) == 0, "Learn your tags off: the update learns nothing")
    learned.fit = _fit
    r = sn.search_text(conn, {"text": "Beach"})
    check(r["tag"] is None and asked[-1] == "Beach", "Learn your tags off: a tag's name is searched as words")
    check(sn.search_totals(FakeStash(conn), index.sources(), {})["tags"] is None, "Learn your tags off: no tag total")
    check(sn.search_health(conn)["learn_tags"] is False and sn.search_health(conn)["learned_tags"] == len(names),
          "health says it's off and keeps what was learned for when it's on again")
    sn.LEARN_TAGS = True

    class Broken(FakeStash):
        def item_tags(self): raise RuntimeError("stash down")
    check(sn.learn_tags(Broken(conn), FakeIndex(index_dir)) is None and
          sn.search_text(conn, {"text": "Beach"})["tag"] == "Beach",
          "a failed update keeps the queries learned before")
finally:
    shutil.rmtree(tmp, ignore_errors=True)
print("all learned tests passed")
