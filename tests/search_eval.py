"""Does reading more frames per marker find more? Compares two search indexes on your own library, with the tags
on your markers as the answers: for each tag on enough markers, its name is the search text, and a marker
carrying the tag is a right answer. Reports average precision (the area under precision/recall, 1.0 = all tagged
markers first) and precision in the top 20, per tag and on average.

Runs where Stash's file paths are readable, e.g. inside the Stash container:
  python3 -I tests/search_eval.py build <new dir>          copies <stash>/stashnet/search into <new dir> and
                                                           updates it with this code (markers only; images
                                                           are left out of it)
  python3 -I tests/search_eval.py compare <old dir> <new dir> [min markers per tag, default 15]
Dirs are Stash config dirs (the index is <dir>/stashnet/search). Env: STASH_URL (http://localhost:9999),
STASH_CONFIG (/root/.stash/config.yml, for its api_key), FACE_ML_URL (http://immich-ml:3003).
"""
import json, os, re, shutil, sys, urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "stashnet"))
os.environ.setdefault("FACE_ML_URL", "http://immich-ml:3003")
import people
import search
import stashnet as sn

STASH = os.environ.get("STASH_URL", "http://localhost:9999")
CONFIG = os.path.expanduser(os.environ.get("STASH_CONFIG", "/root/.stash/config.yml"))
KEY = (re.search(r"^api_key:\s*(\S+)", open(CONFIG).read(), re.M) or [None, ""])[1]
TOP = 20


class Stash(sn.Stash):
    def __init__(self, conn):
        super().__init__(conn)
        self.base = STASH
        self.headers = {"ApiKey": KEY}

    def image_sources(self):
        return {}


def build(new_dir):
    sn.np = people.ensure_numpy(os.path.join(os.path.dirname(CONFIG), sn.DATA_DIR))
    sn.Stash, sn.log = Stash, lambda level, msg: level != "p" and print(msg, flush=True)
    target = os.path.join(new_dir, sn.DATA_DIR, "search")
    if not os.path.exists(target):
        shutil.copytree(os.path.join(os.path.dirname(CONFIG), sn.DATA_DIR, "search"), target)
    print(sn.build_search({"Dir": new_dir}))


def average_precision(ranked, right):
    hits, total = 0, 0.0
    for n, item_id in enumerate(ranked, 1):
        if item_id in right:
            hits += 1
            total += hits / n
    return total / len(right)


def compare(old_dir, new_dir, least):
    np = sn.np = people.ensure_numpy(os.path.join(os.path.dirname(CONFIG), sn.DATA_DIR))
    markers = Stash({}).query("{ findSceneMarkers(filter: {per_page: -1}) { scene_markers { id "
                              "primary_tag { name } tags { name } } } }")["findSceneMarkers"]["scene_markers"]
    tagged = {}
    for m in markers:
        for name in {m["primary_tag"]["name"]} | {t["name"] for t in m["tags"]}:
            tagged.setdefault(name, set()).add(m["id"])
    tags = sorted((t for t, ids in tagged.items() if len(ids) >= least and not t.startswith("StashGifs")),
                  key=lambda t: -len(tagged[t]))
    indexes = [search.Index(np, os.path.join(d, sn.DATA_DIR), sn.CLIP_MODEL) for d in (old_dir, new_dir)]
    print(f"{len(markers)} markers; vectors per index: {[i.counts()['marker'] for i in indexes]} markers, "
          f"{[sum(k.startswith('marker:') for k in i.keys()) for i in indexes]} marker frames\n")
    print(f"{'tag':34} {'markers':>7}  {'AP old':>6} {'AP new':>6}  {'P@' + str(TOP) + ' old':>8} {'new':>5}")
    totals = np.zeros(4)
    for tag in tags:
        query = sn.ml_text_vector(tag)
        row = []
        for index in indexes:
            ranked = [r["id"] for r in index.rank(query, ("marker",), limit=len(markers))]
            row.append((average_precision(ranked, tagged[tag]), sum(i in tagged[tag] for i in ranked[:TOP]) / TOP))
        values = np.array([row[0][0], row[1][0], row[0][1], row[1][1]])
        totals += values
        print(f"{tag[:34]:34} {len(tagged[tag]):7}  {values[0]:6.3f} {values[1]:6.3f}  {values[2]:8.2f} {values[3]:5.2f}")
    mean = totals / max(len(tags), 1)
    print(f"{'mean over ' + str(len(tags)) + ' tags':34} {'':7}  {mean[0]:6.3f} {mean[1]:6.3f}  {mean[2]:8.2f} {mean[3]:5.2f}")


if __name__ == "__main__":
    if sys.argv[1:2] == ["build"]:
        build(sys.argv[2])
    elif sys.argv[1:2] == ["compare"]:
        compare(sys.argv[2], sys.argv[3], int(sys.argv[4]) if len(sys.argv) > 4 else 15)
    else:
        sys.exit(__doc__)
