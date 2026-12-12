"""How often does the studio mode (stashnet/text.py) name the right studio? Offline: changes nothing.

Every scene and image whose text Update search index has read (search/text.json, "Read text in frames" on) and
that has a studio in Stash which isn't a host is a test case: is the stored studio (or its parent or a child, or a
studio of the same name) what the watermark says, what the look says, and what the mode guesses? Also how often
the look from average pictures (what the mode uses) agrees with the look `similar` would give (each neighbour by
its best frame), on a sample. A change to matching (fuzzy matching, other hosts) should keep "wrong" at 0 (#29).

Runs where Stash is reachable and the index is readable:
  python3 -I tests/studio_eval.py <stash config dir> [sample for the similar check, default 100]
Env: STASH_URL (http://localhost:9999). The api_key is read from <dir>/config.yml.
"""
import collections, os, random, re, sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "stashnet"))
import numpy as np
import search
import stashnet as sn
import text

sn.np = np
STASH = os.environ.get("STASH_URL", "http://localhost:9999")


def main(config_dir, sample=100):
    key = re.search(r"^api_key:\s*(\S+)", open(os.path.join(config_dir, "config.yml")).read(), re.M)
    port = int(STASH.rsplit(":", 1)[1].split("/")[0])
    stash = sn.Stash({"Port": port})
    stash.headers = {"ApiKey": key.group(1)} if key else {}
    index = search.Index(np, os.path.join(config_dir, sn.DATA_DIR), sn.CLIP_MODEL)
    read = sn.read_text_file(index.dir)
    if not read:
        sys.exit("No text read yet: turn on Read text in frames and run Update search index.")
    studios = {str(s["id"]): s for s in stash.studios()}
    keys, host_ids = text.studio_keys(studios.values(), text.host_set())
    sizes = {sid: (s.get("scene_count") or 0) + (s.get("image_count") or 0) for sid, s in studios.items()}
    stored = stash.item_studios()
    cases = [c for c in read if stored.get(c) and stored[c] not in host_ids]
    looks = sn.item_looks(index, cases, stored, host_ids)

    def same(guess, truth):
        if guess is None:
            return None
        names = {studios[s]["name"].lower() for s in sn.studio_family(truth, studios) if s in studios}
        return guess in sn.studio_family(truth, studios) or studios.get(guess, {}).get("name", "").lower() in names

    tally = collections.defaultdict(collections.Counter)
    for c in cases:
        kind = c.split(":")[0]
        mark = (text.watermarks(read[c].get("text"), keys, sizes) or [(None, "")])[0][0]
        seen = looks.get(c)
        guess = text.combine(mark, seen)
        for how, value in (("watermark", mark), ("look", seen and seen[0]), ("guess", guess and guess["id"]),
                           ("sure guess", guess["id"] if guess and guess["sure"] else None)):
            verdict = same(value, stored[c])
            tally[(kind, how)]["nothing" if verdict is None else "right" if verdict else "wrong"] += 1
    print(f"{len(read)} items read, {len(cases)} with a studio that isn't a host\n")
    print(f"{'':24}{'right':>8}{'wrong':>8}{'nothing':>9}")
    for (kind, how), counts in sorted(tally.items()):
        print(f"{kind + ' ' + how:24}{counts['right']:8}{counts['wrong']:8}{counts['nothing']:9}")

    random.seed(0)
    scenes = [c for c in cases if c.startswith("scene:")]
    agree = total = 0
    for c in random.sample(scenes, min(sample, len(scenes))):
        kind, item_id = c.split(":")
        near = index.rank(index.vector_of(kind, item_id), (kind,), text.NEIGHBOURS + 1, exclude={(kind, item_id)})
        best = text.look([stored.get(f"{r['type']}:{r['id']}") for r in near[:text.NEIGHBOURS]], host_ids)
        if best or looks.get(c):
            total += 1
            agree += (best or (None,))[0] == (looks.get(c) or (None,))[0]
    print(f"\nthe look from average pictures agrees with similar's in {agree} of {total} scenes")


if __name__ == "__main__":
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    main(sys.argv[1], int(sys.argv[2]) if len(sys.argv) > 2 else 100)
