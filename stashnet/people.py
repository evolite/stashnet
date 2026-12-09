"""One face database of people: your Stash performers plus everyone in the outside sources under <data>/external/
(any folder in the documented format, e.g. performers from a stash-box site such as StashDB).

Each person appears once. Joins:
  1. Stash IDs: your performer linked to an entry of a source (same endpoint and ID) is that entry.
  2. Name or alias (normalized) plus faces agreeing at the match threshold: an unlinked entry joins your performer,
     or entries of two sources join. A person never holds two IDs from the same source.

Index, in <data>/index/ (written files first, manifest last):
  people.jsonl   one line per person: {local_id, name, disambiguation, image_url, ids: {site: stash_id},
                 endpoints: {site: graphql url}, faces}
  centroids.f32  each person's unit-length average face over all their faces, same order
  local.json     {row: local performer id}, for excluding performers already on a post without parsing people.jsonl
  manifest.json  {format, model, dim, people, built_at, sources: {source: faces}}

Source folders (external/<source>/, format 1) are described in the README under "Add your own sources".
"""

import importlib
import json
import os
import re
import subprocess
import sys
import sysconfig
import time
import unicodedata

FORMAT = 1
STALE_AFTER = 3600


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


def norm_name(name):
    text = unicodedata.normalize("NFKD", name or "").encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", "", text)


def site_dirs(db_dir, model):
    root = os.path.join(db_dir, "external")
    if not os.path.isdir(root):
        return []
    out = []
    for name in sorted(os.listdir(root)):
        manifest = read_json(os.path.join(root, name, "manifest.json"), {})
        if manifest.get("model") == model and manifest.get("performers"):
            out.append((os.path.join(root, name), manifest))
    return out


def summary(db_dir, model):
    return [{"site": m.get("site"), "performers": m.get("performers", 0)} for _, m in site_dirs(db_dir, model)]


class Node:
    """One source entry: a local performer or one site's performer, with the sum of their face embeddings."""
    __slots__ = ("site", "key", "name", "aliases", "disambiguation", "image_url", "endpoint", "total", "faces")

    def __init__(self, site, key, name, aliases, disambiguation, image_url, endpoint, total, faces):
        self.site, self.key, self.name, self.aliases = site, key, name, aliases
        self.disambiguation, self.image_url, self.endpoint = disambiguation, image_url, endpoint
        self.total, self.faces = total, faces


def load_site(np, path, manifest):
    """Nodes of one source folder, with their faces summed per performer."""
    dim, performers, faces = manifest["dim"], manifest["performers"], manifest["faces"]
    with open(os.path.join(path, "centroids.jsonl"), "rb") as f:
        lines = f.read().split(b"\n", performers)[:performers]
    rows = [json.loads(line) for line in lines]
    rows = [r for r in rows if "offset" in r and r["offset"] + r["count"] <= faces]
    if not rows:
        return []
    vectors = np.fromfile(os.path.join(path, "vectors.f16"), "<f2", count=faces * dim).reshape(faces, dim)
    sums = np.add.reduceat(vectors.astype(np.float32), [r["offset"] for r in rows], axis=0)
    aliases = read_json(os.path.join(path, "aliases.json"), {})
    site = manifest["site"]
    # A source needn't be a stash-box site: endpoint and stash_id are optional (then "id", or the name, keys a row).
    endpoint = manifest.get("endpoint") or None
    keys = [str(r.get("stash_id") or r.get("id") or r["name"]) for r in rows]
    return [Node(site, keys[i], r["name"], aliases.get(keys[i]) or r.get("aliases") or [],
                 r.get("disambiguation") or "", r.get("image_url"), endpoint if r.get("stash_id") else None,
                 sums[i], r["count"])
            for i, r in enumerate(rows)]


class Groups:
    """Union-find over nodes; a group may hold at most one entry per source."""

    def __init__(self, nodes):
        self.parent = list(range(len(nodes)))
        self.sources = [{n.site} for n in nodes]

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


def unit(np, v):
    n = float(np.linalg.norm(v))
    return v / n if n else v


def build(db_dir, model, threshold, local_performers, local_faces, totals=None):
    """Builds <data>/index. local_performers: [{id, name, alias_list, stash_ids: [{endpoint, stash_id}]}];
    local_faces: {performer id: [embedding, ...]}. Returns the manifest, or None without numpy.
    totals, if given, is filled with each row's summed faces and source keys (for evaluation)."""
    np = ensure_numpy(db_dir)
    if np is None:
        return None
    nodes, dim = [], None
    for embs in local_faces.values():
        dim = len(embs[0]) if embs else dim
    for p in local_performers:
        embs = local_faces.get(p["id"]) or []
        # Performers without faces of their own still take part when Stash links them to a crawled entry, so that
        # link wins over any name join.
        if embs or (p.get("stash_ids") and dim):
            total = np.asarray(embs, np.float32).sum(axis=0) if embs else np.zeros(dim, np.float32)
            nodes.append(Node("local", p["id"], p["name"], p.get("alias_list") or [], p.get("disambiguation") or "",
                              None, None, total, len(embs)))
    # People from the faces/ drop folder that aren't your performers: their own source, without Stash IDs.
    for pid, embs in local_faces.items():
        if str(pid).startswith("folder:") and embs:
            nodes.append(Node("folder", pid[len("folder:"):], pid[len("folder:"):], [], "", None, None,
                              np.asarray(embs, np.float32).sum(axis=0), len(embs)))
    sources = {"local": sum(n.faces for n in nodes if n.site == "local"),
               "folder": sum(n.faces for n in nodes if n.site == "folder")}
    endpoints = {}
    for path, manifest in site_dirs(db_dir, model):
        site_nodes = load_site(np, path, manifest)
        nodes += site_nodes
        sources[manifest["site"]] = sum(n.faces for n in site_nodes)
        if manifest.get("endpoint"):
            endpoints[manifest["endpoint"].rstrip("/")] = manifest["site"]
    groups = Groups(nodes)
    index = {(n.site, n.key): i for i, n in enumerate(nodes)}
    # 1. Stash IDs on your performers (also for performers without a face of their own: their crawled entry
    #    then becomes theirs).
    for p in local_performers:
        i = index.get(("local", p["id"]))
        for s in p.get("stash_ids") or []:
            j = index.get((endpoints.get((s.get("endpoint") or "").rstrip("/")), s.get("stash_id")))
            if i is not None and j is not None:
                groups.union(i, j)
    # 2. Same name or alias, and faces agree.
    directions = [unit(np, n.total) for n in nodes]
    by_name = {}
    for i, n in enumerate(nodes):
        for name in {norm_name(n.name), *(norm_name(a) for a in n.aliases)} - {""}:
            by_name.setdefault(name, []).append(i)
    for members in by_name.values():
        if len(members) < 2 or len({nodes[i].site for i in members}) < 2:
            continue
        pairs = sorted(((float(directions[a] @ directions[b]), a, b) for x, a in enumerate(members)
                        for b in members[x + 1:] if nodes[a].site != nodes[b].site), reverse=True)
        for score, a, b in pairs:
            if score >= threshold:
                groups.union(a, b)
    # People: one per group.
    members_of = {}
    for i in range(len(nodes)):
        members_of.setdefault(groups.find(i), []).append(i)
    order = {"local": 0, "stashdb.org": 1}
    people, vectors, local_rows = [], [], {}
    for members in members_of.values():
        if not any(nodes[i].faces for i in members):
            continue
        members.sort(key=lambda i: order.get(nodes[i].site, 2))
        local_node = next((nodes[i] for i in members if nodes[i].site == "local"), None)
        local_id = local_node.key if local_node else None
        lead = local_node or nodes[members[0]]
        site_nodes = [nodes[i] for i in members if nodes[i].site != "local"]
        image = next((n.image_url for n in site_nodes if n.image_url), None)
        if local_id is not None:
            local_rows[len(people)] = local_id
        people.append({"local_id": local_id, "name": lead.name, "disambiguation": lead.disambiguation,
                       "image_url": image, "ids": {n.site: n.key for n in site_nodes},
                       "endpoints": {n.site: n.endpoint for n in site_nodes},
                       "faces": sum(nodes[i].faces for i in members)})
        vectors.append(unit(np, sum(nodes[i].total for i in members)))
        if totals is not None:
            totals[len(people) - 1] = (sum(nodes[i].total for i in members), [(nodes[i].site, nodes[i].key) for i in members])
    dim = int(vectors[0].shape[0]) if vectors else 0
    out = os.path.join(db_dir, "index")
    os.makedirs(out, exist_ok=True)
    matrix = np.asarray(vectors, np.float32).reshape(len(vectors), dim)
    manifest = {"format": FORMAT, "model": model, "dim": dim, "people": len(people), "built_at": time.time(),
                "local": len(local_rows), "sources": sources}
    for name, write in (("centroids.f32", lambda f: matrix.tofile(f)),
                        ("people.jsonl", lambda f: f.write("".join(json.dumps(p) + "\n" for p in people).encode())),
                        ("local.json", lambda f: f.write(json.dumps({str(k): v for k, v in local_rows.items()}).encode())),
                        ("manifest.json", lambda f: f.write(json.dumps(manifest).encode()))):
        tmp = os.path.join(out, f".{name}.part")
        with open(tmp, "wb") as f:
            write(f)
        os.replace(tmp, os.path.join(out, name))
    return manifest


def crawled_faces(db_dir, model, local_performers):
    """{performer id: [average face of each linked source entry]} (lists of floats), via Stash IDs only."""
    np = ensure_numpy(db_dir)
    if np is None:
        return {}
    wanted = {}
    for p in local_performers:
        for s in p.get("stash_ids") or []:
            wanted.setdefault((s.get("endpoint") or "").rstrip("/"), {})[s.get("stash_id")] = p["id"]
    out = {}
    for path, manifest in site_dirs(db_dir, model):
        ids = wanted.get((manifest.get("endpoint") or "").rstrip("/"))
        if not ids:
            continue
        for node in load_site(np, path, manifest):
            if node.key in ids:
                out.setdefault(ids[node.key], []).append(unit(np, node.total).tolist())
    return out


def index_state(db_dir, model, gallery_mtime):
    """(manifest or None, stale): stale when the gallery changed since the build, or a crawled site is more than
    STALE_AFTER newer than the index."""
    manifest = read_json(os.path.join(db_dir, "index", "manifest.json"), None)
    if not manifest or manifest.get("format") != FORMAT or manifest.get("model") != model:
        return None, True
    built = manifest["built_at"]
    newest_site = max((m.get("updated_at", 0) for _, m in site_dirs(db_dir, model)), default=0)
    return manifest, (gallery_mtime or 0) > built or newest_site > built + STALE_AFTER


class Index:
    """The built index, memory-mapped for matching."""

    def __init__(self, np, db_dir, manifest):
        self.np, self.manifest = np, manifest
        out = os.path.join(db_dir, "index")
        n, dim = manifest["people"], manifest["dim"]
        self.centroids = np.memmap(os.path.join(out, "centroids.f32"), np.float32, "r", shape=(n, dim))
        with open(os.path.join(out, "people.jsonl"), "rb") as f:
            self.lines = f.read().split(b"\n", n)[:n]
        self.local = {int(k): v for k, v in read_json(os.path.join(out, "local.json"), {}).items()}

    def score(self, frames):
        """Each person's score: their best face per frame, averaged over the frames."""
        np = self.np
        total = np.zeros(len(self.lines), np.float32)
        for faces in frames:
            embs = np.asarray([emb for _, emb in faces], np.float32)
            total += (self.centroids @ embs.T).max(axis=1)
        return total / max(len(frames), 1)

    def top(self, scores, exclude, threshold, top_k):
        np = self.np
        scores = scores.copy()
        for row, local_id in self.local.items():
            if local_id in exclude:
                scores[row] = -1.0
        k = min(top_k, len(scores))
        if not k:
            return []
        rows = np.argpartition(-scores, k - 1)[:k]
        out = []
        for row in sorted(rows, key=lambda r: -scores[r]):
            if scores[row] < threshold:
                continue
            out.append((float(scores[row]), json.loads(self.lines[row])))
        return out
