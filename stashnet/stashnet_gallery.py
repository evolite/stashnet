"""The performer gallery: the faces learned from your library (gallery/), the pictures they are read from (profile
pictures, drop folders), which items each performer's faces are learned from next, and the people database built
from them.
"""

import functools
import hashlib
import heapq
import json
import os
import time

import filelock
import people
import search
import stashnet_text as text

import stashnet_core as core


def local_profile_pictures(performers):
    """Source: each performer's Stash profile picture. Yields (key, performer id, name, image url)."""
    for p in performers:
        path = p.get("image_path") or ""
        if path and "default=true" not in path:
            yield f"local:{p['id']}", p["id"], p["name"], path


FACES_DIR = "faces"
FOLDER_PREFIX = "folder:"
PHOTO_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp"}


def folder_pictures(root, performers):
    """Source: photos people drop in <data>/faces/<person>/. A folder named after one of your performers (name or
    alias) adds to their faces; any other name is a new person, id "folder:<name>". The url carries the file's
    size and mtime, so a changed photo is read again."""
    base = os.path.join(root, FACES_DIR)
    if not os.path.isdir(base):
        return
    person_of = folder_people(performers)
    for folder in sorted(os.listdir(base)):
        path = os.path.join(base, folder)
        if not os.path.isdir(path) or folder.startswith("."):
            continue
        person = person_of(folder)
        if person is None:
            continue
        pid, name = person
        for photo, file, st in folder_photos(path):
            yield f"{FOLDER_PREFIX}{folder}/{photo}", pid, name, f"file:{file}#{st.st_size}-{st.st_mtime_ns}"


def folder_people(performers):
    """folder name -> (performer id, name): the performer named so (name first, then alias), a new folder person
    when nobody is, or None (with a warning) when the name fits more than one performer."""
    by_name, exact = {}, {}
    for p in performers:
        exact.setdefault(people.norm_name(p["name"]), set()).add(p["id"])
        for name in {p["name"], *(p.get("alias_list") or [])}:
            by_name.setdefault(people.norm_name(name), set()).add(p["id"])
    names = {p["id"]: p["name"] for p in performers}

    def person_of(folder):
        key = people.norm_name(folder)
        ids = exact.get(key) or by_name.get(key) or set()
        if len(ids) > 1:
            core.log("w", f"faces/{folder}: matches {len(ids)} performers; rename the folder to tell them apart")
            return None
        if not ids:
            return FOLDER_PREFIX + folder, folder
        pid = next(iter(ids))
        return pid, names[pid]
    return person_of


def folder_photos(path):
    """(name, path, stat) of the photos in one drop folder, by name."""
    for photo in sorted(os.listdir(path)):
        file = os.path.join(path, photo)
        if os.path.splitext(photo)[1].lower() in PHOTO_EXTENSIONS and os.path.isfile(file):
            yield photo, file, os.stat(file)


def is_folder_person(pid):
    return str(pid).startswith(FOLDER_PREFIX)


# A performer a restored backup knew that this Stash doesn't have keeps their faces under a dormant id: their first
# Stash ID ("dormant:<endpoint>|<stash id>"), else their name ("dormant:name|<name>|<disambiguation>"). The people
# database leaves them out; revive() gives them to the performer once one with that Stash ID or unique name is added.
DORMANT_PREFIX = "dormant:"


def is_dormant(pid):
    return str(pid).startswith(DORMANT_PREFIX)


def dormant_id(performer):
    ids = sorted((s["endpoint"], s["stash_id"]) for s in performer.get("stash_ids") or [])
    if ids:
        return f"{DORMANT_PREFIX}{ids[0][0]}|{ids[0][1]}"
    return f"{DORMANT_PREFIX}name|{performer['name']}|{performer.get('disambiguation') or ''}"


def dormant_performer(pid):
    """The {name, disambiguation, stash_ids} a dormant id stands for."""
    rest = str(pid)[len(DORMANT_PREFIX):]
    if rest.startswith("name|"):
        _, name, disambiguation = rest.split("|", 2)
        return {"name": name, "disambiguation": disambiguation, "stash_ids": []}
    endpoint, stash_id = rest.rsplit("|", 1)
    return {"name": None, "disambiguation": "", "stash_ids": [{"endpoint": endpoint, "stash_id": stash_id}]}


def performer_finder(performers):
    """find({name, disambiguation, stash_ids}) -> the id of the one of `performers` with one of those Stash IDs,
    else the only one with that name and disambiguation; None when there's none (or the name isn't unique)."""
    by_stash_id = {(s["endpoint"], s["stash_id"]): p["id"] for p in performers for s in p.get("stash_ids") or []}
    named = {}
    for p in performers:
        named.setdefault((p["name"], p.get("disambiguation") or ""), []).append(p["id"])

    def find(performer):
        for s in performer.get("stash_ids") or []:
            if (s["endpoint"], s["stash_id"]) in by_stash_id:
                return by_stash_id[(s["endpoint"], s["stash_id"])]
        same = named.get((performer.get("name"), performer.get("disambiguation") or "")) or []
        return same[0] if len(same) == 1 else None
    return find


def revive(rows, mined, performers):
    """Gives dormant faces to their performer once Stash has them (performer_finder). rows: [(row, embedding)].
    Returns (rows, mined, the ids of the performers who got faces back)."""
    find = performer_finder(performers)
    names = {p["id"]: p["name"] for p in performers}
    moved = {}
    for pid in {row["id"] for row, _ in rows if is_dormant(row["id"])} | {pid for pid in mined if is_dormant(pid)}:
        found = find(dormant_performer(pid))
        if found is not None:
            moved[pid] = found
    if not moved:
        return rows, mined, set()
    rows = [({**row, "id": moved[row["id"]], "name": names[moved[row["id"]]]} if row["id"] in moved else row, emb)
            for row, emb in rows]
    mined = dict(mined)
    for old, new in moved.items():
        mined[new] = list(dict.fromkeys([*mined.get(new, []), *mined.pop(old, [])]))
    return rows, mined, set(moved.values())


def remap(gallery, items, performers, dormant, profiles):
    """Re-keys `gallery` for another Stash and saves it: `items` {old item: new item}, `performers` {old id: new id},
    `dormant` {old id: dormant id} of the performers this Stash doesn't have, `profiles` {old id: new profile
    picture url} of the pictures that are the same. A face from an item this Stash doesn't have stays, keyed by
    search.gone_item; a profile picture that changed keeps its old url, so the next update reads it again."""
    def person(pid):
        return performers.get(pid) or dormant.get(pid) or pid

    rows, faces = [], iter(gallery.vectors)
    for row in gallery.rows:
        emb = next(faces) if row["face"] else None
        old = str(row["id"])
        pid = person(old)
        if is_dormant(pid) and emb is None:
            continue
        rows.append((remapped_row(dict(row, id=pid), old, items, profiles), emb))
    mined = {person(pid): [items[key] for key in keys if key in items] for pid, keys in gallery.mined.items()
             if pid in performers or pid in dormant or is_folder_person(pid)}
    gallery.save(rows, mined)


def remapped_row(row, old, items, profiles):
    """A gallery row whose performer is now row["id"] (`old` before), re-keyed for remap."""
    pid = row["id"]
    if is_dormant(pid) and row["source"] in ("profile", "folder"):
        row.update(key=f"{pid}#{row['key']}", url="", source="mined")
    if row["source"] == "profile":
        row.update(key=f"local:{pid}", url=profiles.get(old, row["url"]))
    elif row["source"] == "mined" and row["url"]:
        item = items.get(row["url"]) or search.gone_item(row["url"])
        picture = row["key"].rsplit("#", 1)[-1].split(":", 1)[0]
        row.update(key=f"{item}#{picture}:{pid}", url=item)
    return row


class Gallery:
    """<data>/gallery/: your faces, in the performer index format (manifest.json, centroids.jsonl with one line
    per performer id, vectors.f16 grouped by performer), plus what an update needs to be incremental:
    entries.jsonl, one line per picture read ({key, id, name, url, source, face}, faces in vectors.f16 order), and
    mined.json ({performer id: [item keys already examined]})."""

    def __init__(self, conn):
        self.root = core.data_dir(conn)
        self.dir = os.path.join(self.root, "gallery")
        self.rows, self.vectors, self.mined, self.rules, self.updated_at = [], core.np.zeros((0, 0), core.np.float32), {}, 0, 0
        manifest = people.read_json(os.path.join(self.dir, core.MANIFEST), {})
        if manifest.get("format") == 1 and manifest.get("model") == core.MODEL:
            with open(os.path.join(self.dir, "entries.jsonl")) as f:
                self.rows = [json.loads(line) for line in f if line.strip()]
            faces, dim = manifest["faces"], manifest["dim"]
            self.vectors = core.np.fromfile(os.path.join(self.dir, "vectors.f16"), "<f2",
                                       count=faces * dim).reshape(faces, dim).astype(core.np.float32)
            self.rules, self.updated_at = manifest.get("rules", 1), manifest.get("updated_at", 0)
            if self.rules == core.RULES:
                self.mined = people.read_json(os.path.join(self.dir, "mined.json"), {})

    def embeddings(self):
        faces = iter(self.vectors)
        for row in self.rows:
            if row["face"]:
                yield row, next(faces)

    def save(self, rows, mined):
        """rows: [(row, embedding or None)]. Faces are stored grouped by performer, as the format needs."""
        rows = sorted(rows, key=lambda r: (r[1] is None, str(r[0]["id"])))
        with_face = [(row, emb) for row, emb in rows if emb is not None]
        vectors = core.np.asarray([emb for _, emb in with_face], core.np.float32) if with_face else core.np.zeros((0, 0), core.np.float32)
        performers = []
        for i, (row, _) in enumerate(with_face):
            if not performers or performers[-1]["id"] != row["id"]:
                performers.append({"id": row["id"], "name": row["name"], "offset": i, "count": 0})
            performers[-1]["count"] += 1
        entries = [{**row, "face": emb is not None} for row, emb in rows]
        files = (("vectors.f16", vectors.astype("<f2").tobytes()),
                 ("centroids.jsonl", "".join(json.dumps(p) + "\n" for p in performers).encode()),
                 ("entries.jsonl", "".join(json.dumps(e) + "\n" for e in entries).encode()),
                 ("mined.json", json.dumps(mined).encode()))
        digest = hashlib.blake2b(b"".join(hashlib.blake2b(data).digest() for _, data in files)).hexdigest()
        before = people.read_json(os.path.join(self.dir, core.MANIFEST), {})
        if before.get("digest") == digest and before.get("rules") == core.RULES and before.get("model") == core.MODEL:
            # unchanged: not written, so updated_at stays and the people database needn't be built again
            self.rows, self.vectors, self.mined = entries, vectors, mined
            return
        manifest = {"format": 1, "model": core.MODEL, "dim": int(vectors.shape[1]) if len(vectors) else 0,
                    "site": "local", "performers": len(performers), "faces": len(with_face),
                    "updated_at": time.time(), "rules": core.RULES, "digest": digest}
        os.makedirs(self.dir, exist_ok=True)
        for name, data in (*files, (core.MANIFEST, json.dumps(manifest).encode())):  # manifest last
            with open(os.path.join(self.dir, name + core.PART), "wb") as f:
                f.write(data)
            os.replace(os.path.join(self.dir, name + core.PART), os.path.join(self.dir, name))
        # keep this object in step with the files: the people database is built from them right after an update
        self.rows, self.vectors, self.mined = entries, vectors, mined
        self.rules, self.updated_at = core.RULES, manifest["updated_at"]


def stable_order(pid, key):
    return hashlib.sha1(f"{pid}:{key}".encode(), usedforsecurity=False).hexdigest()


def pick_items(items, refs, mined, names, mode="all"):
    """Per performer, the next items to examine (solo first), within the per-performer caps. `items` is read once, as
    it comes (Stash.tagged_items pages through the library): each performer keeps only their best candidates so far
    (Picker), so a library of millions takes the memory of performers × caps."""
    pickers = {}
    for item in items:
        for pid in item[1]:
            if pid not in names:
                continue
            if pid not in pickers:
                pickers[pid] = Picker(pid, refs, set(mined.get(pid, [])), mode)
            pickers[pid].add(item)
    picked = {}
    for pid, picker in pickers.items():
        for key, performer_ids, frames in picker.chosen():
            picked.setdefault(key, (performer_ids, frames, set()))[2].add(pid)
    return picked


class Picker:
    """One performer's next items, picked as the items come: keeps their's best scene and image candidates (by `order`), as many
    as the caps let through, which are the ones sorting every candidate would pick."""

    def __init__(self, pid, refs, seen, mode):
        # an item read from what Stash generated counts as seen, except for "all", which reads the files
        self.seen = ({k for k in seen if not k.endswith(core.PREVIEW_MARK)} if mode == "all"
                     else {k.removesuffix(core.PREVIEW_MARK) for k in seen})
        self.pid, self.mode, self.profiled = pid, mode, bool(refs.get(pid))
        if len(refs.get(pid, [])) >= core.MAX_PER_PERFORMER or (mode == "one" and self.seen):
            self.caps = {core.SCENE_KEY: 0, core.IMAGE_KEY: 0}
        elif mode == "one":
            self.caps = {core.SCENE_KEY: 1, core.IMAGE_KEY: 1}
        else:
            self.caps = {core.SCENE_KEY: core.MINE_SCENES - sum(k.startswith(core.SCENE_KEY) for k in self.seen),
                         core.IMAGE_KEY: core.MINE_IMAGES - sum(k.startswith(core.IMAGE_KEY) for k in self.seen)}
        self.best = {core.SCENE_KEY: [], core.IMAGE_KEY: []}  # heaps of (-order, n, candidate): the worst kept on top
        self.n = 0

    def order(self, candidate):
        return (len(candidate[1]) != 1, self.mode == "one" and not candidate[0].startswith(core.SCENE_KEY),
                stable_order(self.pid, candidate[0]))

    def add(self, candidate):
        kind = next((k for k in (core.SCENE_KEY, core.IMAGE_KEY) if candidate[0].startswith(k)), None)
        if kind is None or self.caps[kind] <= 0 or candidate[0] in self.seen or not (self.profiled or len(candidate[1]) == 1):
            return
        heap, key = self.best[kind], tuple(Inverted(part) for part in self.order(candidate))
        self.n += 1
        if len(heap) < self.caps[kind]:
            heapq.heappush(heap, (key, self.n, candidate))
        elif key > heap[0][0]:
            heapq.heapreplace(heap, (key, self.n, candidate))

    def chosen(self):
        candidates = sorted((c for heap in self.best.values() for _, _, c in heap), key=self.order)
        if self.mode == "one":
            candidates = candidates[:1]
        return within_caps(candidates, max(self.caps[core.SCENE_KEY], 0), max(self.caps[core.IMAGE_KEY], 0))


@functools.total_ordering
class Inverted:
    """A value that sorts the other way round: Picker's heaps keep their worst candidate on top."""
    __slots__ = ("value",)

    def __init__(self, value):
        self.value = value

    def __eq__(self, other):
        return self.value == other.value

    def __lt__(self, other):
        return other.value < self.value


def within_caps(candidates, scenes_left, images_left):
    """The candidates, in order, up to `scenes_left` scenes and `images_left` images."""
    chosen = []
    for candidate in candidates:
        if candidate[0].startswith(core.SCENE_KEY) and scenes_left > 0:
            scenes_left -= 1
        elif candidate[0].startswith(core.IMAGE_KEY) and images_left > 0:
            images_left -= 1
        else:
            continue
        chosen.append(candidate)
    return chosen


def build_index(gallery, performers, reuse=False, if_stale=False, busy=None):
    """Builds the people database; with `reuse`, not when it was built from the same gallery, performers and
    performer indexes (6 of the 9 s of a face update with nothing new, on 59k people); with `if_stale`, not when
    it is up to date. One process builds at a time: requests that find the index stale together would otherwise
    write over each other's files, and one waiting for another's build uses it. Returns its manifest; with `busy`,
    returns `busy` at once instead of waiting while another process builds."""
    sites = [(os.path.basename(path), manifest) for path, manifest in people.site_dirs(gallery.root, core.MODEL)]
    mine = sorted(([p["id"], p["name"], p.get("disambiguation"), p.get("gender"), sorted(p.get("alias_list") or []),
                    sorted((s["endpoint"], s["stash_id"]) for s in p.get("stash_ids") or [])] for p in performers),
                  key=lambda p: str(p[0]))
    stamp = hashlib.blake2b(json.dumps([people.FORMAT, core.MODEL, core.MATCH_THRESHOLD, gallery.updated_at, sites, mine],
                                       sort_keys=True, default=str).encode(), digest_size=16).hexdigest()
    os.makedirs(gallery.root, exist_ok=True)
    with open(os.path.join(gallery.root, "index.lock"), "a+") as lock:
        try:
            filelock.lock(lock, blocking=busy is None)
        except OSError:
            return busy
        if reuse or if_stale:
            manifest, stale = people.index_state(gallery.root, core.MODEL, gallery.updated_at)
            if manifest and not stale and (if_stale or manifest.get("stamp") == stamp):
                return manifest
        manifest = people.build(core.np, gallery.root, core.MODEL, core.MATCH_THRESHOLD, performers, stamp=stamp)
        try:  # here, under the lock, not in the first text or studio call after it; that call builds it if this fails
            names(gallery.root)
        except Exception as e:
            core.log("w", f"people index: its name lookup wasn't built: {e}")
        return manifest


def names(root):
    """The people index's names (people.name_lookup) as text and studio match them; built once per index."""
    return people.name_lookup(root, text.normalise, text.HALF, text.FUZZY_KEY - 1)


def load_index(stash, gallery):
    """The people index, rebuilt first when it's missing or stale; None when it holds nobody. While another process
    rebuilds it (an auto-update, after a performer was edited), the one there is used: suggestions wait for nothing,
    and a performer added a moment ago is suggested once that build ends."""
    for attempt in range(2):
        manifest, stale = people.index_state(gallery.root, core.MODEL, gallery.updated_at)
        if stale:
            old = people.read_json(os.path.join(gallery.root, "index", people.MANIFEST), None)
            usable = old if old and old.get("format") == people.FORMAT and old.get("model") == core.MODEL \
                and people.whole(gallery.root, old) else None
            manifest = build_index(gallery, stash.performers(), if_stale=True, busy=usable)
        if not manifest or not manifest.get("people"):
            return None
        try:
            return people.Index(core.np, gallery.root, manifest)
        except FileNotFoundError:  # a build replaced it after its manifest was read: read the new one
            if attempt:
                raise
    return None
