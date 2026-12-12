"""Offline test of matching text read in frames to studios and performers (text.py). Run: python3 tests/test_text.py"""
import os, sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "stashnet"))
import text

def check(c, m): print(("PASS " if c else "FAIL ") + m); assert c, m

HOSTS = text.host_set()
STUDIOS = [
    {"id": "1", "name": "Brazzers", "aliases": [], "urls": ["https://www.brazzers.com/"]},
    {"id": "2", "name": "Jules Jordan Video", "aliases": ["JJV"], "urls": ["https://julesjordan.com"]},
    {"id": "3", "name": "RedGifs", "aliases": [], "urls": ["https://redgifs.com"]},
    {"id": "4", "name": "Vixen", "aliases": [], "urls": ["vixen.com"]},
    {"id": "5", "name": "Vixen", "aliases": [], "urls": []},  # same name, another studio
    {"id": "6", "name": "Brazzers Exxtra", "aliases": [], "urls": []},
]

check(text.normalise("VIXEN.COM ") == "vixencom", "normalise keeps a-z0-9 only, lowercased")
check(text.domain_label("https://www.brazzers.com/x") == "brazzers" and text.domain_label("vixen.com") == "vixen"
      and text.domain_label("not a url") == "", "a website's first domain label")

keys, host_ids = text.studio_keys(STUDIOS, HOSTS)
check(host_ids == {"3"}, "a studio named after a host is a host")
check("redgifs" not in keys, "a host's name is never a watermark key")
check("jjv" not in keys and "julesjordan" in keys, "keys under 5 characters count for nothing; website labels count")
check(sorted(keys["vixen"]) == ["4", "5"], "same-named studios share a key")

found = text.watermarks(["SISTER", "JULESJORDAN.COM"], keys)
check([s for s, _ in found] == ["2"], "a website watermark names its studio")
found = text.watermarks(["BRAZZERS EXXTRA"], keys)
check([s for s, _ in found] == ["6", "1"], "the longest key comes first")
found = text.watermarks(["VIXEN"], keys, sizes={"5": 30, "4": 2})
check([s for s, _ in found] == ["5", "4"], "a tie goes to the studio with most scenes")
check(text.watermarks(["REDGIFS"], keys) == [] and text.watermarks([], keys) == [], "a host or no text: nothing")
check(text.studio_keys(STUDIOS, HOSTS | {"1"})[1] == {"1", "3"}, "a studio id given as a host is one")

hs = text.handles(["OnlyFans.com/ann_rose", "follow @bea.star", "onlyfans / onlyfans"], HOSTS)
check(hs == [{"host": "onlyfans", "handle": "ann_rose"}, {"host": None, "handle": "bea.star"}],
      f"handles after a host or @, never a host's own name: {hs}")
check(text.handles(["REDGIFS"], HOSTS) == [], "a host's name alone is no handle")

PERFORMERS = [{"id": 7, "name": "Ann Rose", "alias_list": ["Annie R"], "urls": ["https://onlyfans.com/ann_rose_x/"]},
              {"id": 8, "name": "Bea", "alias_list": [], "urls": ["https://onlyfans.com/onlyfans"]}]
pk = text.performer_keys(PERFORMERS, HOSTS)
check(sorted(pk) == ["annier", "annrose", "annrosex"], f"performers by name, alias and link; short names and hosts left out ({sorted(pk)})")
check(text.names_in(["follow OnlyFans.com/ann_rose_x"], pk) == [("7", "annrosex")], "a performer's handle in text names them")
many = text.Keys({f"studio{n:05d}": [str(n)] for n in range(5000)})
check(text.names_in(["xx STUDIO04242 yy", "studio00007"], many) == [("7", "studio00007"), ("4242", "studio04242")],
      "thousands of keys: each found, by its start")

ph = text.performer_handles([{"id": 7, "name": "Ann Rose", "alias_list": [], "urls": ["https://onlyfans.com/ann_rose/"]},
                             {"id": 8, "name": "Bea", "alias_list": ["Bea Star"], "urls": []}])
check(ph["annrose"] == "7" and ph["beastar"] == "8", "performers by name, alias and the last part of their URLs")

check(text.look(["1", "1", "2", None, "3"], {"3"}) == ("1", 0.5),
      "a host is never the look but counts in its share; neighbours without a studio don't")
check(text.look(["1"] + ["3"] * 24, {"3"}) == ("1", 0.04), "one studio among host neighbours isn't a sure look")
check(text.look([None, "3"], {"3"}) is None, "no neighbour with a studio: no look")
check(text.combine("2", ("1", 0.9)) == {"id": "2", "how": "watermark", "sure": True, "share": 0.9},
      "a watermark wins over the look and is sure")
check(text.combine(None, ("1", 0.6))["sure"] and not text.combine(None, ("1", 0.5))["sure"],
      "the look is sure only over half")
check(text.combine(None, None) is None, "nothing read and no look: no guess")
