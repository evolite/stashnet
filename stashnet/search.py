"""Visual search: CLIP vectors of several frames of each marker, clip and scene (a scene's are the tiles of Stash's
scrubber sprite) and one per still image, so a text ("red dress on a beach") or an item ("more like this") can rank
the library. An item scores as its best-matching frame. Vectors come from Immich ML's CLIP task; this module only
stores and ranks them, so it runs without Stash or a GPU.

Index, in <data>/search/, as segments: an update writes a new segment with what it read and marks the replaced and
removed items dead in the older ones, so nothing already stored is written again. Segments are merged four at a
time as they pile up, and a segment that is a quarter dead is rewritten without its dead rows. Each segment is
  s<n>.vectors.f16  one unit-length vector per row, little-endian float16, read through a memory map
  s<n>.codes.npy    int64 per row: kind << 40 | id (kind is the index in TYPES); an item's rows are next to each
                    other, and an item lives in one segment only
  s<n>.at.npy       float64 per row: the second of a video frame (a marker's is in its scene's time), NaN for a
                    single picture
  s<n>.items.jsonl  one line per item, in row order, read only by updates: {key, src, pics?}. src says what was
                    read, so a changed screenshot, thumbnail, file or marker range is read again; pics names the
                    picture of each row (file, size and second), so a re-read item keeps the vectors of pictures
                    it still has. A single picture's picture is its src
  s<n>.del<g>.npy   optional: codes of the segment's items that are dead
  s<n>.means.f16    optional: each item's average vector, unit length, little-endian float16, one row per item;
                    written the first time it's needed, so asking for items' averages doesn't read every frame
  s<n>.lines.npy    int64 per item, plus one: where each line of items.jsonl starts, so one item's line can be read
                    without reading the rest (a library of millions doesn't fit in memory as dicts)
  s<n>.src.npy      uint64 per item: a hash of its src (src_hash()), so an update can tell what changed without
                    reading items.jsonl; both are written with the segment, or worked out once for an older one
manifest.json lists the segments and is written last; files it doesn't list are left-overs and get removed.
Format 1 (vectors.f16 + entries.jsonl for the whole index) is still read, and the next update converts it.
"""

import contextlib
import hashlib
import json
import math
import os
import re
import time
from concurrent.futures import ThreadPoolExecutor

import filelock

FORMAT = 2
TYPES = ("marker", "image", "scene")
KIND = {t: n for n, t in enumerate(TYPES)}
ID_BITS = 40
# Items a restored backup knows but this Stash doesn't have keep their old id plus GONE_ID: still a valid key, never
# one of this Stash's items (stashnet_backup)
GONE_ID = 1 << 39
CHUNK = 1 << 16  # rows scored at a time across all scan threads (200 MB as float32), so memory stays flat
THREADS = 1  # scan threads, set from the Workers setting; more than MAX_THREADS only waits on memory
MAX_THREADS = 4
MERGE = 4  # segments merged at once as they pile up
DEAD_SHARE = 0.25  # a segment with this share of dead rows is rewritten without them
VECTORS = "vectors.f16"
ITEMS, PART = "items.jsonl", ".part"
SEGMENT_PARTS = (VECTORS, "codes.npy", "at.npy", ITEMS)
MEANS = "means.f16"  # half of float32's reads, for the same rankings: a call often reads them all from disk
LINES, SRC = "lines.npy", "src.npy"
SEGMENT_FILE = re.compile(r"^s\d{6}\.")
LEGACY_FILES = (VECTORS, "entries.jsonl")


@contextlib.contextmanager
def update_lock(root):
    """Held while the index in <root>/search is updated: a second update at the same time would write segments of
    the same name. Raises RuntimeError when another update holds it."""
    folder = os.path.join(root, "search")
    os.makedirs(folder, exist_ok=True)
    with open(os.path.join(folder, "update.lock"), "a+") as f:
        try:
            filelock.lock(f, blocking=False)
        except OSError:
            raise RuntimeError("the search index is already being updated") from None
        yield  # closing the file releases the lock


def parse_key(key):
    """("scene", "12", 31.5) from "scene:12@31.5"; seconds is None for markers and images."""
    kind, rest = key.split(":", 1)
    item_id, _, at = rest.partition("@")
    return kind, item_id, float(at) if at else None


def code_of(kind, item_id):
    return (KIND[kind] << ID_BITS) | int(item_id)


def item_of(code):
    """("scene", "12") from a code."""
    code = int(code)
    return TYPES[code >> ID_BITS], str(code & ((1 << ID_BITS) - 1))


def item_code(item):
    """The code of an item key ("scene:12" or "scene:12@31.5")."""
    kind, item_id, _ = parse_key(item)
    return code_of(kind, item_id)


def gone_item(item):
    """The key a restored backup's `item` keeps when this Stash doesn't have it: its old id plus GONE_ID, so it counts
    as a deleted item and never stands for another."""
    kind, _, item_id = item.partition(":")
    return f"{kind}:{int(item_id) + GONE_ID}" if item_id.isdigit() else item


def src_hash(src):
    """A uint64 for an item's src: equal srcs hash alike, a changed one (almost surely) differently."""
    return int.from_bytes(hashlib.blake2b(str(src).encode(), digest_size=8).digest(), "little")


def save_array(np, path, array):
    """Writes `array` to `path` whole or not at all (save_whole)."""
    save_whole(path, lambda f: np.save(f, array))


def save_whole(path, write):
    """Writes `path` with write(file) whole or not at all; a call reading the index may find it can't write there
    (or an update replaced the segment meanwhile), which only means working it out again next time."""
    try:
        with open(path + PART, "wb") as f:
            write(f)
        os.replace(path + PART, path)
    except OSError:
        pass


def sum_runs(np, rows, starts, lengths):
    """The sum of rows[start:start + length] for each run, in order. Runs of one length are gathered and summed
    together: 4x faster than np.add.reduceat over the rows (0.9 s to 0.2 s for 65k rows of 768)."""
    out = np.empty((len(starts), rows.shape[1]), np.float32)
    for length in np.unique(lengths):
        which = np.flatnonzero(lengths == length)
        out[which] = rows[starts[which][:, None] + np.arange(length)].sum(axis=1)
    return out


class Segment:
    """One segment's rows: codes and seconds in memory, vectors read through a memory map. Groups are the items."""

    def __init__(self, np, name, codes, at, vectors, dead=None, deleted=0, items=None, folder=None):
        self.np, self.name, self.codes, self.at, self.vectors = np, name, codes, at, vectors
        self.deleted, self.folder, self._items, self._means = deleted, folder, items, None
        self._lines, self._hashes = None, None
        n = len(codes)
        self.starts = np.flatnonzero(np.r_[True, codes[1:] != codes[:-1]]) if n else np.zeros(0, np.int64)
        self.ends = np.r_[self.starts[1:], n].astype(np.int64)
        self.gcodes = codes[self.starts]
        self.dead_codes = np.zeros(0, np.int64) if dead is None else np.asarray(dead, np.int64)
        self.alive = ~np.isin(self.gcodes, self.dead_codes)
        self.live_rows = int((self.ends - self.starts)[self.alive].sum())

    @classmethod
    def load(cls, np, folder, entry, dim):
        name = entry["name"]
        path = os.path.join(folder, name)
        codes = np.load(path + ".codes.npy")
        at = np.load(path + ".at.npy")
        vectors = np.memmap(f"{path}.{VECTORS}", "<f2", "r", shape=(len(codes), dim)) if len(codes) else \
            np.zeros((0, dim), "<f2")
        deleted = entry.get("deleted") or 0
        dead = np.load(f"{path}.del{deleted}.npy") if deleted else None
        return cls(np, name, codes, at, vectors, dead, deleted, folder=folder)

    @property
    def rows(self):
        return len(self.codes)

    def items(self):
        """One {key, src, pics?} per group, in order (read from items.jsonl the first time). Holds every item in
        memory: for one item, entry(g)."""
        if self._items is None:
            self._items = [json.loads(line) for line in self.raw_lines(0, len(self.starts))]
        return self._items

    def _path(self, part):
        return os.path.join(self.folder, f"{self.name}.{part}")

    def _index_lines(self):
        """(line starts, src hashes) of items.jsonl: from lines.npy and src.npy, else read once through the file,
        a line at a time, and saved there (a segment's items never change)."""
        np = self.np
        if self._lines is not None:
            return
        n = len(self.starts)
        try:
            lines, hashes = np.load(self._path(LINES)), np.load(self._path(SRC))
            if len(lines) == n + 1 and len(hashes) == n:
                self._lines, self._hashes = lines, hashes
                return
        except (OSError, ValueError):
            pass
        starts, hashes, at = [], [], 0
        with open(self._path(ITEMS), "rb") as f:
            for line in f:
                if line.strip():
                    starts.append(at)
                    hashes.append(src_hash(json.loads(line)["src"]))
                at += len(line)
        if len(starts) != n:
            raise RuntimeError(f"search index: {self.name} has {len(starts)} items for {n} groups; run Update "
                               "search index again")
        self._lines, self._hashes = np.array(starts + [at], np.int64), np.array(hashes, np.uint64)
        save_array(np, self._path(LINES), self._lines)
        save_array(np, self._path(SRC), self._hashes)

    def src_hashes(self):
        """src_hash of each group's src."""
        if self._items is not None and self.folder is None:
            return self.np.array([src_hash(item["src"]) for item in self._items], self.np.uint64)
        self._index_lines()
        return self._hashes

    def raw_lines(self, g0, g1):
        """The items.jsonl lines of groups g0 up to g1, as text, read without the rest of the file."""
        if self._items is not None and self.folder is None:
            return [json.dumps(item) for item in self._items[g0:g1]]
        self._index_lines()
        if g1 <= g0:
            return []
        a, b = int(self._lines[g0]), int(self._lines[g1])
        with open(self._path(ITEMS), "rb") as f:
            f.seek(a)
            data = f.read(b - a).decode()
        return [line for line in data.split("\n") if line.strip()]

    def entry(self, g):
        """Group g's {key, src, pics?}."""
        if self._items is not None:
            return self._items[g]
        return json.loads(self.raw_lines(g, g + 1)[0])

    def chunks(self, size=CHUNK):
        """(first group, end group) ranges covering whole groups, about `size` rows each."""
        np = self.np
        if not len(self.starts):
            return []
        cuts = np.unique(np.searchsorted(self.starts, np.arange(0, self.rows, max(1, size))))
        bounds = [int(c) for c in cuts] + [len(self.starts)]
        return list(zip(bounds[:-1], bounds[1:]))

    def floats(self, a, b):
        return self.np.asarray(self.vectors[a:b], self.np.float32)

    def group_sums(self, sel):
        """The sum of each selected group's vectors (sel: a mask over the groups), in group order."""
        np = self.np
        picked = np.flatnonzero(sel)
        if len(picked) < 1000:  # few: read just their rows
            return np.stack([self.floats(int(self.starts[g]), int(self.ends[g])).sum(axis=0) for g in picked])
        parts = []
        for g0, g1 in self.chunks():
            if sel[g0:g1].any():
                a, b = int(self.starts[g0]), int(self.ends[g1 - 1])
                parts.append(sum_runs(np, self.floats(a, b), self.starts[g0:g1][sel[g0:g1]] - a,
                                      (self.ends - self.starts)[g0:g1][sel[g0:g1]]))
        return np.concatenate(parts)

    def means(self):
        """Each group's average vector, unit length (float16, groups x dim): read from s<n>.means.f16, else worked
        out from every row once and saved there (a segment's rows never change)."""
        np = self.np
        if self._means is not None:
            return self._means
        dim = self.vectors.shape[1]
        path = os.path.join(self.folder, f"{self.name}.{MEANS}") if self.folder else None
        if path and os.path.exists(path) and os.path.getsize(path) == len(self.starts) * dim * 2:
            self._means = np.memmap(path, "<f2", "r", shape=(len(self.starts), dim))
            return self._means
        sums = self.group_sums(np.ones(len(self.starts), bool)) if len(self.starts) else np.zeros((0, dim), np.float32)
        sums /= np.maximum(np.linalg.norm(sums, axis=1, keepdims=True), 1e-12)
        self._means = sums.astype("<f2")
        if path:
            save_whole(path, lambda f: f.write(self._means.tobytes()))
        return self._means

    def group_best(self, score, ok):
        """Each group's best score (-inf where ok, a mask over the groups, is False)."""
        return self.group_scores(score, ok, self.np.maximum)

    def group_worst(self, score, ok):
        """Each group's lowest score (-inf where ok is False)."""
        return self.group_scores(score, ok, self.np.minimum)

    def group_mean(self, score, ok):
        """Each group's average score (-inf where ok is False): for a linear score, the score of its average
        frame (not made unit length), at the cost of group_best."""
        sums = self.group_scores(score, ok, self.np.add)
        return sums / (self.ends - self.starts)

    def group_scores(self, score, ok, ufunc):
        """ufunc (maximum, minimum or add) over each group's scores; -inf where ok is False."""
        np = self.np
        top = np.full(len(self.starts), -np.inf, np.float32)
        threads = max(1, min(THREADS, MAX_THREADS))

        def scan(span):
            g0, g1 = span
            a, b = int(self.starts[g0]), int(self.ends[g1 - 1])
            top[g0:g1] = ufunc.reduceat(score(self.floats(a, b)), self.starts[g0:g1] - a)

        spans = [(g0, g1) for g0, g1 in self.chunks(CHUNK // threads) if ok[g0:g1].any()]
        if threads > 1 and len(spans) > 1:
            with ThreadPoolExecutor(threads) as pool:
                list(pool.map(scan, spans))
        else:
            for span in spans:
                scan(span)
        return top

    def best_frame(self, g, score):
        """{type, id, at?} of group g, at its best-scoring frame."""
        a, b = int(self.starts[g]), int(self.ends[g])
        row = a + (int(self.np.argmax(score(self.floats(a, b)))) if b - a > 1 else 0)
        kind, item_id = item_of(self.gcodes[g])
        at = float(self.at[row])
        return {"type": kind, "id": item_id, **({} if math.isnan(at) else {"at": at})}

    def group_pictures(self, g):
        """(picture, row) of group g's rows: a frame's pic, a single picture's src, else the frame's key."""
        item = self.entry(g)
        a = int(self.starts[g])
        pics = item.get("pics") or [None] * int(self.ends[g] - a)
        for row, pic in enumerate(pics, a):
            # a scene's frame stored before scenes named theirs: named as they are now, by its src (file, size and
            # rules) and second, so a change of visual search level keeps it
            at = self.at[row]
            if pic:
                picture = pic
            elif math.isnan(at):
                picture = item["src"]
            elif item["key"].startswith("scene:"):
                picture = f"{item['src']}@{round(float(at), 1)}"
            else:
                picture = None
            if picture:
                yield picture, row


class Pictures:
    """{picture: vector} of stored pictures, read from the segments when asked for."""

    def __init__(self, where):
        self.where = where  # picture -> (segment, row)

    def __contains__(self, picture):
        return picture in self.where

    def __getitem__(self, picture):
        seg, row = self.where[picture]
        return seg.floats(row, row + 1)[0]

    def __iter__(self):
        return iter(self.where)

    def __len__(self):
        return len(self.where)


class Index:
    def __init__(self, np, root, model):
        self.np, self.dir, self.model = np, os.path.join(root, "search"), model
        self.segments, self.dim, self.next, self.updated_at = [], 0, 0, 0
        for attempt in range(3):  # an update may replace a segment between reading the manifest and its files
            try:
                self._load()
                return
            except FileNotFoundError:
                if attempt == 2:
                    raise
                self.segments = []
                time.sleep(0.2)

    def _load(self):
        np = self.np
        try:
            with open(os.path.join(self.dir, "manifest.json")) as f:
                manifest = json.load(f)
        except (OSError, ValueError):
            return
        if manifest.get("model") != self.model:
            return
        if manifest.get("format") == 1:
            return self._load_legacy(manifest)
        if manifest.get("format") != FORMAT:
            return
        self.dim, self.next, self.updated_at = manifest["dim"], manifest.get("next", 0), manifest.get("updated_at", 0)
        self.segments = [Segment.load(np, self.dir, entry, self.dim) for entry in manifest.get("segments", [])]

    def _load_legacy(self, manifest):
        """Format 1: one vectors.f16 and entries.jsonl for the whole index. Read as one segment; the next update
        writes it out as a proper one."""
        np = self.np
        if not manifest.get("items"):
            return
        with open(os.path.join(self.dir, "entries.jsonl")) as f:
            rows = [json.loads(line) for line in f if line.strip()]
        count, dim = manifest["items"], manifest["dim"]
        keys = [r["key"] for r in rows]
        codes = np.array([item_code(k) for k in keys], np.int64)
        at = np.array([(parse_key(k)[2] if "@" in k else np.nan) for k in keys], np.float64)
        order = np.argsort(codes, kind="stable")  # an item's rows next to each other
        vectors = np.fromfile(os.path.join(self.dir, VECTORS), "<f2", count=count * dim).reshape(count, dim)
        codes, at, vectors = codes[order], at[order], vectors[order]
        items, last = [], None
        for i in order:
            key = rows[i]["key"]
            item = key.split("@")[0]
            if item != last:
                items.append({"key": item, "src": rows[i]["src"], "pics": []})
                last = item
            items[-1]["pics"].append(rows[i].get("pic"))
        for item in items:
            if not any(item["pics"]):
                del item["pics"]
        self.dim, self.updated_at = dim, manifest.get("updated_at", 0)
        self.segments = [Segment(np, "legacy", codes, at, vectors, items=items)]

    # reading

    def __len__(self):
        return sum(seg.live_rows for seg in self.segments)

    def _table(self):
        """The live items as sorted arrays (code, segment number, group), built when first asked for: about 20
        bytes an item, so millions of items fit where their items.jsonl lines as dicts wouldn't."""
        np = self.np
        if getattr(self, "_live", None) is None:
            codes, segs, groups = [np.zeros(0, np.int64)], [np.zeros(0, np.int32)], [np.zeros(0, np.int64)]
            for n, seg in enumerate(self.segments):
                g = np.flatnonzero(seg.alive)
                codes.append(seg.gcodes[g])
                segs.append(np.full(len(g), n, np.int32))
                groups.append(g)
            codes, segs, groups = np.concatenate(codes), np.concatenate(segs), np.concatenate(groups)
            order = np.argsort(codes, kind="stable")
            self._live = (codes[order], segs[order], groups[order])
        return self._live

    def lookup(self, items):
        """[(src hash, pictures) or None] of `items` ("<kind>:<id>"), None for one not stored."""
        np = self.np
        codes, segs, groups = self._table()
        wanted = np.array([item_code(item) for item in items], np.int64)
        at = np.minimum(np.searchsorted(codes, wanted), max(len(codes) - 1, 0))
        out = []
        for n, code in enumerate(wanted):
            if not len(codes) or codes[at[n]] != code:
                out.append(None)
                continue
            seg, g = self.segments[int(segs[at[n]])], int(groups[at[n]])
            out.append((int(seg.src_hashes()[g]), int(seg.ends[g] - seg.starts[g])))
        return out

    def entries(self, items):
        """{item: (segment, group, {key, src, pics?})} of those of `items` that are stored."""
        codes, segs, groups = self._table()
        np = self.np
        wanted = sorted({item_code(item) for item in items})
        at = np.searchsorted(codes, np.array(wanted, np.int64))
        out = {}
        for code, i in zip(wanted, at):
            if i < len(codes) and codes[i] == code:
                seg, g = self.segments[int(segs[i])], int(groups[i])
                entry = seg.entry(g)
                out[entry["key"]] = (seg, g, entry)
        return out

    def has(self, item):
        codes = self._table()[0]
        code = item_code(item)
        i = int(self.np.searchsorted(codes, code))
        return i < len(codes) and int(codes[i]) == code

    def codes(self):
        """The codes (kind << ID_BITS | id) of every stored item, sorted."""
        return self._table()[0]

    def stamp(self):
        """Changes whenever an update stores or forgets an item: for what was learned from the index."""
        return json.dumps([self.next, [(s.name, s.deleted) for s in self.segments]])

    def scan(self, kinds):
        """Yields (codes, at, vectors) for the frames of the live items of `kinds`, a chunk of the index at a time."""
        np = self.np
        wanted = np.array([KIND[k] for k in kinds], np.int64)
        for seg in self.segments:
            for g0, g1 in seg.chunks():
                ok = seg.alive[g0:g1] & np.isin(seg.gcodes[g0:g1] >> ID_BITS, wanted)
                if not ok.any():
                    continue
                a, b = int(seg.starts[g0]), int(seg.ends[g1 - 1])
                rows = np.repeat(ok, (seg.ends - seg.starts)[g0:g1])
                yield seg.codes[a:b][rows], seg.at[a:b][rows], seg.floats(a, b)[rows]

    def keys(self):
        """Every stored key, as "<kind>:<id>@<seconds>" or "<kind>:<id>"."""
        for seg in self.segments:
            for g in self.np.flatnonzero(seg.alive):
                kind, item_id = item_of(seg.gcodes[g])
                for row in range(seg.starts[g], seg.ends[g]):
                    at = float(seg.at[row])
                    yield f"{kind}:{item_id}" if math.isnan(at) else f"{kind}:{item_id}@{at}"

    def counts(self):
        np = self.np
        total = np.zeros(len(TYPES), np.int64)
        for seg in self.segments:
            total += np.bincount(seg.gcodes[seg.alive] >> ID_BITS, minlength=len(TYPES))[:len(TYPES)]
        return {t: int(n) for t, n in zip(TYPES, total)}

    def _find(self, code):
        for seg in self.segments:
            hit = self.np.flatnonzero((seg.gcodes == code) & seg.alive)
            if len(hit):
                return seg, int(hit[0])
        return None, None

    def vector_of(self, kind, item_id, at=None):
        """The stored vector of an item: of one with several frames, the frame nearest `at`, or their average."""
        np = self.np
        if kind not in KIND or not str(item_id).isdigit():
            return None
        seg, g = self._find(code_of(kind, item_id))
        if seg is None:
            return None
        a, b = int(seg.starts[g]), int(seg.ends[g])
        vectors = seg.floats(a, b)
        if b - a == 1:
            return vectors[0]
        if at is None:
            mean = vectors.mean(axis=0)
            return mean / (np.linalg.norm(mean) or 1.0)
        return vectors[int(np.argmin(np.abs(np.nan_to_num(seg.at[a:b]) - at)))]

    def frames(self, kind, item_id):
        """(seconds, unit vectors) of a video's frames, in order of time; empty for one not stored."""
        np = self.np
        seg, g = self._find(code_of(kind, item_id)) if kind in KIND and str(item_id).isdigit() else (None, None)
        if seg is None:
            return np.zeros(0), np.zeros((0, self.dim), np.float32)
        a, b = int(seg.starts[g]), int(seg.ends[g])
        order = np.argsort(seg.at[a:b], kind="stable")
        return seg.at[a:b][order], seg.floats(a, b)[order]

    def item_vectors(self, kind=None, items=None):
        """([(kind, id)], unit vectors) of the stored items, each the average of its frames: all of them, those of
        one kind, or those in `items` ([(kind, id)])."""
        np = self.np
        wanted = None if items is None else np.array(
            [code_of(k, i) for k, i in items if k in KIND and str(i).isdigit()], np.int64)
        found, out = [], []
        for seg in self.segments:
            sel = seg.alive.copy()
            if kind is not None:
                sel &= (seg.gcodes >> ID_BITS) == KIND[kind]
            if wanted is not None:
                sel &= np.isin(seg.gcodes, wanted)
            if not sel.any():
                continue
            found.extend(item_of(c) for c in seg.gcodes[sel])
            out.append(np.asarray(seg.means()[sel], np.float32))
        return found, (np.concatenate(out) if out else np.zeros((0, self.dim), np.float32))

    def rank(self, query, types=TYPES, limit=500, exclude=(), average=False):
        """Items best matching the unit vector `query`: [{type, id, score, at?}], best first, leaving out the
        (type, id) pairs in `exclude`. A scene counts once, with its best frame (`at` says where it is), or with
        `average` by the average of its frames (`at` is still the best one)."""
        query = self.np.asarray(query, self.np.float32)
        return self.rank_by(lambda vectors: vectors @ query, types, limit, exclude, average=average)

    def count(self, types=TYPES, exclude=()):
        """How many items rank and rank_by can return for these types and `exclude`: the `total` paging uses."""
        np = self.np
        kinds = np.array([KIND[t] for t in types if t in KIND], np.int64)
        left_out = np.array([code_of(k, i) for k, i in exclude if k in KIND and str(i).isdigit()], np.int64)
        total = 0
        for seg in self.segments:
            ok = seg.alive & np.isin(seg.gcodes >> ID_BITS, kinds)
            if len(left_out):
                ok &= ~np.isin(seg.gcodes, left_out)
            total += int(ok.sum())
        return total

    def rank_by(self, score, types=TYPES, limit=500, exclude=(), every=False, average=False):
        """Like rank, with score(float32 vectors) giving a score per vector. With `every`, an item counts with its
        lowest-scoring frame, so it ranks high only when every frame of it does (`at` is still its best). With
        `average`, it counts with the score of its average frame (unit length, as Segment.means stores it)."""
        np = self.np
        kinds = np.array([KIND[t] for t in types if t in KIND], np.int64)
        left_out = np.array([code_of(k, i) for k, i in exclude if k in KIND and str(i).isdigit()], np.int64)
        best = []  # (score, segment, group)
        for seg in self.segments:
            ok = seg.alive & np.isin(seg.gcodes >> ID_BITS, kinds)
            if len(left_out):
                ok &= ~np.isin(seg.gcodes, left_out)
            if not ok.any():
                continue
            if average:
                top = np.full(len(ok), -np.inf, np.float32)
                top[ok] = score(np.asarray(seg.means()[ok], np.float32))
            else:
                top = seg.group_worst(score, ok) if every else seg.group_best(score, ok)
            groups = np.flatnonzero(ok)
            if len(groups) > limit:
                groups = groups[np.argpartition(-top[groups], limit - 1)[:limit]]
            best.extend((float(top[g]), seg, int(g)) for g in groups)
        best.sort(key=lambda b: -b[0])
        return [{**seg.best_frame(g, score), "score": round(value, 4)} for value, seg, g in best[:limit]]

    def rank_average(self, query, bias=0.0, types=TYPES, limit=500):
        """Like rank, scoring each item by its average frame instead of its best: sigmoid(average @ query + bias),
        how a learned tag query (learned.py) scores. The average isn't made unit length, so it costs no more than
        rank (offline that ranked as well as a unit one, average precision 0.500 against 0.504). `at` is still
        the best-matching frame."""
        np = self.np
        query = np.asarray(query, np.float32)
        kinds = np.array([KIND[t] for t in types if t in KIND], np.int64)
        best = []
        for seg in self.segments:
            ok = seg.alive & np.isin(seg.gcodes >> ID_BITS, kinds)
            if not ok.any():
                continue
            groups = np.flatnonzero(ok)
            top = seg.group_mean(lambda vectors: vectors @ query, ok)[groups]
            if len(groups) > limit:
                keep = np.argpartition(-top, limit - 1)[:limit]
                groups, top = groups[keep], top[keep]
            best.extend((float(t), seg, int(g)) for t, g in zip(top, groups))
        best.sort(key=lambda b: -b[0])
        return [{**seg.best_frame(g, lambda vectors: vectors @ query), "score": round(1 / (1 + math.exp(-(t + bias))), 4)}
                for t, seg, g in best[:limit]]

    # updating

    def sources(self):
        """{item: src} of every stored item, for an incremental update."""
        out = {}
        for seg in self.segments:
            items = seg.items()
            for g in self.np.flatnonzero(seg.alive):
                out[items[g]["key"]] = items[g]["src"]
        return out

    def pictures(self, items=None):
        """{picture: vector} of the stored pictures that name what they are (a frame's pic, a single picture's
        src), of all items or those in `items`. Vectors are read when asked for, and stay readable after updates.
        With `items`, only their lines are read."""
        where = {}
        if items is not None:
            for seg, g, _ in self.entries(items).values():
                where.update((picture, (seg, row)) for picture, row in seg.group_pictures(g))
            return Pictures(where)
        for seg in self.segments:
            for g in self.np.flatnonzero(seg.alive):
                where.update((picture, (seg, row)) for picture, row in seg.group_pictures(g))
        return Pictures(where)

    def hide(self, items):
        """Leaves the items in `items` ("kind:id") out of every answer of this open index, without writing anything:
        for deletions the next update hasn't dropped yet."""
        np = self.np
        codes = np.array([item_code(item) for item in items], np.int64)
        if not len(codes):
            return
        for seg in self.segments:
            hit = seg.alive & np.isin(seg.gcodes, codes)
            if hit.any():
                seg.alive = seg.alive & ~hit
                seg.live_rows = int((seg.ends - seg.starts)[seg.alive].sum())
        self._live = None

    def update(self, items, drop=()):
        """Stores `items` ([(item, src, [(key, vector, pic or None)])], replacing what was stored for them) and
        forgets the items in `drop`. Writes a segment for the new rows; nothing already stored is rewritten except
        when segments are merged or compacted."""
        np = self.np
        items = [entry for entry in items if entry[2]]
        kill = np.array(sorted({item_code(item) for item in drop} | {item_code(entry[0]) for entry in items}),
                        np.int64)
        os.makedirs(self.dir, exist_ok=True)
        if len(kill):
            for seg in self.segments:
                hit = seg.gcodes[seg.alive & np.isin(seg.gcodes, kill)]
                if len(hit) and seg.name != "legacy":
                    seg.deleted += 1
                    dead = np.union1d(seg.dead_codes, hit)
                    np.save(os.path.join(self.dir, f"{seg.name}.del{seg.deleted}.npy"), dead)
                    seg.dead_codes = dead
                elif len(hit):  # legacy: rewritten below anyway
                    seg.dead_codes = np.union1d(seg.dead_codes, hit)
                if len(hit):
                    seg.alive = ~np.isin(seg.gcodes, seg.dead_codes)
                    seg.live_rows = int((seg.ends - seg.starts)[seg.alive].sum())
        if items:
            self.segments.append(self._write_new(items))
        self._tidy()
        self._write_manifest()
        self._live = None

    def save(self, rows):
        """Replaces the whole index. rows: [(key, src, unit vector)] or [(key, src, unit vector, pic or None)]."""
        grouped = {}
        for r in rows:
            item = r[0].split("@")[0]
            grouped.setdefault(item, (r[1], []))[1].append((r[0], r[2], r[3] if len(r) > 3 else None))
        self.segments = []
        self.update([(item, src, frames) for item, (src, frames) in grouped.items()])

    def remap(self, mapping):
        """Re-keys the index for another Stash: `mapping` {old item key: (new item key, new src)}; the items not in it
        are dropped. Vectors are copied as they are, a chunk at a time, into one segment; the new src is stored so
        the next update sees the item unchanged."""
        wanted = {item_code(old): new for old, new in mapping.items()}
        parts = (part for seg in self.segments for g0, g1 in seg.chunks()
                 for part in [self._remapped_chunk(seg, g0, g1, wanted)] if part is not None)
        os.makedirs(self.dir, exist_ok=True)
        merged = self._write(self._name(), parts) if self.segments else None
        self.segments = [merged] if merged is not None and merged.rows else []
        self._write_manifest()
        self._live = None

    def _remapped_chunk(self, seg, g0, g1, wanted):
        """Groups g0 to g1 of `seg` re-keyed by `wanted` {old item code: (new key, new src)} as a part for _write;
        None when none of them is kept."""
        np = self.np
        new = [wanted.get(int(code)) if alive else None for code, alive in zip(seg.gcodes[g0:g1], seg.alive[g0:g1])]
        kept = np.array([n is not None for n in new], bool)
        if not kept.any():
            return None
        a, b = int(seg.starts[g0]), int(seg.ends[g1 - 1])
        lengths = seg.ends[g0:g1] - seg.starts[g0:g1]
        rows = np.repeat(kept, lengths)
        lines = [{**json.loads(line), "key": n[0], "src": n[1]}
                 for line, n in zip(seg.raw_lines(g0, g1), new) if n is not None]
        codes = np.repeat(np.array([item_code(n[0]) for n in new if n is not None], np.int64), lengths[kept])
        return codes, seg.at[a:b][rows], np.asarray(seg.vectors[a:b])[rows], lines

    def _name(self):
        self.next += 1
        return f"s{self.next:06d}"

    def _write_new(self, items):
        """A segment of freshly read items."""
        np = self.np
        codes, at, lines, vectors = [], [], [], []
        for item, src, frames in items:
            code = item_code(item)
            pics = []
            for key, vector, pic in frames:
                seconds = parse_key(key)[2]
                codes.append(code)
                at.append(np.nan if seconds is None else seconds)
                vectors.append(np.asarray(vector, np.float32))
                pics.append(pic if pic != src else None)
            lines.append({"key": item, "src": src, **({"pics": pics} if any(pics) else {})})
        vectors = np.stack(vectors)
        if self.dim and vectors.shape[1] != self.dim:
            raise RuntimeError(f"search index: vectors of {vectors.shape[1]} numbers in an index of {self.dim}")
        self.dim = int(vectors.shape[1])
        return self._write(self._name(), [(np.array(codes, np.int64), np.array(at, np.float64),
                                           vectors.astype("<f2"), lines)])

    def _write(self, name, parts):
        """Writes a segment from parts [(codes, at, float16 vectors, item lines)] and returns it. A line is an
        item's dict, or its items.jsonl text when copied from another segment."""
        np = self.np
        path = os.path.join(self.dir, name)
        for part in (MEANS, LINES, SRC):
            with contextlib.suppress(FileNotFoundError):  # names restart after the index is dropped
                os.remove(f"{path}.{part}")
        codes, at, starts, hashes, offset = [], [], [], [], 0
        with open(f"{path}.{VECTORS}", "wb") as vf, open(path + ".items.jsonl", "wb") as jf:
            for part_codes, part_at, part_vectors, lines in parts:
                codes.append(part_codes)
                at.append(part_at)
                vf.write(np.ascontiguousarray(part_vectors, "<f2").tobytes())
                for line in lines:
                    item = json.loads(line) if isinstance(line, str) else line
                    data = ((line if isinstance(line, str) else json.dumps(line)) + "\n").encode()
                    starts.append(offset)
                    hashes.append(src_hash(item["src"]))
                    jf.write(data)
                    offset += len(data)
        codes = np.concatenate(codes) if codes else np.zeros(0, np.int64)
        at = np.concatenate(at) if at else np.zeros(0, np.float64)
        np.save(path + ".codes.npy", codes)
        np.save(path + ".at.npy", at)
        np.save(f"{path}.{LINES}", np.array(starts + [offset], np.int64))
        np.save(f"{path}.{SRC}", np.array(hashes, np.uint64))
        return Segment.load(np, self.dir, {"name": name}, self.dim)

    def _rewrite(self, segments):
        """One segment holding the live rows of `segments`, read and written a chunk at a time."""
        np = self.np

        def parts():
            for seg in segments:
                for g0, g1 in seg.chunks():
                    alive = seg.alive[g0:g1]
                    if not alive.any():
                        continue
                    a, b = int(seg.starts[g0]), int(seg.ends[g1 - 1])
                    keep = np.repeat(alive, seg.ends[g0:g1] - seg.starts[g0:g1])
                    lines = seg.raw_lines(g0, g1)
                    yield (seg.codes[a:b][keep], seg.at[a:b][keep], np.asarray(seg.vectors[a:b])[keep],
                           [lines[g - g0] for g in range(g0, g1) if alive[g - g0]])
        return self._write(self._name(), parts())

    def _tidy(self):
        """Drops empty segments, rewrites mostly-dead and format-1 ones, and merges the newest MERGE segments once
        they add up to the one before them (so each row is rewritten about log4(rows) times in all)."""
        segs = [s for s in self.segments if s.live_rows]
        segs = [self._rewrite([s]) if s.name == "legacy" or s.live_rows < (1 - DEAD_SHARE) * s.rows else s
                for s in segs]
        while len(segs) >= MERGE and sum(s.live_rows for s in segs[1 - MERGE:]) >= segs[-MERGE].live_rows:
            segs[-MERGE:] = [self._rewrite(segs[-MERGE:])]
        self.segments = segs

    def _write_manifest(self):
        self.updated_at = time.time()
        manifest = {"format": FORMAT, "model": self.model, "dim": self.dim, "next": self.next,
                    "rows": len(self), "updated_at": self.updated_at,
                    "segments": [{"name": s.name, "rows": s.rows, "deleted": s.deleted} for s in self.segments]}
        with open(os.path.join(self.dir, "manifest.json.part"), "w") as f:
            json.dump(manifest, f)
        os.replace(os.path.join(self.dir, "manifest.json.part"), os.path.join(self.dir, "manifest.json"))
        # the manifest is in place: files it doesn't name are left-overs (a call reading them keeps its copy
        # open on Linux and macOS; on Windows the file stays until a later update)
        live = {f"{s.name}.{part}" for s in self.segments for part in SEGMENT_PARTS}
        live |= {f"{s.name}.del{s.deleted}.npy" for s in self.segments if s.deleted}
        live |= {f"{s.name}.{part}" for s in self.segments for part in (MEANS, LINES, SRC)}
        for name in os.listdir(self.dir):
            if (SEGMENT_FILE.match(name) or name in LEGACY_FILES) and name not in live:
                try:
                    os.remove(os.path.join(self.dir, name))
                except OSError:
                    pass
