"""Breast size and body of your performers: read from the measurements in Stash, and breast size guessed from the
profile picture of those without any. The search model describes each picture, whole and from the shoulders down; what
in that says breast size is learned from your performers whose measurements Stash has.

On 776 measured performers, guessing ones it hadn't seen: rank correlation 0.60 with the listed size, off by 1.1 cups.
Enough for small, medium or large, not for a cup. The rest of a body can't be told this way: rank correlation 0.2 for
waist and hips, 0.15 for height. Nor does learning what one person's pictures share find bodies with like measurements
(4 to 5% closer than chance), so bodies are compared by their measurements alone.
"""

import hashlib
import json
import os
import re
import time

import people

import stashnet_core as core
import stashnet_frames
import stashnet_gallery
import stashnet_ml

FOLDER = "body"
RULES = 1  # bump when a picture is read another way: all are read again
MIN_FACE_SCORE = 0.5  # as for the profile picture's face: the picture is known to show the performer
# the part below the face, in face heights: from its chin down, and to each side of its middle
TORSO_TOP, TORSO_BOTTOM, TORSO_SIDE = 0.9, 3.8, 1.6
TORSO_LEAST = 0.8  # less of it than this in the picture says nothing
MIN_MEASURED = 100  # fewer measured performers than this teach too little
MIN_MATCH = 0.3  # how well guesses must follow the listed sizes (rank correlation) to be used
PULL = 3.0  # ridge: how hard the guess is pulled to the average
FOLDS = 5
NOT_READ = {"MALE", "TRANSGENDER_MALE"}

CUPS = {"AAA": 0.25, "AA": 0.5, "DD": 5, "DDD": 6, "DDDD": 7, "FF": 6.5, "GG": 7.5}  # US, as stash-box lists them
# "32D-24-35", "D32-24-35", "36-24-35" (the bust itself), "32D", "32D (70D)"; also in cm
MEASUREMENTS = re.compile(r"\s*([A-Za-z]{1,4})?\s*(\d{2,3})\s*([A-Za-z]{1,4})?(?:\s*\([^)]*\))?(?:\s*-\s*(\d{2,3})\s*-\s*(\d{2,3}))?")
INCHES_UPTO = 54  # a band, waist or hips above it is in cm
CM = 2.54


def measured(text):
    """(breast size, body) of Stash's measurements, each None when they don't say. Breast size is the cup as a number, a
    band of 4 inches more counting for 2 cups as it does in bras; body is (bust, waist, hips) in inches."""
    found = MEASUREMENTS.match(text or "")
    if not found:
        return None, None
    before, around, after, waist, hips = found.groups()
    letters, around = (after or before or "").upper(), int(around)
    cup = CUPS.get(letters) or (ord(letters) - ord("A") + 1 if len(letters) == 1 else None)
    if letters and not cup:
        return None, None
    if around > INCHES_UPTO:  # a band of 70 cm is a US 32, each 5 cm more the next one; a bust is just converted
        around = 32 + (around - 70) / 5 * 2 if cup else around / CM
    body = None
    if waist:
        body = (around + (cup or 0), *(int(n) / CM if int(hips) > INCHES_UPTO else int(n) for n in (waist, hips)))
    return cup and cup + (around - 32) / 2, body


def torso(image, box):
    """JPEG of the part of a picture below a face (`box` from ml_faces), or None when it shows too little of it."""
    x1, y1, x2, y2 = box[:4]
    height, middle = y2 - y1, (x1 + x2) / 2
    left, top = max(0, middle - TORSO_SIDE * height), max(0, y1 + TORSO_TOP * height)
    right, bottom, least = middle + TORSO_SIDE * height, y1 + TORSO_BOTTOM * height, TORSO_LEAST * height
    # ffmpeg knows the picture's size; a crop that would start past its edge fails, and that's a torso not in it
    crop = f"crop='min(iw,{right:.0f})-{left:.0f}':'if(gte(min(ih,{bottom:.0f})-{top:.0f},{least:.0f}),min(ih,{bottom:.0f})-{top:.0f},-1)':{left:.0f}:{top:.0f}"
    out = core.run(["ffmpeg", "-v", "error", "-i", "-", *stashnet_frames.ONE_FRAME, "-vf", crop, "-f", "image2pipe",
                    *stashnet_frames.JPEG, "-"], input=image, capture_output=True, timeout=60)
    return out.stdout if out.returncode == 0 and out.stdout else None


def describe(image, box):
    """What the search model sees in a picture and in its torso, one vector, or None without a torso in it."""
    below = torso(image, box)
    if below is None:
        return None
    with stashnet_ml.ML_SEARCH_SLOTS:
        return core.np.concatenate([stashnet_ml.ml_image_vector(image), stashnet_ml.ml_image_vector(below)])


def picture_vector(image):
    """describe() of a profile picture, by its largest face; None when it shows no face or torso."""
    image = stashnet_frames.as_picture(image)
    faces = stashnet_ml.ml_faces(image, MIN_FACE_SCORE)
    return describe(image, max(faces, key=lambda face: face[0][4])[0]) if faces else None


def learn(vectors, sizes):
    """The weights that tell a size from a picture's vector, the last one added to every guess (ridge regression)."""
    np = core.np
    x, y = np.asarray(vectors, np.float64), np.asarray(sizes, np.float64)
    mean, off = x.mean(axis=0), y.mean()
    x = x - mean
    if len(x) < x.shape[1]:
        weights = x.T @ np.linalg.solve(x @ x.T + PULL * np.eye(len(x)), y - off)
    else:
        weights = np.linalg.solve(x.T @ x + PULL * np.eye(x.shape[1]), x.T @ (y - off))
    return np.append(weights, off - mean @ weights).astype(np.float32)


def guess(weights, vectors):
    return vectors @ weights[:-1] + weights[-1]


def trust(vectors, sizes):
    """(match, error): how guesses follow the listed sizes of performers they weren't learned from."""
    np = core.np
    x, y = np.asarray(vectors, np.float32), np.asarray(sizes, np.float32)
    fold, guessed = np.random.default_rng(0).permutation(len(y)) % FOLDS, np.zeros(len(y), np.float32)
    for k in range(FOLDS):
        guessed[fold == k] = guess(learn(x[fold != k], y[fold != k]), x[fold == k])
    if guessed.std() == 0 or y.std() == 0:
        return 0.0, float(np.abs(guessed - y).mean())
    order = [np.argsort(np.argsort(v, kind="stable")) for v in (guessed, y)]
    return float(np.corrcoef(*order)[0, 1]), float(np.abs(guessed - y).mean())


class Body:
    """<data>/body/: what the search model saw in each profile picture (rows.jsonl {id, url, seen}, vectors.f16 of
    the seen ones in that order), the weights learned from them (size.f32) and each performer's guess (sizes.json).
    All of it can be deleted: the next update reads the pictures again."""

    def __init__(self, root):
        self.dir = os.path.join(root, FOLDER)
        manifest = people.read_json(os.path.join(self.dir, core.MANIFEST), {})
        self.manifest = manifest if manifest.get("rules") == RULES and manifest.get("model") == core.CLIP_MODEL else {}

    def path(self, name):
        return os.path.join(self.dir, name)

    def write(self, name, data):
        os.makedirs(self.dir, exist_ok=True)
        with open(self.path(name) + core.PART, "wb") as f:
            f.write(data)
        os.replace(self.path(name) + core.PART, self.path(name))

    def pictures(self):
        """{performer id: (picture url, vector or None)}"""
        if not self.manifest:
            return {}
        try:
            with open(self.path("rows.jsonl")) as f:
                rows = [json.loads(line) for line in f if line.strip()]
            seen = sum(row["seen"] for row in rows)
            vectors = iter(core.np.fromfile(self.path("vectors.f16"), "<f2").reshape(seen, -1) if seen else ())
            return {row["id"]: (row["url"], next(vectors) if row["seen"] else None) for row in rows}
        except (OSError, ValueError, StopIteration):  # an update cut off between two files: read again
            return {}

    def save(self, pictures):
        rows = "".join(json.dumps({"id": pid, "url": url, "seen": vector is not None}) + "\n"
                       for pid, (url, vector) in pictures.items())
        seen = [core.np.asarray(vector, "<f2").tobytes() for _, vector in pictures.values() if vector is not None]
        self.write("vectors.f16", b"".join(seen))
        self.write("rows.jsonl", rows.encode())
        self.manifest = {"rules": RULES, "model": core.CLIP_MODEL, "pictures": len(pictures), "seen": len(seen)}
        self.write(core.MANIFEST, json.dumps(self.manifest).encode())

    def sizes(self):
        """{performer id: breast size guessed from the profile picture}, empty when it can't be told well enough."""
        return people.read_json(self.path("sizes.json"), {}) if self.manifest.get("match", 0) >= MIN_MATCH else {}

    def size_of(self, image, box):
        """The breast size guessed for the person whose face is at `box` in a picture, or None."""
        if self.manifest.get("match", 0) < MIN_MATCH:
            return None
        vector = describe(image, box)
        return None if vector is None else float(guess(core.np.fromfile(self.path("size.f32"), "<f4"), vector))


def refresh(stash, root, performers):
    """Reads the profile pictures that are new or changed, and learns breast size again when they or the measurements
    changed. Part of Update performer gallery, with Visual search on (its model describes the pictures)."""
    body = Body(root)
    known = body.pictures()
    read = [p for p in performers if p.get("gender") not in NOT_READ]
    wanted = {str(pid): url for _, pid, _, url in stashnet_gallery.local_profile_pictures(read)}
    pictures = {pid: known[pid] for pid, url in wanted.items() if pid in known and known[pid][0] == url}
    kept = len(pictures)
    failed = read_pictures(stash, body, pictures, {pid: url for pid, url in wanted.items() if pid not in pictures})
    if kept != len(known) or len(pictures) != kept:
        body.save(pictures)
    learn_sizes(stash, body, pictures)
    return {"pictures": len(pictures), "failed": failed}


def read_pictures(stash, body, pictures, wanted):
    """Adds the `wanted` {performer id: picture url} to `pictures`, saving as it goes. Returns how many failed; those
    are tried again next time, a picture that can't be read isn't until it changes."""
    def read(entry):
        pid, url = entry
        try:
            return pid, url, picture_vector(stash.get(url)), None
        except stashnet_frames.Unreadable:
            return pid, url, None, None
        except Exception as e:
            return pid, url, None, e

    failed, saved = 0, time.time()
    with core.ThreadPoolExecutor(core.WORKERS) as pool:
        for pid, url, vector, error in pool.map(read, wanted.items()):
            if error:
                failed += 1
                core.log("w", f"body: performer {pid}: {error}")
                continue
            pictures[pid] = (url, vector)
            if time.time() - saved >= core.SAVE_SECONDS:
                body.save(pictures)
                saved = time.time()
    return failed


def learn_sizes(stash, body, pictures):
    """Learns breast size from the performers with measurements, and guesses it for everyone with a picture."""
    listed = {str(p["id"]): measured(p["measurements"])[0] for p in stash.query(
        "{ findPerformers(filter: {per_page: -1}) { performers { id measurements } } }")["findPerformers"]["performers"]}
    seen = {pid: vector for pid, (_, vector) in pictures.items() if vector is not None}
    teach = [pid for pid in seen if listed.get(pid) is not None]
    stamp = hashlib.blake2b(json.dumps([[pid, pictures[pid][0], listed.get(pid)] for pid in sorted(seen)]).encode(),
                            digest_size=16).hexdigest()
    if body.manifest.get("stamp") == stamp:
        return
    match, error = 0.0, None
    if len(teach) >= MIN_MEASURED:
        vectors, sizes = core.np.asarray([seen[pid] for pid in teach], core.np.float32), [listed[pid] for pid in teach]
        match, error = trust(vectors, sizes)
        weights = learn(vectors, sizes)
        guesses = guess(weights, core.np.asarray(list(seen.values()), core.np.float32))
        body.write("size.f32", weights.astype("<f4").tobytes())
        body.write("sizes.json", json.dumps({pid: round(float(size), 2) for pid, size in zip(seen, guesses)}).encode())
        core.log("i", f"body: breast size learned from {len(teach)} measured performers, off by {error:.2f} cups on average "
                 f"(match {match:.2f}{'' if match >= MIN_MATCH else ', too little to use'})")
    body.manifest = {**body.manifest, "stamp": stamp, "measured": len(teach), "match": round(match, 3),
                     "error": None if error is None else round(error, 3)}
    body.write(core.MANIFEST, json.dumps(body.manifest).encode())
