"""The unified people database (stashnet/people.py), on source folders in the documented external format.
Run: python3 tests/test_people.py (needs numpy)."""
import json, os, shutil, sys, tempfile
import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "stashnet"))
import people

rng = np.random.default_rng(7)
unit = lambda v: (v / np.linalg.norm(v)).astype(np.float32)
BASE = {n: unit(rng.normal(size=512)) for n in ["ann", "bea", "cat", "cat2", "dee", "eve", "gus", "max"]}
noisy = lambda n, k=0.6: unit(BASE[n] + rng.normal(size=512) * k / np.sqrt(512))
def check(c, m): print(("PASS " if c else "FAIL ") + m); assert c, m

def write_site(db, site, endpoint, performers, aliases=None, links=None, model="buffalo_l"):
    """performers: [(stash_id, name, [face names])] -> external source format 1."""
    d = os.path.join(db, "external", site); os.makedirs(d)
    faces = 0
    with open(f"{d}/vectors.f16", "wb") as v, open(f"{d}/entries.jsonl", "w") as e, \
         open(f"{d}/centroids.f16", "wb") as cv, open(f"{d}/centroids.jsonl", "w") as ce:
        for sid, name, names in performers:
            embs = [noisy(n) for n in names]
            info = {"stash_id": sid, "name": name, "disambiguation": "", "image_url": f"https://{site}/{sid}.jpg"}
            for emb in embs:
                v.write(emb.astype("<f2").tobytes()); e.write(json.dumps({**info, "kind": "profile"}) + "\n")
            cv.write(unit(np.mean(embs, axis=0)).astype("<f2").tobytes())
            ce.write(json.dumps({**info, "offset": faces, "count": len(embs)}) + "\n")
            faces += len(embs)
        e.write('{"partial": true}\n'); v.write(b"\0" * 1024)  # a crashed append past the manifest
    json.dump({"format": 1, "model": model, "dim": 512, "site": site, "endpoint": endpoint,
               "performers": len(performers), "faces": faces, "updated_at": 0}, open(f"{d}/manifest.json", "w"))
    json.dump(aliases or {}, open(f"{d}/aliases.json", "w"))
    json.dump(links or {}, open(f"{d}/links.json", "w"))

db = tempfile.mkdtemp()
SDB, FDB = "https://stashdb.org/graphql", "https://fansdb.cc/graphql"
write_site(db, "stashdb.org", SDB, [("s-ann", "Ann", ["ann", "ann"]), ("s-bea", "Bea", ["bea"]),
                                    ("s-cat", "Cat", ["cat"]), ("s-eve", "Eve Q", ["eve"])],
           aliases={"s-eve": ["Evie"]})
write_site(db, "fansdb.cc", FDB, [("f-bea", "Béa", ["bea"]), ("f-cat", "Cat", ["cat2"]), ("f-eve", "Evie", ["eve"]),
                                  ("f-dee", "Dee", ["dee"])])
# StashDB's male database: same endpoint as its female one ("stashdb.org"), its own folder
write_site(db, "stashdb.org-male", SDB, [("s-max", "Max", ["max"]), ("s-ann-m", "Ann", ["ann"])])
write_site(db, "other.site", "https://x/graphql", [("o-1", "Ann", ["ann"])], model="antelopev2")
local = [{"id": "1", "name": "Ann", "alias_list": [], "stash_ids": [{"endpoint": SDB, "stash_id": "s-ann"}]},
         {"id": "2", "name": "Dee", "alias_list": [], "stash_ids": []},
         {"id": "3", "name": "Zoe", "alias_list": [], "stash_ids": [{"endpoint": FDB, "stash_id": "f-dee"}]},
         {"id": "7", "name": "Maximilian", "alias_list": [], "stash_ids": [{"endpoint": SDB, "stash_id": "s-max"}]}]
# your gallery: a source folder in the same format (ids are your performer ids)
_gd = os.path.join(db, "gallery"); os.makedirs(_gd)
np.stack([noisy("ann"), noisy("dee")]).astype("<f2").tofile(f"{_gd}/vectors.f16")
open(f"{_gd}/centroids.jsonl", "w").write("".join(json.dumps(r) + "\n" for r in [
    {"id": "1", "name": "Ann", "offset": 0, "count": 1}, {"id": "2", "name": "Dee", "offset": 1, "count": 1}]))
json.dump({"format": 1, "model": "buffalo_l", "dim": 512, "site": "local", "performers": 2, "faces": 2,
           "updated_at": 0}, open(f"{_gd}/manifest.json", "w"))

# a premade database that isn't a stash-box site: no endpoint, rows keyed by "id"
_d = os.path.join(db, "external", "my-db"); os.makedirs(_d)
_e = noisy("gus"); _e.astype("<f2").tofile(f"{_d}/vectors.f16")
open(f"{_d}/centroids.jsonl", "w").write(json.dumps({"id": "g1", "name": "Gus", "offset": 0, "count": 1}) + "\n")
json.dump({"format": 1, "model": "buffalo_l", "dim": 512, "site": "my-db", "performers": 1, "faces": 1,
           "updated_at": 0}, open(f"{_d}/manifest.json", "w"))
m = people.build(np, db, "buffalo_l", 0.25, local)
rows = [json.loads(l) for l in open(f"{db}/index/people.jsonl")]
by = lambda name: [r for r in rows if r["name"] == name]
check(m["people"] == len(rows) and m["sources"]["stashdb.org"] == 5 and "other.site" not in m["sources"],
      f"index built from both sites, other model ignored ({m})")
ann = [r for r in by("Ann") if r["local_id"]]; check(len(ann) == 1 and ann[0]["local_id"] == "1" and ann[0]["ids"] == {"stashdb.org": "s-ann"}
                       and ann[0]["faces"] == 3, f"Stash ID link: your Ann + StashDB Ann are one person ({ann})")
bea = by("Bea"); check(len(bea) == 1 and bea[0]["ids"] == {"stashdb.org": "s-bea", "fansdb.cc": "f-bea"},
                       "same name (accents ignored) and same face: StashDB + FansDB joined")
check(len(by("Cat")) == 2, "same name, different faces: two people")
mx = [r for r in rows if r["local_id"] == "7"]
check(len(mx) == 1 and mx[0]["ids"] == {"stashdb.org-male": "s-max"} and mx[0]["endpoints"] == {"stashdb.org-male": SDB},
      f"a Stash ID is found in the site's male database too ({mx})")
check([r["ids"] for r in by("Ann") if not r["local_id"]] == [{"stashdb.org-male": "s-ann-m"}],
      "two entries of one stash-box never join, even from different databases of the site")
gus = by("Gus"); check(len(gus) == 1 and gus[0]["ids"] == {"my-db": "g1"} and gus[0]["endpoints"] == {"my-db": None},
                       f"a premade database without endpoint or Stash IDs is read ({gus})")
eve = [r for r in rows if r["ids"].get("stashdb.org") == "s-eve"]
check(eve[0]["ids"].get("fansdb.cc") == "f-eve", "alias match joins (Eve Q aka Evie)")
dee = [r for r in rows if "dee" in r["name"].lower() or r["local_id"] in ("2", "3")]
check(any(r["local_id"] == "3" and r["ids"] == {"fansdb.cc": "f-dee"} for r in dee),
      f"a Stash ID link makes a crawled-only person yours even without local faces ({dee})")
check(sum(1 for r in rows if r["local_id"] == "2") == 1, "your Dee stays one person (a site entry can't join twice)")
check(json.load(open(f"{db}/index/local.json")) == {str(i): r["local_id"] for i, r in enumerate(rows) if r["local_id"]},
      "local.json maps rows to your performers")

idx = people.Index(np, db, m)
score = idx.score([[(None, noisy("bea").tolist())], [(None, noisy("bea").tolist())]])
top = idx.top(score, set(), 0.25, 3)
check(top and top[0][1]["ids"].get("fansdb.cc") == "f-bea" and len([t for t in top if t[1]["name"] == "Bea"]) <= 1,
      f"identify: Bea once, averaged over 2 frames ({[(round(s, 2), p['name']) for s, p in top]})")
top = idx.top(idx.score([[(None, noisy("ann").tolist())]]), {"1"}, 0.25, 3)
check(all(p["local_id"] != "1" for _, p in top), "performers already on the post are excluded")
check(idx.top(idx.score([[(None, unit(rng.normal(size=512)).tolist())]]), set(), 0.25, 3) == [],
      "a stranger matches nobody at 0.25")

state, stale = people.index_state(db, "buffalo_l", 0)
check(state and not stale, "fresh index isn't stale")
check(people.index_state(db, "buffalo_l", m["built_at"] + 1)[1], "a newer gallery makes it stale")
check(people.index_state(db, "buffalo_l", -5)[1], "an older gallery (a restored backup) makes it stale too")
_sm = f"{db}/external/stashdb.org/manifest.json"; _old = json.load(open(_sm))
json.dump({**_old, "updated_at": -1}, open(_sm, "w"))
check(people.index_state(db, "buffalo_l")[1], "an older copy of an external database makes it stale")
json.dump(_old, open(_sm, "w"))
check(not people.index_state(db, "buffalo_l")[1], "the gallery's version is read from disk when not given")
check(people.index_state(db, "antelopev2", 0)[0] is None, "an index for another model is ignored")
_moved = os.path.join(db, "fansdb.cc.off"); os.rename(os.path.join(db, "external", "fansdb.cc"), _moved)
check(people.index_state(db, "buffalo_l", 0)[1], "a removed source makes it stale (its people mustn't be suggested)")
os.rename(_moved, os.path.join(db, "external", "fansdb.cc"))
check(not people.index_state(db, "buffalo_l", 0)[1], "with the source back it's fresh again")
# no gallery (faces not learned from your library): your performers still own their external entries
_g = os.path.join(db, "gallery.off"); os.rename(os.path.join(db, "gallery"), _g)
bare = [*local, {"id": "4", "name": "bea", "alias_list": [], "stash_ids": []},
        {"id": "5", "name": "Cat", "alias_list": [], "stash_ids": []},
        {"id": "6", "name": "Nobody", "alias_list": ["Gus"], "stash_ids": []}]
m2 = people.build(np, db, "buffalo_l", 0.25, bare)
rows2 = [json.loads(l) for l in open(f"{db}/index/people.jsonl")]
own = {r["local_id"]: r for r in rows2 if r["local_id"]}
check(own.get("1", {}).get("ids") == {"stashdb.org": "s-ann"} and own.get("3", {}).get("ids") == {"fansdb.cc": "f-dee"},
      f"no gallery: a Stash ID link makes the external entry yours ({sorted(own)})")
check(own.get("4", {}).get("ids") == {"stashdb.org": "s-bea", "fansdb.cc": "f-bea"},
      "no gallery: a unique name makes the entry yours, with what it joined by face")
check(own.get("5", {}).get("ids") == {"stashdb.org": "s-cat"} and sum(1 for r in rows2 if r["name"] == "Cat") == 2,
      "no gallery: a name joins one entry, not a same-named stranger of another source")
check(own.get("6", {}).get("ids") == {"my-db": "g1"}, "no gallery: an alias joins too")
check("2" not in own and m2["local"] == 6, "no gallery: a performer on no source has no row")
os.rename(_g, os.path.join(db, "gallery"))
_files = [f for f in os.listdir(f"{db}/index") if f.startswith("centroids")]
check(_files == [m2["centroids"]] or (os.name == "nt" and m2["centroids"] in _files and len(_files) == 2),
      f"a rebuild while an index is open writes new centroids; the old file goes once it's closed ({_files})")

del idx  # Windows can't delete the memory-mapped centroids while the index is open
import gc; gc.collect()
m3 = people.build(np, db, "buffalo_l", 0.25, local)
_c = f"{db}/index/{m3['centroids']}"; _full = open(_c, "rb").read()
open(_c, "wb").write(_full[:-4])
check(people.index_state(db, "buffalo_l")[0] is None, "a centroids file shorter than its manifest says is stale")
open(_c, "wb").write(_full)
check(people.index_state(db, "buffalo_l")[0] is not None, "the whole file is fine again")
check(sorted(f for f in os.listdir(f"{db}/index") if f.startswith("centroids")) == [m3["centroids"]],
      "with no index open, a rebuild leaves only its own centroids")
shutil.rmtree(db, ignore_errors=True)
