"""Breast size and body of your performers: read from the measurements in Stash, and breast size guessed for those
without any from their profile picture and the scene frames and images StashNet recognised them in. The search model describes each
picture, whole and from the shoulders down; what in that says breast size is learned from the profile pictures of your
performers whose measurements Stash has, and from a training set when there is one (TRAIN).

On 776 measured performers, guessing ones it hadn't seen: rank correlation 0.60 with the listed size, off by 1.1 cups.
Enough for small, medium or large, not for a cup. The rest of a body can't be told this way: rank correlation 0.2 for
waist and hips, 0.15 for height. Nor does learning what one person's pictures share find bodies with like measurements
(4 to 5% closer than chance), so bodies are compared by their measurements alone.
"""

import hashlib
import json
import os
import re
import tempfile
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
MIN_MEASURED = 100  # fewer measured performers than this teach too little, without a training set
MIN_CHECKED = 30  # yours that a training set's guesses are checked against, at least
MIN_MATCH = 0.3  # how well guesses must follow the listed sizes (rank correlation) to be used
PULL = 3.0  # ridge: how hard the guess is pulled to the average
FOLDS = 5
NOT_READ = {"MALE", "TRANSGENDER_MALE"}
# How plainly the part below the face shows breasts, as the search model reads these words: a picture that shows them
# less than SHOWN of the pictures learned from (the lowest quarter) gets no guess. On 776 measured performers, guesses
# for the rest follow the listed size better: rank correlation 0.64 against 0.59 for all of them
SHOWS = ("a photo of a woman's breasts", "a woman's chest and cleavage", "topless woman")
HIDES = ("a photo of a face", "a photo of legs and feet", "an empty room", "a woman wearing a coat")
SHOWN = 0.25
# A performer's size is guessed from her profile picture and up to FRAMES scene frames and images StashNet recognised
# her face in (the gallery's), each weighted by how plainly it shows (exp(SHOWING_WEIGHT × showing)). Learning stays with the profile
# pictures: more pictures per woman don't teach it better. Guessing from 4 to 5 posed pictures of a woman follows her
# listed size far better than from one (rank correlation 0.78 against 0.68, 271 measured women). On 587 measured
# performers of a library: 0.657 from the profile picture, 0.668 with images, 0.674 with scene frames too, and scene
# frames give 75 more of them a guess (most images show too little below the face)
FRAMES = 8
SAME_FACE = 0.5  # the face in an image that is hers: at least this alike to the one the gallery learned
SHOWING_WEIGHT = 4.0
# a training set: women with measurements from elsewhere (<data>/body/train/: manifest.json {model, rules, count},
# sizes.json [breast size per picture], vectors.f16 as describe() gives them), learned from beside your own. It must
# have the sizes in their usual spread: 2,679 women drawn so took guesses for 776 measured performers from rank
# correlation 0.59 to 0.62 (0.61 on their own, none of yours), while 4,709 with as many of each size took it down to
# 0.57. More women than that add little: guesses are held back by what one picture shows, not by the model (a neural
# network or SVR does no better than ridge)
TRAIN = "train"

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


def words(texts):
    """The search model's vectors of `texts`, one row each."""
    entries = {"clip": {"textual": {"modelName": core.CLIP_MODEL}}}
    return core.np.stack([stashnet_ml.as_vector(stashnet_ml.ml_predict(entries, text=text)["clip"]) for text in texts])


def showing(vectors, shows, hides):
    """How plainly each picture's part below the face shows breasts: alike to SHOWS more than to HIDES."""
    below = core.np.asarray(vectors, core.np.float32)[:, -shows.shape[1]:]
    return (below @ shows.T).max(axis=1) - (below @ hides.T).max(axis=1)


def guess(weights, vectors):
    return vectors @ weights[:-1] + weights[-1]


def trust(vectors, sizes, extra=None):
    """(match, error): how guesses follow the listed sizes of performers they weren't learned from. `extra` (vectors,
    sizes) is always learned from too, never checked."""
    np = core.np
    x, y = np.asarray(vectors, np.float32), np.asarray(sizes, np.float32)
    more = (np.zeros((0, x.shape[1]), np.float32), np.zeros(0, np.float32)) if extra is None else extra
    fold, guessed = np.random.default_rng(0).permutation(len(y)) % FOLDS, np.zeros(len(y), np.float32)
    for k in range(FOLDS):
        guessed[fold == k] = guess(learn(np.concatenate([x[fold != k], more[0]]), np.concatenate([y[fold != k], more[1]])), x[fold == k])
    if guessed.std() == 0 or y.std() == 0:
        return 0.0, float(np.abs(guessed - y).mean())
    order = [np.argsort(np.argsort(v, kind="stable")) for v in (guessed, y)]
    return float(np.corrcoef(*order)[0, 1]), float(np.abs(guessed - y).mean())


class Body:
    """<data>/body/: what the search model saw in each profile picture and in up to FRAMES frames of each performer
    (rows.jsonl {id: picture key, url, seen}, vectors.f16 of the seen ones in that order), the weights learned from the
    profile pictures (size.f32) and each performer's guess from all of hers (sizes.json).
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
        """{picture key: (picture url, vector or None)}: a performer id for her profile picture, "<id>@image:<id>" for an image"""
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
        if vector is None:
            return None
        shows, hides = (core.np.asarray(self.manifest[name], core.np.float32) for name in ("shows", "hides"))
        if showing(vector[None], shows, hides)[0] < self.manifest["shown"]:
            return None
        return float(guess(core.np.fromfile(self.path("size.f32"), "<f4"), vector))

    def training_set(self):
        """(vectors, sizes, its manifest) of the training set in train/, or None without a usable one."""
        folder = os.path.join(self.dir, TRAIN)
        manifest = people.read_json(os.path.join(folder, core.MANIFEST), {})
        if manifest.get("model") != core.CLIP_MODEL or manifest.get("rules") != RULES or not manifest.get("count"):
            return None
        try:
            sizes = core.np.asarray(people.read_json(os.path.join(folder, "sizes.json"), []), core.np.float32)
            vectors = core.np.fromfile(os.path.join(folder, "vectors.f16"), "<f2").astype(core.np.float32)
            return vectors.reshape(len(sizes), -1), sizes, manifest
        except ValueError:
            return None


def gallery_frames(gallery, read):
    """{"<performer id>@<scene or image>:<id>#<frame>": her face there} for up to FRAMES of each of `read`'s
    performers, from the frames the gallery learned her face in."""
    ids, found, count = {str(p["id"]) for p in read}, {}, {}
    for row, emb in gallery.embeddings() if gallery else ():
        pid = str(row["id"])
        if pid in ids and row.get("source") == "mined" and count.get(pid, 0) < FRAMES:
            found[f"{pid}@{row['key'].rsplit(':', 1)[0]}"] = emb
            count[pid] = count.get(pid, 0) + 1
    return found


def owner(key):
    """The performer a picture key belongs to: her id, or "<id>@<item>#<frame>" for a frame she's in."""
    return key.split("@", 1)[0]


def refresh(stash, root, performers, gallery=None):
    """Reads the profile pictures that are new or changed, and learns breast size again when they or the measurements
    changed. Part of Update performer gallery, with Visual search on (its model describes the pictures)."""
    body = Body(root)
    known = body.pictures()
    read = [p for p in performers if p.get("gender") not in NOT_READ]
    wanted = {str(pid): url for _, pid, _, url in stashnet_gallery.local_profile_pictures(read)}
    faces = gallery_frames(gallery, read)
    wanted.update({key: key.split("@", 1)[1] for key in faces})
    pictures = {key: known[key] for key, url in wanted.items() if key in known and known[key][0] == url}
    kept = len(pictures)
    failed = read_pictures(stash, body, pictures, {key: url for key, url in wanted.items() if key not in pictures}, faces)
    if kept != len(known) or len(pictures) != kept:
        body.save(pictures)
    learn_sizes(stash, body, pictures)
    return {"pictures": len(pictures), "failed": failed}


def frame_picture(stash, item):
    """One frame the gallery learned a face in ("scene:<id>#<n>", "image:<id>#<n>"), found again as mining found it
    (core.tagged_fields' frames, the same order), or None when the item is gone."""
    kind, rest = item.split(":", 1)
    item_id, index = rest.split("#", 1)
    fields, field, _, frames_of = core.tagged_fields()[kind]
    found = stash.query(f"{{ find{kind.title()}(id: {item_id}) {{ {fields} }} }}")[f"find{kind.title()}"]
    if not found or not found.get(field):
        return None
    frames = frames_of(found, found[field][0])
    if int(index) >= len(frames):
        return None
    path, at = frames[int(index)]
    if isinstance(at, core.PreviewAt):
        f = tempfile.NamedTemporaryFile(suffix=".mp4", delete=False)  # closed first: Windows can't open it twice
        try:
            with f:
                f.write(stash.get(path))
            return stashnet_frames.extract_frame(f.name, round(stashnet_frames.video_length(f.name) * at, 2))
        finally:
            os.remove(f.name)
    if path.startswith(("http://", "https://")):
        return stashnet_frames.as_picture(stash.get(path))
    return stashnet_frames.extract_frame(path, at)


def frame_vector(stash, item, face):
    """describe() of a frame she's in, by the face in it most alike to `face`; None when none is (the item changed)."""
    image = frame_picture(stash, item)
    if image is None:
        return None
    faces = stashnet_ml.ml_faces(image, MIN_FACE_SCORE)
    box, emb = max(faces, key=lambda f: float(core.np.dot(f[1], face)), default=(None, None))
    return describe(image, box) if box is not None and float(core.np.dot(emb, face)) >= SAME_FACE else None


def read_pictures(stash, body, pictures, wanted, faces=None):
    """Adds the `wanted` {picture key: url} to `pictures`, saving as it goes; a frame's key has her face in `faces`.
    Returns how many failed; those are tried again next time, a picture that can't be read isn't until it changes."""
    def read(entry):
        pid, url = entry
        try:
            if "@" in pid:
                return pid, url, frame_vector(stash, url, faces[pid]), None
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
    """Learns breast size from the performers with measurements, and a training set when there is one, and guesses it
    for everyone with a picture that shows enough of them."""
    np = core.np
    listed = {str(p["id"]): measured(p["measurements"])[0] for p in stash.query(
        "{ findPerformers(filter: {per_page: -1}) { performers { id measurements } } }")["findPerformers"]["performers"]}
    seen = {key: vector for key, (_, vector) in pictures.items() if vector is not None}
    teach = [pid for pid in seen if "@" not in pid and listed.get(pid) is not None]
    extra = body.training_set()
    stamp = hashlib.blake2b(json.dumps([[[pid, pictures[pid][0], listed.get(pid)] for pid in sorted(seen)],
                                        extra and extra[2]]).encode(), digest_size=16).hexdigest()
    if body.manifest.get("stamp") == stamp:
        return
    vectors = np.asarray([seen[pid] for pid in teach], np.float32).reshape(len(teach), -1)
    sizes = np.asarray([listed[pid] for pid in teach], np.float32)
    match, error, learned = 0.0, None, {}
    if extra and len(teach) >= MIN_CHECKED:  # checked on yours, which it may differ from
        match, error = trust(vectors, sizes, extra[:2])
    elif extra:
        match, error = trust(*extra[:2])
    elif len(teach) >= MIN_MEASURED:
        match, error = trust(vectors, sizes)
    if extra or len(teach) >= MIN_MEASURED:
        everyone = [np.concatenate([vectors, extra[0]]), np.concatenate([sizes, extra[1]])] if extra else [vectors, sizes]
        weights = learn(*everyone)
        shows, hides = words(SHOWS), words(HIDES)
        shown = float(np.quantile(showing(everyone[0], shows, hides), SHOWN))
        keys = list(seen)
        all_seen = np.asarray([seen[key] for key in keys], np.float32).reshape(len(keys), -1)
        shows_how = showing(all_seen, shows, hides) if keys else np.zeros(0, np.float32)
        guesses = guess(weights, all_seen) if keys else np.zeros(0, np.float32)
        by_performer = {}
        for key, size, how in zip(keys, guesses, shows_how):
            if how >= shown:
                by_performer.setdefault(owner(key), []).append((float(size), float(np.exp(SHOWING_WEIGHT * how))))
        guessed = {pid: round(sum(s * w for s, w in got) / sum(w for _, w in got), 2) for pid, got in by_performer.items()}
        body.write("size.f32", weights.astype("<f4").tobytes())
        body.write("sizes.json", json.dumps(guessed).encode())
        learned = {"shows": shows.round(5).tolist(), "hides": hides.round(5).tolist(), "shown": round(shown, 5)}
        source = f"{len(teach)} measured performers" + (f" and a training set of {len(extra[1])}" if extra else "")
        core.log("i", f"body: breast size learned from {source}, off by {error:.2f} cups on average (match {match:.2f}"
                 f"{'' if match >= MIN_MATCH else ', too little to use'}); {len(guessed)} of {len({owner(k) for k in keys})} performers have a picture that shows enough to guess")
    body.manifest = {**{k: v for k, v in body.manifest.items() if k not in ("shows", "hides", "shown")}, **learned,
                     "stamp": stamp, "measured": len(teach), "trained": len(extra[1]) if extra else 0,
                     "match": round(match, 3), "error": None if error is None else round(error, 3)}
    body.write(core.MANIFEST, json.dumps(body.manifest).encode())
