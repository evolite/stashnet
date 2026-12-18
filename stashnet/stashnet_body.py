"""Breast size and body of your performers: read from the measurements in Stash, and breast size guessed for those
without any from their profile picture and the scene frames and images StashNet recognised them in. The search model
describes each picture, whole and from the shoulders down; what in that says breast size ships with StashNet
(stashnet_body.json, weights learned from the profile pictures of women with listed measurements), so nothing is
learned on your machine. Made by the tests repo's train_body.py.

Guessing performers it hadn't learned from, of a library of 776 measured performers: rank correlation 0.61 with the
listed size, off by 1.1 cups. Enough for small, medium or large, not for a cup. The rest of a body can't be told this
way: rank correlation 0.2 for waist and hips, 0.15 for height. Nor does learning what one person's pictures share find
bodies with like measurements (4 to 5% closer than chance), so bodies are compared by their measurements alone.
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
NOT_READ = {"MALE", "TRANSGENDER_MALE"}
# The shipped weights; with them how plainly the part below the face shows breasts, as the search model reads some
# words (`shows` against `hides`): a picture that shows them less than `shown` gets no guess (the lowest quarter of
# the pictures learned from); for the rest guesses follow the listed size better (0.64 against 0.59 for all of them)
MODEL = os.path.join(os.path.dirname(os.path.abspath(__file__)), "stashnet_body.json")
# A performer's size is guessed from her profile picture and up to FRAMES scene frames and images StashNet recognised
# her face in (the gallery's), each weighted by how plainly it shows (exp(SHOWING_WEIGHT × showing)). Learning stays
# with the profile pictures: more pictures per woman don't teach it better. Guessing from 4 to 5 posed pictures of a woman follows her
# listed size far better than from one (rank correlation 0.78 against 0.68, 271 measured women). On 587 measured
# performers of a library: 0.657 from the profile picture, 0.668 with images, 0.674 with scene frames too, and scene
# frames give 75 more of them a guess (most images show too little below the face)
FRAMES = 8
SIZES_FORMAT = 2  # sizes.json: {id: [size, pictures]}; bump to guess again on the next update
SAME_FACE = 0.5  # the face in an image that is hers: at least this alike to the one the gallery learned
SHOWING_WEIGHT = 4.0
CUPS = {"AAA": 0.25, "AA": 0.5, "DD": 5, "DDD": 6, "DDDD": 7, "FF": 6.5, "GG": 7.5}  # US, as stash-box lists them
# "32D-24-35", "D32-24-35", "36-24-35" (the bust itself), "32D", "32D (70D)"; also in cm. Read a part at a time:
# what's in brackets left out, the bra size, then waist and hips after the dashes
BRACKETS = re.compile(r"\([^)]*\)")
BRA = re.compile(r"([A-Za-z]{0,4})(\d{2,3})([A-Za-z]{0,4})")
INCHES = re.compile(r"\d{2,3}")
INCHES_UPTO = 54  # a band, waist or hips above it is in cm
CM = 2.54


# cups by the cup as a number (A is 1), in US and international (EU) sizes: US DD is EU E, US DDD is EU F
CUP_NAMES = ["AA", "A", "B", "C", "D", "DD", "DDD", "G", "H", "I", "J", "K"]
EU_CUP_NAMES = ["AA", "A", "B", "C", "D", "E", "F", "G", "H", "I", "J", "K"]


def cup_name(cups, names=CUP_NAMES):
    """The cup nearest a cup as a number, US by default: 3 is C, 5 DD, 6 DDD (EU: E, F)."""
    return names[min(len(names) - 1, max(0, int(cups + 0.5)))]


def bra_sizes(cups, band=None):
    """{us, eu} of a cup as a number at `band` (inches): (4, 32) is 32D and 70D, (7, 34) 34G and 75G, (5, 36) 36DD and
    80E. Without a band only the cup: a guess at a 32 band can't tell it."""
    eu_band = int(70 + (band - 32) / 2 * 5) if band else None
    return {"us": f"{band or ''}{cup_name(cups)}", "eu": f"{eu_band or ''}{cup_name(cups, EU_CUP_NAMES)}"}


def read_measurements(text):
    """(cup as a number or None, band in inches or the bust when there's no cup, waist, hips) of Stash's measurements,
    or None when they say nothing that can be read."""
    first, *rest = BRACKETS.sub("", text or "").split("-")
    found = BRA.match(first.replace(" ", ""))
    if not found:
        return None
    before, around, after = found.groups()
    waist, hips = (INCHES.match(part.strip()) for part in (rest + ["", ""])[:2])
    waist, hips = (waist.group(), hips.group()) if waist and hips else (None, None)
    letters, around = (after or before or "").upper(), int(around)
    cup = CUPS.get(letters) or (ord(letters) - ord("A") + 1 if len(letters) == 1 else None)
    if letters and not cup:
        return None
    if around > INCHES_UPTO:  # a band of 70 cm is a US 32, each 5 cm more the next one; a bust is just converted
        around = 32 + (around - 70) / 5 * 2 if cup else around / CM
    return cup, around, waist, hips


def bra(text):
    """(band in inches, cup as a number) of Stash's measurements as a bra size, whatever form it was written in: "75E"
    is (34, 5), "32D" (32, 4). None without a cup."""
    found = read_measurements(text)
    return (int(round(found[1] / 2) * 2), found[0]) if found and found[0] else None


def measured(text):
    """(breast size, body) of Stash's measurements, each None when they don't say. Breast size is the cup as a number, a
    band of 4 inches more counting for 2 cups as it does in bras; body is (bust, waist, hips) in inches."""
    found = read_measurements(text)
    if found is None:
        return None, None
    cup, around, waist, hips = found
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


def showing(vectors, shows, hides):
    """How plainly each picture's part below the face shows breasts: alike to the shipped `shows` words more than to `hides`."""
    below = core.np.asarray(vectors, core.np.float32)[:, -shows.shape[1]:]
    return (below @ shows.T).max(axis=1) - (below @ hides.T).max(axis=1)


def guess(weights, vectors):
    return vectors @ weights[:-1] + weights[-1]


_model = {}


def model():
    """The shipped weights {weights, shows, hides, shown, ...} as arrays, or None when they're for another search model."""
    if "loaded" not in _model:
        np, found = core.np, people.read_json(MODEL, {})
        _model["loaded"] = None if found.get("model") != core.CLIP_MODEL else {
            **found, **{name: np.asarray(found[name], np.float32) for name in ("weights", "shows", "hides")}}
    return _model["loaded"]


def guess_all(pictures):
    """{performer id: [breast size, pictures it's from]}, from each one's `pictures` {key: (url, vector)} that show
    enough, weighted by how plainly they show; {} without the shipped weights."""
    np, weights = core.np, model()
    keys = [key for key, (_, vector) in pictures.items() if vector is not None]
    if not weights or not keys:
        return {}
    seen = np.asarray([pictures[key][1] for key in keys], np.float32)
    how = showing(seen, weights["shows"], weights["hides"])
    by_performer = {}
    for key, size, plain in zip(keys, guess(weights["weights"], seen), how):
        if plain >= weights["shown"]:
            by_performer.setdefault(owner(key), []).append((float(size), float(np.exp(SHOWING_WEIGHT * plain))))
    return {pid: [round(sum(s * w for s, w in got) / sum(w for _, w in got), 2), len(got)] for pid, got in by_performer.items()}


class Body:
    """<data>/body/: what the search model saw in each profile picture and in up to FRAMES frames of each performer
    (rows.jsonl {id: picture key, url, seen}, vectors.f16 of the seen ones in that order) and each performer's guess
    from all of hers (sizes.json, {id: [size, pictures]}).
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
        """{picture key: (picture url, vector or None)}: a performer id for her profile picture, "<id>@<item>#<frame>"
        for a frame she's in"""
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

    def guesses(self):
        """{performer id: (breast size guessed from her pictures, how many of them)}. A size alone, as an
        older StashNet kept it, counts until the next update writes it again: (size, None)."""
        found = people.read_json(self.path("sizes.json"), {}) if self.manifest else {}
        return {pid: tuple(value) if isinstance(value, list) else (value, None) for pid, value in found.items()
                if isinstance(value, (list, int, float)) and not isinstance(value, bool)}

    def size_of(self, image, box):
        """The breast size guessed for the person whose face is at `box` in a picture, or None."""
        weights = model()
        vector = describe(image, box) if weights else None
        if vector is None or showing(vector[None], weights["shows"], weights["hides"])[0] < weights["shown"]:
            return None
        return float(guess(weights["weights"], vector))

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
    """Reads the pictures that are new or changed, and guesses breast size again when they changed. Part of Update
    performer gallery, with Visual search on (its model describes the pictures)."""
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
    guess_sizes(body, pictures)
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


def guess_sizes(body, pictures):
    """Guesses breast size for everyone with a picture that shows enough, when the pictures or the weights changed."""
    stamp = hashlib.blake2b(json.dumps([sorted((key, url) for key, (url, vector) in pictures.items() if vector is not None),
                                        (model() or {}).get("made"), SIZES_FORMAT]).encode(), digest_size=16).hexdigest()
    if body.manifest.get("stamp") == stamp:
        return
    guessed = guess_all(pictures)
    body.write("sizes.json", json.dumps(guessed).encode())
    body.manifest = {**body.manifest, "stamp": stamp, "guessed": len(guessed)}
    body.write(core.MANIFEST, json.dumps(body.manifest).encode())
    core.log("i", f"body: breast size guessed for {len(guessed)} of {len({owner(k) for k in pictures})} performers, "
             "from their pictures that show enough")
