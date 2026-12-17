"""One index of people: your Stash performers (<data>/gallery/) plus everyone in the performer indexes
under <data>/external/. All of them are folders in the same format (README, "Database format").

Each person appears once. Joins:
  1. Stash IDs: your performer linked to an entry of a source (same endpoint and ID) is that entry.
  2. Name or alias (normalized) plus faces agreeing at the match threshold: an unlinked entry joins your performer,
     or entries of two sources join. A person never holds two IDs from the same source, nor from the same stash-box
     (a site's female, male and other databases are separate sources with one endpoint).
  3. Your performer without faces or a Stash ID link: the one entry of a source with their name or alias.

Index, in <data>/index/ (written files first, manifest last):
  people-<n>.jsonl  one line per person: {local_id, name, disambiguation, image_url, gender, ids: {site: stash_id},
                 endpoints: {site: graphql url}, faces}
  centroids-<n>.f16  each person's unit-length average face over all their faces, same order, little-endian
                 float16 (.f32: float32, from an older build); a new name for each build (manifest "centroids"),
                 since Windows can't replace a file that a reader has mapped
  people-<n>.lines.i8  little-endian int64 per person, plus one: where each line of the people file starts, so a match reads only its
                 people's lines (~18 MB for 59k people); an index without it is read whole. Both get new names each
                 build (manifest "people_file", "people_lines"), like the centroids; people.jsonl and
                 people.lines.i8 in an index from before
  local.json     {row: local performer id}, for excluding performers already on a post without parsing people.jsonl
  manifest.json  {format, model, dim, people, built_at, centroids, sources: {source: faces}, built_from:
                 {gallery: its updated_at, sites: {site: updated_at}}, stamp?}

"""

import functools
import hashlib
import importlib
import itertools
import json
import os
import re
import sqlite3
import struct
import subprocess
import sys
import sysconfig
import time
import unicodedata

import filelock

ALIASES_FILE = "aliases.json"
FORMAT = 2
LINES = "people.lines.i8"


def people_files(manifest):
    """(people file, its lines file) of a build: new names each build (manifest "people_file", "people_lines"), as
    Windows can't replace a file a reader has open; people.jsonl and people.lines.i8 in an index from before."""
    return manifest.get("people_file", "people.jsonl"), manifest.get("people_lines", LINES)


MANIFEST = "manifest.json"

def ensure_numpy(db_dir):
    """numpy for this Python and platform, pip-installed once into <data>/pylib/<python>-<platform>; None if that
    isn't possible (e.g. no internet). Separate folders keep a copy built for another image from being loaded."""
    try:
        return importlib.import_module("numpy")
    except ImportError:
        pass
    lib = os.path.join(db_dir, "pylib", f"{sys.implementation.cache_tag}-{sysconfig.get_platform()}")
    if lib not in sys.path:
        sys.path.insert(0, lib)
    for attempt in range(2):
        try:
            return importlib.import_module("numpy")
        except ImportError:
            if attempt:
                return None
        subprocess.run([sys.executable, "-m", "pip", "install", "--quiet", "--disable-pip-version-check",
                        "--break-system-packages", "--target", lib, "numpy"], capture_output=True, timeout=600)
        importlib.invalidate_caches()
    return None


def read_json(path, default):
    try:
        with open(path) as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


@functools.lru_cache(maxsize=None)
def norm_name(name):
    text = unicodedata.normalize("NFKD", name or "").encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", "", text)


def site_dirs(db_dir, model):
    root = os.path.join(db_dir, "external")
    if not os.path.isdir(root):
        return []
    out = []
    for name in sorted(os.listdir(root)):
        manifest = read_json(os.path.join(root, name, MANIFEST), {})
        if manifest.get("model") == model and manifest.get("performers"):
            out.append((os.path.join(root, name), manifest))
    return out


def _index_entries(db_dir, key_of):
    """{key: (byte offset of the person's people.jsonl line, or None for one not in it, person)}: each person's name
    and their aliases in every performer index they're in, as `key_of` makes them, from the built index. Entries
    without a usable face, so not in it, count by their aliases alone: one with a site's entry of the same key on
    another site is one person ({name: the alias, ids, endpoints}). A key two people share is left out. {} before a
    build."""
    manifest = read_json(os.path.join(db_dir, "index", MANIFEST), {})
    path, model = os.path.join(db_dir, "index", people_files(manifest)[0]), manifest.get("model")
    if not model or not os.path.exists(path):
        return {}
    aliases, endpoints = _site_aliases(db_dir, model)
    out, shared, indexed = {}, set(), set()
    for offset, person in _people_lines(path):
        indexed.update((person.get("ids") or {}).items())
        names = [person["name"]] + [n for entry in (person.get("ids") or {}).items() for n in aliases.get(entry, [])]
        for key in {key_of(n) for n in names} - {""}:
            if out.setdefault(key, (offset, person))[1] is not person:
                shared.add(key)
    faceless = _faceless(aliases, endpoints, indexed, out, key_of)
    for key, sites in faceless.items():
        if all(len(entries) == 1 for entries in sites.values()):
            out[key] = (None, {"name": next(iter(sites.values()))[0][1], "ids": {s: e[0][0] for s, e in sites.items()},
                               "endpoints": {s: endpoints[s] for s in sites}})
    for key in shared:
        del out[key]
    return out


NAMES_DB = "names.db"  # in index/: _index_entries() kept for lookups (name_lookup)


def _names_sources(db_dir):
    """[(path, mtime_ns, size)] of the files _index_entries() reads, or [] before a build."""
    index = os.path.join(db_dir, "index")
    manifest = read_json(os.path.join(index, MANIFEST), {})
    model = manifest.get("model")
    paths = [os.path.join(index, people_files(manifest)[0]), os.path.join(index, MANIFEST)]
    if not model or not os.path.exists(paths[0]):
        return []
    paths += sorted(os.path.join(folder, ALIASES_FILE) for folder, _ in site_dirs(db_dir, model))
    return [(p, st.st_mtime_ns, st.st_size) for p in paths if os.path.exists(p) for st in [os.stat(p)]]


class NameLookup:
    """The index's names (_index_entries) read from index/names.db, a key at a time: `key in lookup`, `lookup[key]` (the person) and
    near(key), the keys sharing its first or last `half` letters and a length one apart (as text.HandleTable), so
    text.find_handle() takes it. A few milliseconds a handle, however many people the indexes hold."""

    def __init__(self, conn, people_path):
        self.conn, self.people_path = conn, people_path

    def _row(self, key):
        return self.conn.execute("SELECT offset, person FROM names WHERE key = ?", (key,)).fetchone()

    def __contains__(self, key):
        return self._row(key) is not None

    def __getitem__(self, key):
        row = self._row(key)
        if row is None:
            raise KeyError(key)
        if row[1] is not None:
            return json.loads(row[1])
        with open(self.people_path, "rb") as f:
            f.seek(row[0])
            return json.loads(f.readline())

    def get(self, key, default=None):
        return self[key] if key in self else default

    def near(self, key):
        half = self.conn.execute("SELECT v FROM meta WHERE k = 'half'").fetchone()[0]
        rows = self.conn.execute("SELECT key FROM names WHERE head = ? OR tail = ?", (key[:int(half)], key[-int(half):]))
        return [k for (k,) in rows if abs(len(k) - len(key)) <= 1]

    def __bool__(self):
        return True


def name_lookup(db_dir, key_of, half, min_near):
    """The index's names (_index_entries) as a NameLookup, or {} before a build. index/names.db is built from it the first time and again
    whenever people.jsonl, the manifest or an aliases.json changes (about a second once, then milliseconds); keys of
    `min_near` or more letters get their first and last `half` letters for near(). Where it can't be written, it's
    built in memory."""
    sources = _names_sources(db_dir)
    if not sources:
        return {}
    path = os.path.join(db_dir, "index", NAMES_DB)
    people_path = sources[0][0]
    stamp = json.dumps([getattr(key_of, "__name__", ""), half, min_near, sources])
    found = _names_current(path, stamp, people_path)
    if found:
        return found
    try:
        lock = open(path + ".lock", "a+")
    except OSError:  # a folder it can't write to: built in memory below
        return _names_build(db_dir, key_of, half, min_near, path, stamp, people_path)
    with lock:  # calls that find it stale together build it once: the others wait and read it
        filelock.lock(lock)
        return _names_current(path, stamp, people_path) or _names_build(db_dir, key_of, half, min_near, path,
                                                                         stamp, people_path)


def _names_current(path, stamp, people_path):
    """names.db as a NameLookup when it was built from the files `stamp` names, else None."""
    if not os.path.exists(path):
        return None
    try:
        conn = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
        row = conn.execute("SELECT v FROM meta WHERE k = 'stamp'").fetchone()
        if row and row[0] == stamp:
            return NameLookup(conn, people_path)
        conn.close()
    except sqlite3.Error:
        pass
    return None


def _names_build(db_dir, key_of, half, min_near, path, stamp, people_path):
    """Builds names.db (name_lookup)."""
    entries = _index_entries(db_dir, key_of)
    if not entries:
        return {}
    tmp = f"{path}.{os.getpid()}.tmp"
    try:
        conn = sqlite3.connect(tmp)
    except sqlite3.Error:
        tmp, conn = None, sqlite3.connect(":memory:")
    conn.execute("CREATE TABLE meta (k TEXT PRIMARY KEY, v TEXT)")
    conn.execute("CREATE TABLE names (key TEXT PRIMARY KEY, head TEXT, tail TEXT, offset INTEGER, person TEXT)")
    conn.executemany("INSERT INTO names VALUES (?, ?, ?, ?, ?)",
                     ((k, k[:half] if len(k) >= min_near else None, k[-half:] if len(k) >= min_near else None,
                       offset, None if offset is not None else json.dumps(person))
                      for k, (offset, person) in entries.items()))
    conn.execute("CREATE INDEX names_head ON names (head)")
    conn.execute("CREATE INDEX names_tail ON names (tail)")
    conn.executemany("INSERT INTO meta VALUES (?, ?)", [("stamp", stamp), ("half", str(half))])
    conn.commit()
    if tmp is None:
        return NameLookup(conn, people_path)
    conn.close()
    try:
        os.replace(tmp, path)
    except OSError:
        os.remove(tmp)
        return {key: person for key, (_, person) in entries.items()}
    return NameLookup(sqlite3.connect(f"file:{path}?mode=ro", uri=True), people_path)


def summary(db_dir, model):
    return [{"site": m.get("site"), "folder": os.path.basename(path), "performers": m.get("performers", 0),
             "genders": m.get("genders") or [], "updated_at": m.get("updated_at")}
            for path, m in site_dirs(db_dir, model)]


class Node:
    """One source entry: a local performer or one site's performer, with the sum of their face embeddings."""
    __slots__ = ("site", "key", "name", "aliases", "disambiguation", "image_url", "endpoint", "total", "faces",
                 "gender")

    def __init__(self, site, key, name, aliases, disambiguation, image_url, endpoint, total, faces, gender=None):
        self.site, self.key, self.name, self.aliases = site, key, name, aliases
        self.disambiguation, self.image_url, self.endpoint = disambiguation, image_url, endpoint
        self.total, self.faces, self.gender = total, faces, gender


def load_site(np, path, manifest, sums_dir=None):
    """Nodes of one source folder, with their faces summed per performer. With `sums_dir`, the sums are kept there
    and read back while the folder's files are unchanged (summing a performer index's faces is most of loading
    it)."""
    performers, faces = manifest["performers"], manifest["faces"]
    with open(os.path.join(path, "centroids.jsonl"), "rb") as f:
        lines = f.read().split(b"\n", performers)[:performers]
    rows = [json.loads(line) for line in lines]
    rows = [r for r in rows if "offset" in r and r["offset"] + r["count"] <= faces]
    if not rows:
        return []
    sums = site_sums(np, path, manifest, rows, sums_dir)
    aliases = read_json(os.path.join(path, ALIASES_FILE), {})
    site = manifest["site"]
    # A source needn't be a stash-box site: endpoint and stash_id are optional (then "id", or the name, keys a row).
    endpoint = manifest.get("endpoint") or None
    keys = [str(r.get("stash_id") or r.get("id") or r["name"]) for r in rows]
    return [Node(site, keys[i], r["name"], aliases.get(keys[i]) or r.get("aliases") or [],
                 r.get("disambiguation") or "", r.get("image_url"), endpoint if r.get("stash_id") else None,
                 sums[i], r["count"], r.get("gender") or None)
            for i, r in enumerate(rows)]


def site_sums(np, path, manifest, rows, sums_dir=None):
    """Each row's faces summed (float32, rows x dim): from sums_dir/<folder>.f32 when it was made from the same
    files, else summed and saved there."""
    dim, faces = manifest["dim"], manifest["faces"]
    vectors_path = os.path.join(path, "vectors.f16")
    cached = None
    if sums_dir:
        stamp = json.dumps([[os.stat(os.path.join(path, f)).st_size, os.stat(os.path.join(path, f)).st_mtime_ns]
                            for f in ("vectors.f16", "centroids.jsonl")] + [dim, faces, len(rows)])
        name = f"{os.path.basename(path)}-{hashlib.blake2b(stamp.encode(), digest_size=8).hexdigest()}.f32"
        cached = os.path.join(sums_dir, name)
        try:
            if os.path.getsize(cached) == len(rows) * dim * 4:
                return np.fromfile(cached, np.float32).reshape(len(rows), dim)
        except OSError:
            pass
    vectors = np.fromfile(vectors_path, "<f2", count=faces * dim).reshape(faces, dim)
    sums = np.add.reduceat(vectors.astype(np.float32), [r["offset"] for r in rows], axis=0)
    if cached:
        try:
            os.makedirs(sums_dir, exist_ok=True)
            for old in os.listdir(sums_dir):  # an older copy of this folder's sums
                if old.rsplit("-", 1)[0] == os.path.basename(path):
                    os.remove(os.path.join(sums_dir, old))
            sums.astype(np.float32).tofile(cached + ".part")
            os.replace(cached + ".part", cached)
        except OSError:
            pass
    return sums


def origin(node):
    """Where an entry comes from, for "one entry per source": its stash-box endpoint, else its source folder. A site's
    female, male and other databases ("stashdb.org", "stashdb.org-male", ...) share one endpoint."""
    return (node.endpoint or "").rstrip("/") or node.site


class Groups:
    """Union-find over nodes; a group may hold at most one entry per origin."""

    def __init__(self, nodes, origins=None):
        self.parent = list(range(len(nodes)))
        self.sources = [{o} for o in (origins or map(origin, nodes))]

    def find(self, i):
        while self.parent[i] != i:
            self.parent[i] = self.parent[self.parent[i]]
            i = self.parent[i]
        return i

    def union(self, a, b):
        ra, rb = self.find(a), self.find(b)
        if ra == rb or self.sources[ra] & self.sources[rb]:
            return False
        self.parent[rb] = ra
        self.sources[ra] |= self.sources[rb]
        return True


def site_host(site):
    """The stash-box site a database belongs to: "stashdb.org-male" -> "stashdb.org"."""
    return site.split("-", 1)[0]


def unit(np, v):
    n = float(np.linalg.norm(v))
    return v / n if n else v


def gallery_nodes(np, db_dir, model, local_performers, dim=None):
    """Nodes of your gallery (<data>/gallery/, a source folder like any other): your performers, plus people from
    the faces/ drop folder (ids "folder:<name>") as their own source. Performers without faces of their own still
    take part, so a Stash ID link or a unique name makes an external entry theirs; `dim` (the performer indexes')
    stands in when there is no gallery, as when faces aren't learned from your library."""
    path = os.path.join(db_dir, "gallery")
    manifest = read_json(os.path.join(path, MANIFEST), {})
    loaded = load_site(np, path, manifest) if manifest.get("model") == model and manifest.get("performers") else []
    by_id = {p["id"]: p for p in local_performers}
    nodes = [n for n in loaded if name_gallery_node(n, by_id)]
    have = {n.key for n in nodes if n.site == "local"}
    dim = manifest.get("dim") or dim
    if dim:
        nodes += [Node("local", p["id"], p["name"], p.get("alias_list") or [], p.get("disambiguation") or "",
                       None, None, np.zeros(dim, np.float32), 0, p.get("gender") or None)
                  for p in local_performers if p["id"] not in have]
    return nodes


def name_gallery_node(n, by_id):
    """Fill in a gallery node from the drop folder or from its Stash performer; False for a performer deleted since
    the last update."""
    if n.key.startswith("folder:"):
        n.site, n.key = "folder", n.key[len("folder:"):]
        return True
    p = by_id.get(n.key)
    if p is None:
        return False
    n.name, n.aliases, n.disambiguation = p["name"], p.get("alias_list") or [], p.get("disambiguation") or ""
    n.gender = p.get("gender") or None
    return True


def build(np, db_dir, model, threshold, local_performers, totals=None, stamp=None):
    """Builds <data>/index from the gallery and the performer indexes. local_performers: [{id, name, alias_list,
    stash_ids: [{endpoint, stash_id}]}]. Returns the manifest. totals, if given, is filled with each row's summed
    faces and source keys (for evaluation). stamp, if given, is kept in the manifest: what it was built from."""
    nodes, sources = load_nodes(np, db_dir, model, local_performers)
    origins, names = [origin(n) for n in nodes], [node_names(n) for n in nodes]  # once: each step asks again
    groups = Groups(nodes, origins)
    link_stash_ids(groups, nodes, local_performers)
    link_names(np, groups, nodes, threshold, origins, names)
    link_faceless(groups, nodes, names)
    people, vectors, local_rows = make_people(np, nodes, groups, totals)
    dim = int(vectors[0].shape[0]) if vectors else 0
    matrix = np.asarray(vectors, np.float32).reshape(len(vectors), dim)
    build = time.time_ns()  # names this build's files
    manifest = {"format": FORMAT, "model": model, "dim": dim, "people": len(people), "built_at": time.time(),
                "centroids": f"centroids-{build}.f16", "people_file": f"people-{build}.jsonl",
                "people_lines": f"people-{build}.lines.i8", "local": len(local_rows), "sources": sources,
                "built_from": built_from(db_dir, model),
                **({"stamp": stamp} if stamp else {})}
    write_index(os.path.join(db_dir, "index"), matrix, people, local_rows, manifest)
    return manifest


def load_nodes(np, db_dir, model, local_performers):
    """Every person from the gallery and each performer index: (nodes, faces per source)."""
    sites = site_dirs(db_dir, model)
    nodes = gallery_nodes(np, db_dir, model, local_performers, next((m["dim"] for _, m in sites), None))
    sources = {"local": sum(n.faces for n in nodes if n.site == "local"),
               "folder": sum(n.faces for n in nodes if n.site == "folder")}
    sums_dir = os.path.join(db_dir, "index", "sums")
    folders = {os.path.basename(path) for path, _ in sites}
    for name in os.listdir(sums_dir) if os.path.isdir(sums_dir) else []:  # of an index removed since
        if name.rsplit("-", 1)[0] not in folders:
            try:
                os.remove(os.path.join(sums_dir, name))
            except OSError:
                pass
    for path, manifest in sites:
        site_nodes = load_site(np, path, manifest, sums_dir)
        nodes += site_nodes
        sources[manifest["site"]] = sum(n.faces for n in site_nodes)
    return nodes, sources


def link_stash_ids(groups, nodes, local_performers):
    """Step 1: Stash IDs on your performers (also for performers without a face of their own: their crawled entry
    then becomes theirs). An ID is looked up by endpoint, so it is found in whichever of the site's databases has it."""
    own = {n.key: i for i, n in enumerate(nodes) if n.site == "local"}
    index = {(n.endpoint.rstrip("/"), n.key): i for i, n in enumerate(nodes) if n.endpoint and n.site != "local"}
    for p in local_performers:
        i = own.get(p["id"])
        for s in p.get("stash_ids") or []:
            j = index.get(((s.get("endpoint") or "").rstrip("/"), s.get("stash_id")))
            if i is not None and j is not None:
                groups.union(i, j)


def _site_aliases(db_dir, model):
    """({(site, id): [aliases]}, {site: endpoint}) of the performer indexes of `model`."""
    aliases, endpoints = {}, {}
    for folder, manifest in site_dirs(db_dir, model):
        site = manifest.get("site")
        endpoints[site] = manifest.get("endpoint")
        for key, names in read_json(os.path.join(folder, ALIASES_FILE), {}).items():
            aliases.setdefault((site, key), []).extend(names)
    return aliases, endpoints


def _people_lines(path):
    """(byte offset, person) of each line of a people.jsonl."""
    with open(path, "rb") as f:
        for line in iter(f.readline, b""):
            if line.strip():
                yield f.tell() - len(line), json.loads(line)


def _faceless(aliases, endpoints, indexed, out, key_of):
    """{key: {site: [(id, alias)]}} of the aliases of entries not in the built index, keys `out` hasn't got."""
    faceless = {}
    for (site, sid), names in aliases.items():
        if (site, sid) in indexed or not endpoints.get(site):
            continue
        for name in names:
            key = key_of(name)
            if not key or key in out:
                continue
            sites = faceless.setdefault(key, {})
            if sid not in [i for i, _ in sites.get(site, [])]:
                sites.setdefault(site, []).append((sid, name))
    return faceless


def link_names(np, groups, nodes, threshold, origins=None, names=None):
    """Step 2: people from different sources with the same name or alias are one when their faces agree."""
    origins = origins or [origin(n) for n in nodes]
    names = names or [node_names(n) for n in nodes]
    directions = {}  # only of those sharing a name with another source

    def direction(i):
        if i not in directions:
            directions[i] = unit(np, nodes[i].total)
        return directions[i]
    by_name = {}
    for i, found in enumerate(names):
        for name in sorted(found):  # sorted: a set's order changes between runs, and which names come first
            by_name.setdefault(name, []).append(i)  # decides merges
    for members in (m for m in by_name.values() if len(m) >= 2 and len({origins[i] for i in m}) >= 2):
        pairs = sorted(((float(direction(a) @ direction(b)), a, b) for x, a in enumerate(members)
                        for b in members[x + 1:] if origins[a] != origins[b]), reverse=True)
        for _, a, b in (p for p in pairs if p[0] >= threshold):
            groups.union(a, b)


def link_faceless(groups, nodes, names=None):
    """Step 3: your performer without a face (none learned, or faces not learned from your library) and without a
    Stash ID link joins the entry with their name or alias, when a source (StashDB first) has only one."""
    names = names or [node_names(n) for n in nodes]
    by_name = entries_by_name(nodes, names)
    sites = sorted({n.site for n in nodes} - {"local", "folder"}, key=lambda s: site_host(s) != "stashdb.org")
    for i, n in enumerate(nodes):
        if n.site != "local" or n.faces or len(groups.sources[groups.find(i)]) > 1:
            continue
        for site in sites:
            found = set().union(*(by_name.get((site, name), set()) for name in names[i]))
            if len(found) == 1 and groups.union(i, found.pop()):
                break  # one entry: two sources' entries of the same name join only when their faces agree


def entries_by_name(nodes, names=None):
    """{(site, normalized name or alias): node indexes} of the sources' entries (not your performers)."""
    by_name = {}
    for i, n in enumerate(nodes):
        if n.site != "local":
            for name in (names[i] if names else node_names(n)):
                by_name.setdefault((n.site, name), set()).add(i)
    return by_name


def node_names(n):
    """A node's name and aliases, normalized, without empty ones."""
    return {norm_name(n.name), *(norm_name(a) for a in n.aliases)} - {""}


def make_people(np, nodes, groups, totals):
    """One person per group with faces: (people, their face directions, row -> local performer id)."""
    members_of = {}
    for i in range(len(nodes)):
        members_of.setdefault(groups.find(i), []).append(i)
    people, vectors, local_rows = [], [], {}
    for members in members_of.values():
        if not any(nodes[i].faces for i in members):
            continue
        person = make_person(nodes, members)
        if person["local_id"] is not None:
            local_rows[len(people)] = person["local_id"]
        people.append(person)
        vectors.append(unit(np, sum(nodes[i].total for i in members)))
        if totals is not None:
            totals[len(people) - 1] = (sum(nodes[i].total for i in members), [(nodes[i].site, nodes[i].key) for i in members])
    return people, vectors, local_rows


def make_person(nodes, members):
    """The person a group stands for: named after your performer if one is in it, else the first source (StashDB
    before others); sorts `members` that way."""
    order = {"local": 0, "stashdb.org": 1}
    members.sort(key=lambda i: order.get(site_host(nodes[i].site), 2))
    local_node = next((nodes[i] for i in members if nodes[i].site == "local"), None)
    lead = local_node or nodes[members[0]]
    site_nodes = [nodes[i] for i in members if nodes[i].site != "local"]
    return {"local_id": local_node.key if local_node else None, "name": lead.name,
            "disambiguation": lead.disambiguation,
            "image_url": next((n.image_url for n in site_nodes if n.image_url), None),
            "gender": next((nodes[i].gender for i in members if nodes[i].gender), None),
            "ids": {n.site: n.key for n in site_nodes}, "endpoints": {n.site: n.endpoint for n in site_nodes},
            "faces": sum(nodes[i].faces for i in members)}


def write_index(out, matrix, people, local_rows, manifest):
    """Writes the index files, each through a temporary file, the manifest last. The centroids go to a new file
    each time (Windows can't replace one that is open in an Index); older ones are removed when nothing has them
    open, else by a later build."""
    os.makedirs(out, exist_ok=True)
    lines = [(json.dumps(p) + "\n").encode() for p in people]
    for name, write in ((manifest["centroids"], lambda f: matrix.astype(centroid_type(manifest["centroids"])).tofile(f)),
                        (manifest["people_file"], lambda f: f.write(b"".join(lines))),
                        (manifest["people_lines"], lambda f: f.write(struct.pack(f"<{len(lines) + 1}q", *itertools.accumulate((len(x) for x in lines), initial=0)))),
                        ("local.json", lambda f: f.write(json.dumps({str(k): v for k, v in local_rows.items()}).encode())),
                        (MANIFEST, lambda f: f.write(json.dumps(manifest).encode()))):
        tmp = os.path.join(out, f".{name}.part")
        with open(tmp, "wb") as f:
            write(f)
        os.replace(tmp, os.path.join(out, name))
    for name in os.listdir(out):
        if (re.fullmatch(r"centroids(-\d+)?\.f(16|32)|people(-\d+)?\.(jsonl|lines\.i8)", name)
                and name not in (manifest["centroids"], manifest["people_file"], manifest["people_lines"])):
            try:
                os.remove(os.path.join(out, name))
            except OSError:
                pass  # still open in an Index (Windows)


def gallery_version(db_dir, model):
    """When the gallery was last saved (its manifest's updated_at), 0 without one for this model."""
    manifest = read_json(os.path.join(db_dir, "gallery", MANIFEST), {})
    return (manifest.get("updated_at") or 0) if manifest.get("format") == 1 and manifest.get("model") == model else 0


def built_from(db_dir, model):
    """What an index is built from: the gallery's version and each performer index's, by site."""
    return {"gallery": gallery_version(db_dir, model),
            "sites": {m.get("site"): m.get("updated_at") or 0 for _, m in site_dirs(db_dir, model)}}


def centroid_type(name):
    """The centroids file's numbers: float16, or float32 from an older build (its name ends in .f32)."""
    return "<f4" if name.endswith(".f32") else "<f2"


def whole(db_dir, manifest):
    """Whether the index's centroids file holds every person of its manifest (two builds at once could leave one
    build's file with the other's manifest, before builds took a lock)."""
    name = manifest.get("centroids", "centroids.f32")
    try:
        return (os.path.getsize(os.path.join(db_dir, "index", name))
                == manifest.get("people", 0) * manifest.get("dim", 0) * (4 if centroid_type(name) == "<f4" else 2))
    except OSError:
        return False


def index_state(db_dir, model, gallery_mtime=None):
    """(manifest or None, stale): stale when the gallery or a performer index isn't the version the index was
    built from, newer or older (a restored backup), or a database was added or removed. gallery_mtime: the
    gallery's version when the caller has it loaded, else read from its manifest."""
    manifest = read_json(os.path.join(db_dir, "index", MANIFEST), None)
    if (not manifest or manifest.get("format") != FORMAT or manifest.get("model") != model
            or not whole(db_dir, manifest)):
        return None, True
    now = built_from(db_dir, model)
    if gallery_mtime is not None:
        now["gallery"] = gallery_mtime or 0
    return manifest, manifest.get("built_from") != now


class PeopleLines:
    """people.jsonl's lines by row: read one at a time through people.lines.i8, or all at once for an index built
    without it. The file stays open, so a build replacing it meanwhile doesn't mix two builds' lines."""

    def __init__(self, out, n, people_file, lines_file):
        self.n, self.file = n, open(os.path.join(out, people_file), "rb")
        try:
            with open(os.path.join(out, lines_file), "rb") as f:
                data = f.read()
            self.starts = struct.unpack(f"<{n + 1}q", data) if len(data) == (n + 1) * 8 else None
        except OSError:
            self.starts = None
        self.whole = None if self.starts else self.file.read().split(b"\n", n)[:n]

    def __len__(self):
        return self.n

    def __getitem__(self, row):
        if self.whole is not None:
            return self.whole[row]
        self.file.seek(self.starts[row])
        return self.file.read(self.starts[row + 1] - self.starts[row])


class Index:
    """The built index, memory-mapped for matching."""

    def __init__(self, np, db_dir, manifest):
        self.np, self.manifest = np, manifest
        out = os.path.join(db_dir, "index")
        n, dim = manifest["people"], manifest["dim"]
        name = manifest.get("centroids", "centroids.f32")
        self.centroids = np.memmap(os.path.join(out, name), centroid_type(name), "r", shape=(n, dim))
        self.lines = PeopleLines(out, n, *people_files(manifest))
        self.local = {int(k): v for k, v in read_json(os.path.join(out, "local.json"), {}).items()}

    def person(self, row):
        """The person at a row: {local_id, name, ids, faces, ...} (make_person)."""
        return json.loads(self.lines[row])

    def score(self, frames, weights=None):
        """Each person's score: their best face per frame, averaged over the frames (weighted if given)."""
        np = self.np
        weights = list(weights) if weights is not None else [1.0] * len(frames)
        weights = [w for faces, w in zip(frames, weights) if faces]
        frames = [faces for faces in frames if faces]
        if not frames:
            return np.zeros(len(self.lines), np.float32)
        # every face of every frame in one multiply (much faster than one per frame), then the best per frame
        embs = np.asarray([emb for faces in frames for _, emb in faces], np.float32)
        starts = np.cumsum([0] + [len(faces) for faces in frames[:-1]])
        best = np.maximum.reduceat(self.centroids @ embs.T, starts, axis=1)
        return best @ (np.asarray(weights, np.float32) / sum(weights))

    def top(self, scores, exclude, threshold, top_k, genders=None):
        """The best people at or above the threshold. With genders, people of another gender are left out; people
        whose gender isn't known stay in."""
        np = self.np
        scores = scores.copy()
        for row, local_id in self.local.items():
            if local_id in exclude:
                scores[row] = -1.0
        out = []
        for row in np.argsort(-scores):
            if len(out) >= top_k or scores[row] < threshold:
                break
            person = self.person(row)
            if genders and person.get("gender") and person["gender"] not in genders:
                continue
            out.append((float(scores[row]), person))
        return out
