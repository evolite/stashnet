"""Visual search: CLIP vectors of several frames of each marker, clip and scene (a scene's are the tiles of Stash's
scrubber sprite) and one per still image, so a text ("red dress on a beach") or an item ("more like this") can rank
the library. An item scores as its best-matching frame. Vectors come from Immich ML's CLIP task; this module only
stores and ranks them, so it runs without Stash or a GPU.

Index, in <data>/search/ (written files first, manifest last):
  entries.jsonl  one line per vector: {key, src}. key is "<marker|image|scene>:<id>@<seconds>" for a frame of a
                 video (a marker's seconds are in its scene's time) or "<marker|image>:<id>" for a single
                 picture; src says what was read, so a changed screenshot, thumbnail, file or marker range is
                 read again. A frame may add pic: the picture it is (file, size and second), so a re-read item keeps
                 the vectors of pictures it still has. A single picture's pic is its src
  vectors.f16    one unit-length vector per entry, same order, little-endian float16
  manifest.json  {format, model, dim, items, updated_at}
"""

import json
import os
import time

FORMAT = 1
TYPES = ("marker", "image", "scene")


def parse_key(key):
    """("scene", "12", 31.5) from "scene:12@31.5"; seconds is None for markers and images."""
    kind, rest = key.split(":", 1)
    item_id, _, at = rest.partition("@")
    return kind, item_id, float(at) if at else None


class Index:
    def __init__(self, np, root, model):
        self.np, self.dir, self.model = np, os.path.join(root, "search"), model
        self.keys, self.srcs, self.pics, self.vectors, self.updated_at = [], [], [], np.zeros((0, 0), np.float32), 0
        try:
            with open(os.path.join(self.dir, "manifest.json")) as f:
                manifest = json.load(f)
        except (OSError, ValueError):
            return
        if manifest.get("format") != FORMAT or manifest.get("model") != model or not manifest.get("items"):
            return
        with open(os.path.join(self.dir, "entries.jsonl")) as f:
            rows = [json.loads(line) for line in f if line.strip()]
        count, dim = manifest["items"], manifest["dim"]
        self.vectors = np.fromfile(os.path.join(self.dir, "vectors.f16"), "<f2", count=count * dim) \
            .reshape(count, dim).astype(np.float32)
        self.keys, self.srcs, self.pics = [r["key"] for r in rows], [r["src"] for r in rows], [r.get("pic") for r in rows]
        self.updated_at = manifest.get("updated_at", 0)

    def __len__(self):
        return len(self.keys)

    def known(self):
        """{key: (src, vector, pic)} of what is stored, for an incremental update."""
        return {k: (s, v, p) for k, s, v, p in zip(self.keys, self.srcs, self.vectors, self.pics)}

    def pictures(self):
        """{picture: vector} of every stored picture that names what it is: a frame's pic, a single picture's src."""
        out = {s: v for k, s, v in zip(self.keys, self.srcs, self.vectors) if "@" not in k}
        out.update((p, v) for p, v in zip(self.pics, self.vectors) if p)
        return out

    def save(self, rows):
        """rows: [(key, src, unit vector)] or [(key, src, unit vector, pic or None)]."""
        np = self.np
        pics = [r[3] if len(r) > 3 and r[3] != r[1] else None for r in rows]
        vectors = np.asarray([r[2] for r in rows], np.float32) if rows else np.zeros((0, 0), np.float32)
        manifest = {"format": FORMAT, "model": self.model, "dim": int(vectors.shape[1]) if len(rows) else 0,
                    "items": len(rows), "updated_at": time.time()}
        os.makedirs(self.dir, exist_ok=True)
        for name, data in (("vectors.f16", vectors.astype("<f2").tobytes()),
                           ("entries.jsonl", "".join(json.dumps({"key": r[0], "src": r[1], **({"pic": p} if p else {})})
                                                     + "\n" for r, p in zip(rows, pics)).encode()),
                           ("manifest.json", json.dumps(manifest).encode())):  # manifest last
            with open(os.path.join(self.dir, name + ".part"), "wb") as f:
                f.write(data)
            os.replace(os.path.join(self.dir, name + ".part"), os.path.join(self.dir, name))
        self.keys, self.srcs, self.pics, self.vectors = [r[0] for r in rows], [r[1] for r in rows], pics, vectors
        self.updated_at = manifest["updated_at"]

    def counts(self):
        out = {t: set() for t in TYPES}
        for key in self.keys:
            kind, item_id, _ = parse_key(key)
            out.setdefault(kind, set()).add(item_id)
        return {t: len(ids) for t, ids in out.items()}

    def vector_of(self, kind, item_id, at=None):
        """The stored vector of an item: of one with several frames, the frame nearest `at`, or their average."""
        rows = [(i, parse_key(k)[2]) for i, k in enumerate(self.keys)
                if k == f"{kind}:{item_id}" or k.startswith(f"{kind}:{item_id}@")]
        if not rows:
            return None
        if len(rows) > 1:
            if at is None:
                mean = self.vectors[[i for i, _ in rows]].mean(axis=0)
                return mean / (self.np.linalg.norm(mean) or 1.0)
            rows.sort(key=lambda r: abs((r[1] or 0) - at))
        return self.vectors[rows[0][0]]

    def rank(self, query, types=TYPES, limit=500, exclude=()):
        """Items best matching the unit vector `query`: [{type, id, score, at?}], best first, leaving out the
        (type, id) pairs in `exclude`. A scene counts once, with its best frame (`at` says where it is)."""
        if not len(self.keys):
            return []
        return self.rank_scores(self.vectors @ query, types, limit, exclude)

    def rank_scores(self, scores, types=TYPES, limit=500, exclude=()):
        """Like rank, with a score per stored vector given instead of a query."""
        best = {}
        for i in self.np.argsort(-scores):
            kind, item_id, at = parse_key(self.keys[i])
            if kind not in types or (kind, item_id) in best or (kind, item_id) in exclude:
                continue
            best[(kind, item_id)] = {"type": kind, "id": item_id, "score": round(float(scores[i]), 4),
                                     **({"at": at} if at is not None else {})}
            if len(best) >= limit:
                break
        return list(best.values())
