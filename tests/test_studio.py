"""Offline test of the Read text task and of the studio and text modes, with Stash, ffmpeg and the ML
server faked. Run: python3 tests/test_studio.py (needs numpy)."""
import json, os, shutil, sys, tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "stashnet"))
import numpy as np
import search
import stashnet as sn
sn.np = np
sn.log = lambda level, msg: None

def check(c, m): print(("PASS " if c else "FAIL ") + m); assert c, m

rng = np.random.default_rng(3)
D = 32
LOOKS = {w: sn.unit(rng.normal(size=D).astype(np.float32)) for w in ["studioA", "studioB", "redgifs"]}
def look(word): return sn.unit(LOOKS[word] + 0.1 * rng.normal(size=D).astype(np.float32) / np.sqrt(D))

STUDIOS = [{"id": "1", "name": "Brazzers", "aliases": [], "urls": ["https://brazzers.com"], "parent_studio": None,
            "scene_count": 9, "image_count": 0},
           {"id": "2", "name": "Vixen", "aliases": [], "urls": ["https://vixen.com"], "parent_studio": None,
            "scene_count": 9, "image_count": 0},
           {"id": "3", "name": "RedGifs", "aliases": [], "urls": [], "parent_studio": None,
            "scene_count": 0, "image_count": 40},
           {"id": "4", "name": "Brazzers Exxtra", "aliases": [], "urls": [], "parent_studio": {"id": "1"},
            "scene_count": 1, "image_count": 0}]
# what each file shows: its text in the averaged picture and in single frames
FILES = {"/v/s1.mp4": ("", "BRAZZERS.COM"),       # a watermark only a single frame shows
         "/v/s2.mp4": ("VIXEN", ""),              # read in the averaged picture
         "/v/s3.mp4": ("", ""),                   # no text: the look decides
         "/v/s4.mp4": ("BRAZZERS EXXTRA", ""),    # the child of its stored studio: doesn't differ
         "/i/c20.mp4": ("VIXEN.COM", ""),         # RedGifs-hosted clip, watermark of a real studio
         "/i/p21.jpg": ("OnlyFans.com/ann_rose", ""),
         "/v/broken.mp4": None}
SOURCES = {"scene:1": ("/v/s1.mp4#1#1", "/v/s1.mp4", 600.0), "scene:2": ("/v/s2.mp4#1#1", "/v/s2.mp4", 600.0),
           "scene:3": ("/v/s3.mp4#1#1", "/v/s3.mp4", 600.0), "scene:4": ("/v/s4.mp4#1#1", "/v/s4.mp4", 600.0),
           "scene:9": ("/v/broken.mp4#1#1", "/v/broken.mp4", 60.0),
           "image:20": ("/i/c20.mp4#1#1", "/i/c20.mp4", 10.0), "image:21": ("/i/p21.jpg#1#1", "/i/p21.jpg", None)}
STORED = {"scene:1": None, "scene:2": None, "scene:3": None, "scene:4": "1", "scene:9": None,
          "image:20": "3", "image:21": None,
          **{f"scene:{n}": "2" for n in range(30, 40)}, **{f"image:{n}": "3" for n in range(50, 60)}}
reads = []

class FakeStash:
    def __init__(self, conn=None): pass
    def text_sources(self): return dict(SOURCES)
    def studios(self): return STUDIOS
    def item_studios(self): return dict(STORED)
    def performer_urls(self):
        return [{"id": "7", "name": "Ann Rose", "alias_list": [], "urls": ["https://onlyfans.com/ann_rose"]}]

def fake_frames(path, duration, times=sn.TEXT_FRAMES):
    reads.append(("frames", path))
    if FILES[path] is None:
        raise sn.Unreadable("moov atom not found")
    return [path] * len(times)

def fake_mean(frames):
    reads.append(("mean", frames[0]))
    return f"mean|{frames[0]}".encode()

def fake_png(frame):
    reads.append(("frame", frame))
    return f"frame|{frame}".encode()

def fake_extract(path, seconds, scale=None):
    reads.append(("frame", path))
    return f"{'still' if seconds is None else 'frame'}|{path}".encode()

def fake_ocr(picture):
    if picture == sn.blank_picture():  # the picture that checks the model runs (its bytes can hold a "|")
        return []
    kind, path = picture.decode().split("|")
    mean, single = FILES[path]
    said = mean if kind in ("mean", "still") else single
    return [said] if said else []

# the real picture helpers, before they're faked below
a = np.arange(2 * 3 * 3, dtype=np.uint8).reshape(2, 3, 3)
check(np.array_equal(sn.ppm_array(b"P6\n3 2\n255\n" + a.tobytes()), a), "a PPM from ffmpeg becomes an RGB array")
picture = sn.png(sn.ppm_array(b"P6\n3 2\n255\n" + a.tobytes()))
import struct, zlib
idat = picture[33 + 8:33 + 8 + struct.unpack(">I", picture[33:37])[0]]
rows = np.frombuffer(zlib.decompress(idat), np.uint8).reshape(2, 1 + 9)
check(picture.startswith(b"\x89PNG") and np.array_equal(rows[:, 1:].reshape(2, 3, 3), a), "a PNG holds the pixels as they are")
mean = sn.mean_png([np.zeros((2, 3, 3), np.uint8), np.full((2, 3, 3), 200, np.uint8)])
check(zlib.decompress(mean[41:41 + struct.unpack(">I", mean[33:37])[0]])[1] == 100, "the average of frames, pixel by pixel")

sn.Stash = FakeStash
sn.text_frames, sn.mean_png, sn.png, sn.extract_frame, sn.ml_text = fake_frames, fake_mean, fake_png, fake_extract, fake_ocr
sn.ml_reachable = lambda: True

tmp = tempfile.mkdtemp(); conn = {"Dir": tmp}
folder = os.path.join(tmp, "stashnet", "search")
try:
    sn.READ_TEXT = False
    check(sn.build_text(conn) == {"off": True} and not os.path.exists(os.path.join(folder, sn.TEXT_FILE)),
          "Read text with Text reading off: nothing is read")

    # Text reading without Visual search: Read text makes the folder, text and studio work from the text alone
    alone = {"Dir": tempfile.mkdtemp()}
    _search, sn.VISUAL_SEARCH, sn.READ_TEXT = sn.VISUAL_SEARCH, False, True
    try:
        check(sn.studio(alone, {})["problem"] == "nothing_read", "studio, search off, nothing read yet: nothing_read")
        logged = []
        sn.log = lambda level, msg: logged.append((level, msg))
        r = sn.run_task(alone, "update_text", sn.build_text)
        sn.log = lambda level, msg: None
        own = os.path.join(sn.data_dir(alone), "search")
        check(r == {"read": 6, "new": 6, "failed": 0, "unreadable": 1}
              and os.path.exists(os.path.join(own, sn.TEXT_FILE)) and not os.path.exists(os.path.join(own, sn.MANIFEST)),
              f"update_text reads the text without a search index, into a search folder of its own ({r})")
        check(("i", f"StashNet {sn.VERSION}: Read text started") in logged and any(level == "p" for level, _ in logged),
              "the log names the version when it starts, and Stash is told its progress")
        check(sn.text_mode(alone, {"query": "vixen"})["items"], "the text mode works without a search index")
        out = sn.studio(alone, {})
        found = {f"{e['type']}:{e['id']}": e for e in out["items"]}
        check(out["problem"] is None and found["scene:1"]["guess"]["how"] == "watermark"
              and found["scene:1"]["look"] is None and "scene:3" not in found,
              "studio with Visual search off: watermarks alone guess, no look, no error")
        check(sn.studio(alone, {"item": {"type": "scene", "id": "3"}})["items"][0]["guess"] is None,
              "studio with search off: an item without a watermark has no guess")
        check(sn.studio(alone, {"item": {"type": "scene", "id": "77"}})["problem"] == "not_read",
              "studio with search off: an item not read is not_read")
        sn.READ_TEXT = False
        check(sn.studio(alone, {})["problem"] == "ocr_off", "studio with both search and text off: ocr_off")
        sn.READ_TEXT = True
        # saves every SAVE_SECONDS (0 here: after each item), and stops when the ML server goes away, keeping what it read
        os.remove(os.path.join(own, sn.TEXT_FILE))
        _every, _row, _ocr = sn.SAVE_SECONDS, sn.SEARCH_FAILS_IN_A_ROW, sn.ml_text
        sn.SAVE_SECONDS, sn.SEARCH_FAILS_IN_A_ROW, sn.WORKERS = 0, 2, 1
        saves = []
        sn.ml_text = lambda picture: _ocr(picture) if b"s1" in picture or b"s2" in picture or picture == sn.blank_picture() \
            else (_ for _ in ()).throw(OSError("ML down"))
        try:
            sn.read_text(FakeStash(), own, on_save=lambda: saves.append(1))
            check(False, "a run where everything fails stops")
        except RuntimeError as e:
            check("Read text stopped" in str(e) and "kept" in str(e), f"too many failures in a row stop it ({e})")
        kept = sn.read_text_file(own)
        check(set(kept) == {"scene:1", "scene:2"} and saves, f"a stopped run keeps what it read, saved as it went ({sorted(kept)})")
        sn.SAVE_SECONDS, sn.SEARCH_FAILS_IN_A_ROW, sn.ml_text = _every, _row, _ocr
    finally:
        sn.VISUAL_SEARCH = _search
        shutil.rmtree(alone["Dir"], ignore_errors=True)
    sn.READ_TEXT = False
    check(sn.studio(conn, {})["problem"] == "index_empty", "no search index: index_empty")

    index = search.Index(np, os.path.join(tmp, "stashnet"), sn.CLIP_MODEL)
    rows = [("scene:3@5.0", "s3", look("studioB")), ("scene:1@5.0", "s1", look("studioA")),
            ("scene:2@5.0", "s2", look("studioB")), ("scene:4@5.0", "s4", look("studioA")),
            ("image:20", "i20", look("redgifs")), ("image:21", "i21", look("redgifs"))]
    rows += [(f"scene:{n}@5.0", f"s{n}", look("studioB")) for n in range(30, 40)]
    rows += [(f"image:{n}", f"i{n}", look("redgifs")) for n in range(50, 60)]
    index.save(rows)
    # Read text in frames off: the look alone (issue #19)
    look_only = sn.studio(conn, {})
    found = {f"{e['type']}:{e['id']}": e for e in look_only["items"]}
    check(look_only["problem"] is None and look_only["read"] == 0, "Read text off: studio still answers")
    check(found["scene:3"]["guess"]["how"] == "look" and found["scene:3"]["guess"]["id"] == "2"
          and found["scene:1"]["guess"]["how"] == "look" and not found["scene:1"]["watermark"],
          "Read text off: the look of its neighbours guesses, without watermarks")
    check(sn.studio(conn, {"which": "differs"})["items"] == [], "Read text off: nothing differs without watermarks")
    check(sn.studio(conn, {"item": {"type": "scene", "id": "77"}})["problem"] == "not_indexed",
          "an item that isn't in the search index: not_indexed")
    sn.READ_TEXT = True

    read = sn.read_text(FakeStash(), folder)["new"]
    stored = sn.read_text_file(folder)
    check(read == 6 and "scene:9" not in stored, f"text read from every readable item ({read})")
    check(stored["scene:2"]["frames"] == "mean" and ("frame", "/v/s2.mp4") not in reads,
          "a studio named in the averaged picture: single frames aren't read")
    check(stored["scene:1"] == {"src": "/v/s1.mp4#1#1", "text": ["BRAZZERS.COM"], "frames": "single"},
          "no studio in the averaged picture: each frame is read and kept")
    check(stored["image:21"]["frames"] == "image", "a still is read as it is")
    failed = json.load(open(os.path.join(folder, sn.TEXT_FAILED_FILE)))
    check(failed["scene:9"]["src"] == "/v/broken.mp4#1#1", "an unreadable file waits in text-failed.json")

    class Getter:
        def get(self, url): return b"jpg|" + url.encode()
    seen = []
    original_ml = sn.ml_text
    sn.ml_text = lambda picture: seen.append(picture) or ["BRAZZERS.COM"]
    got = sn.read_item_text(("t", ("http://s/t.jpg", "thumbnail"), None), None, Getter())
    sn.ml_text = original_ml
    check(got["frames"] == "image" and seen == [b"jpg|http://s/t.jpg"], "a still's thumbnail is downloaded and read as it is")
    reads.clear()
    written = os.path.getmtime(os.path.join(folder, sn.TEXT_FILE))
    sn.ml_text = lambda picture: (_ for _ in ()).throw(AssertionError("the model was asked"))
    check(sn.read_text(FakeStash(), folder)["new"] == 0 and reads == []
          and os.path.getmtime(os.path.join(folder, sn.TEXT_FILE)) == written,
          "a second run reads nothing again, asks no model and writes nothing")
    sn.ml_text = fake_ocr
    SOURCES["scene:2"] = ("/v/s2.mp4#2#1", "/v/s2.mp4", 600.0)
    check(sn.read_text(FakeStash(), folder)["new"] == 1 and ("mean", "/v/s2.mp4") in reads, "a changed file is read again")
    SOURCES["scene:2"] = ("/v/s2.mp4#3#1", "/v/s2.mp4", 600.0)
    sn.ml_text = lambda picture: (_ for _ in ()).throw(OSError("ML down"))
    try:
        sn.read_text(FakeStash(), folder)
        check(False, "the OCR model doesn't run: Read text fails")
    except RuntimeError as e:
        check("OCR model" in str(e) and sn.read_text_file(folder)["scene:1"],
              f"the OCR model doesn't run: Read text fails, the text read before is kept ({e})")
    sn.ml_text = fake_ocr
    check(sn.read_text(FakeStash(), folder)["new"] == 1, "and reads it once the model runs")

    out = sn.studio(conn, {})
    found = {f"{e['type']}:{e['id']}": e for e in out["items"]}
    check(out["problem"] is None and out["read"] == 6, "studio answers")
    check(found["scene:1"]["guess"] == {"id": "1", "name": "Brazzers", "how": "watermark", "sure": True,
                                        "share": found["scene:1"]["guess"]["share"]},
          "a watermark names the studio, sure")
    check(found["scene:3"]["guess"]["how"] == "look" and found["scene:3"]["guess"]["id"] == "2"
          and found["scene:3"]["guess"]["sure"], "no text: the look of its neighbours decides")
    check("scene:4" not in found, "missing leaves out items with a studio")
    check(found["image:20"]["studio"] == {"id": "3", "name": "RedGifs", "host": True}
          and found["image:20"]["guess"]["id"] == "2", "a host as studio counts as missing")
    check("image:21" not in found, "missing leaves out an item nothing guesses (only host neighbours, no watermark)")
    ann = sn.studio(conn, {"item": {"type": "image", "id": "21"}})["items"][0]
    check(ann["guess"] is None and ann["handles"] == [{"host": "onlyfans", "handle": "ann_rose",
                                            "performer": {"id": "7", "name": "Ann Rose"}}],
          "a handle after a host names its performer")
    order = [e["guess"]["sure"] if e["guess"] else False for e in out["items"]]
    check(order == sorted(order, reverse=True), "sure guesses first")

    differs = sn.studio(conn, {"which": "differs"})["items"]
    check([(e["type"], e["id"]) for e in differs] == [("image", "20")],
          "differs: the watermark names another studio than the stored one; a parent's child doesn't count")
    check(len(sn.studio(conn, {"which": "all", "types": ["scene"]})["items"]) == 14, "all indexed items, of one type")
    check(len(sn.studio(conn, {"which": "all", "limit": 2})["items"]) == 2, "limit caps the items")
    one = sn.studio(conn, {"item": "http://localhost:9999/scenes/4"})
    check(one["items"][0]["guess"]["id"] == "4", "one item by its Stash link, whatever its stored studio")
    check(sn.studio(conn, {"item": {"type": "scene", "id": "30"}})["items"][0]["text"] == [],
          "an indexed item whose text isn't read yet: the look alone")
    check(sn.studio(conn, {"hosts": ["vixen"]})["items"] and
          all((e["guess"] or {}).get("id") != "2" for e in sn.studio(conn, {"hosts": ["vixen"]})["items"]),
          "hosts replaces the list: a host is never a guess")
    for bad in ({"item": {"type": "marker", "id": "1"}}, {"which": "some"}, {"types": ["marker"]}):
        try:
            sn.studio(conn, bad)
            check(False, f"{bad} is refused")
        except ValueError:
            check(True, f"{bad} is a GraphQL error")
    check(sn.without_numpy("studio", {}) == {"problem": "needs_numpy", "items": [], "read": 0}, "without numpy")
    check("studio" in sn.CAPABILITIES, "studio is a capability")

    # the text mode: the same stored text, more ways in
    one = sn.text_mode(conn, {"item": "http://localhost:9999/images/21"})
    check(one["items"] == [{"type": "image", "id": "21", "text": ["OnlyFans.com/ann_rose"], "found": [],
                            "handles": [{"host": "onlyfans", "handle": "ann_rose",
                                         "performer": {"id": "7", "name": "Ann Rose"}}]}],
          "text of one item, with its handles")
    hits = sn.text_mode(conn, {"query": "Vixen . com"})["items"]
    check([(e["type"], e["id"]) for e in hits] == [("image", "20")], "query: case, spaces and punctuation ignored")
    check(sn.text_mode(conn, {"query": "vixen", "types": ["scene"]})["items"][0]["id"] == "2", "query within types")
    named = {f"{e['type']}:{e['id']}": e["found"] for e in sn.text_mode(conn, {"names": ["studio", "performer"]})["items"]}
    check(set(named) == {"scene:1", "scene:2", "scene:4", "image:20", "image:21"},
          f"names: only the items that name someone ({sorted(named)})")
    check(named["scene:4"][0] == {"kind": "studio", "id": "4", "name": "Brazzers Exxtra", "key": "brazzersexxtra"}
          and {f["id"] for f in named["scene:4"]} == {"4", "1"}, "a studio inside a longer name is found too, longest first")
    check(named["image:21"] == [{"kind": "performer", "id": "7", "name": "Ann Rose", "key": "annrose"}],
          "a performer named by their handle")
    check(len(sn.text_mode(conn, {"limit": 2})["items"]) == 2 and sn.text_mode(conn, {})["read"] == 6,
          "every item read, capped by limit")
    check(sn.text_mode(conn, {"item": {"type": "scene", "id": "40"}})["problem"] == "not_read", "not_read")
    for bad in ({"names": ["tag"]}, {"query": " . "}, {"item": {"type": "marker", "id": "1"}}):
        try:
            sn.text_mode(conn, bad)
            check(False, f"{bad} is refused")
        except ValueError:
            check(True, f"{bad} is a GraphQL error")
    check("text" in sn.CAPABILITIES and sn.without_numpy("text", {})["read"] == 0, "text: capability, without numpy")
    sn.READ_TEXT = False
    check(sn.text_mode(conn, {})["problem"] == "ocr_off", "text with Read text off: ocr_off")
    sn.READ_TEXT = True

    checks = sn.text_checks(FakeStash(), conn)
    by_id = {c["id"]: c for c in checks}
    check(by_id["text_pending"]["ok"] == 7 and by_id["text_failed"]["items"][0]["id"] == "9",
          "checks: what's read, and what couldn't be")
    _counts = by_id["text_pending"]["counts"]
    check(sum(c["read"] for c in _counts.values()) == 7 and sum(c["total"] for c in _counts.values()) == by_id["text_pending"]["total"]
          and set(_counts) <= {"scene", "clip", "image"}, f"checks: read and total per kind, as the Tools page shows them ({_counts})")
    check(_counts.get("clip", {}).get("total") == 1 and _counts.get("image", {}).get("total") == 1,
          f"a clip (an image with a length) is counted apart from a still image ({_counts})")

    # Longest scene or clip (textMaxMinutes): longer ones aren't read, but text already read from them is kept
    _src = {"scene:1": ("a#1", "/v/a.mp4", 7200.0), "scene:2": ("b#1", "/v/b.mp4", 120.0),
            "scene:3": ("c#1", "/v/c.mp4", 5400.0), "image:4": ("d#1", "/i/d.jpg", None)}
    _read = {"scene:3": {"src": "c#1"}}
    sn.TEXT_MAX_MINUTES = 30
    check(set(sn.text_to_read(_src, _read)) == {"scene:2", "scene:3", "image:4"},
          "a length limit leaves out longer scenes not read yet, keeps one already read, and every still")
    sn.TEXT_MAX_MINUTES = 0
    check(sn.text_to_read(_src, _read) == _src, "no limit: every scene and clip is read")
    class LengthStash:
        def duration(self, kind, item_id): return {"1": 7200.0, "2": 120.0}.get(item_id)
    sn.TEXT_MAX_MINUTES = 30
    check(sn.unread_problem(LengthStash(), "scene:1") == "too_long" and sn.unread_problem(LengthStash(), "scene:2") == "not_read"
          and sn.unread_problem(LengthStash(), "image:9") == "not_read",
          "an item without text: too_long when it's longer than the limit, else not_read")
    sn.TEXT_MAX_MINUTES = 0
    check(sn.unread_problem(LengthStash(), "scene:1") == "not_read", "no limit: an unread item is not_read")
    check(sn.text_minutes("30") == 30 and sn.text_minutes("") == 0 and sn.text_minutes("-5") == 0, "textMaxMinutes is read as minutes, 0 for all")

    # every update step costs what changed: Read text with nothing new, and with one new item, on 20,000 items
    import time
    big = {f"{'scene' if n % 2 else 'image'}:{n}": (f"/v/{n}.mp4#1#1", "/v/s3.mp4", 600.0) for n in range(20000)}
    class BigStash(FakeStash):
        def text_sources(self): return dict(big)
    many = os.path.join(tmp, "many")
    sn.write_json_file(os.path.join(many, sn.TEXT_FILE), {"rules": sn.text.RULES, "items": {
        code: {"src": src, "text": ["SOME WORDS"], "frames": "mean"} for code, (src, _, _) in big.items()}})
    sn.save_text(many, sn.read_text_file(many), {}, {})
    reads.clear()
    started = time.perf_counter()
    r = sn.read_text(BigStash(), many)
    noop = time.perf_counter() - started
    check(r["new"] == 0 and reads == [] and noop < 2, f"nothing new on 20,000 items: nothing read, {noop:.2f} s")
    big["scene:20001"] = ("/v/new.mp4#1#1", "/v/s2.mp4", 600.0)
    started = time.perf_counter()
    r = sn.read_text(BigStash(), many)
    one = time.perf_counter() - started
    check(r["new"] == 1 and r["read"] == 20001 and one < 3, f"one new item on 20,000: only it is read, {one:.2f} s")
    print(f"TIMING Read text on 20,000 items, Stash and OCR faked: no-op {noop:.3f} s, one new item {one:.3f} s")
finally:
    shutil.rmtree(tmp, ignore_errors=True)  # Windows: the index is still memory-mapped
print("all studio tests passed")
