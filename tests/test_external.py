import json, os, sys, tempfile
import numpy as np
tmp = tempfile.mkdtemp(); os.environ["FACE_DB"] = tmp
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path[:0] = [os.path.join(ROOT, "crawler"), os.path.join(ROOT, "stashnet")]
import crawler, external
rng = np.random.default_rng(3)
unit = lambda v: (v / np.linalg.norm(v)).astype(np.float32)
base = {n: unit(rng.normal(size=512)) for n in ["ann", "bea", "cat"]}
noisy = lambda n: unit(base[n] + rng.normal(size=512) * 0.6 / np.sqrt(512))
store = crawler.Store("stashdb.org", "https://stashdb.org/graphql")
for sid, n in [("s-ann", "ann"), ("s-bea", "bea"), ("s-cat", "cat")]:
    store.add_performer({"id": sid, "name": n.title(), "disambiguation": "x" if n == "cat" else ""},
                        [("profile", f"https://img/{n}1", noisy(n)), ("cover", f"https://img/{n}2", noisy(n))])
store.write_links({"s-bea": "42"})
def check(c, m): print(("PASS " if c else "FAIL ") + m); assert c, m
sites, problem = external.load_sites(tmp, "buildfail")
check(sites == [] and problem is None, "other model ignored")
sites, problem = external.load_sites(tmp, "buffalo_l")
check(problem is None and len(sites) == 1, "crawler output loads")
m = sites[0].match(noisy("ann").tolist(), set(), {})
check(m and m[0]["source"] == "stashdb.org" and m[0]["stash_id"] == "s-ann" and m[0]["image_url"] == "https://img/ann1", f"unlinked -> new from StashDB ({m[0]['name']} {m[0]['score']})")
m = sites[0].match(noisy("bea").tolist(), set(), {"42": "Bea Local"})
check(m[0]["id"] == "42" and m[0]["source"] == "local" and m[0]["name"] == "Bea Local", "linked -> your performer 42")
check(sites[0].match(noisy("bea").tolist(), {"42"}, {}) == [], "linked performer excluded when already on the post")
check(sites[0].match(unit(rng.normal(size=512)).tolist(), set(), {}) == [], "a stranger matches nobody")
merged = external.merge([{"id": "7", "name": "L", "score": 0.60, "source": "local"}],
                        [{"id": "stashdb.org:x", "name": "E", "score": 0.63, "source": "stashdb.org"}], 3)
check(merged[0]["id"] == "7", "local ranks above a similar-score external match")
check(external.summary(tmp, "buffalo_l") == [{"site": "stashdb.org", "performers": 3}], "summary for status line")
