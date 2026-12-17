"""Lookalikes: your performers, and people of your performer indexes, who look most like someone (the lookalikes mode):
one of your performers, the person in a scene or an image, or in a picture a plugin sends. The face is compared by the
average in the people index, the rest by the fields in Stash, with breast size guessed from the profile picture where no
measurements are listed (stashnet_body).

Ethnicity, height and age say who is a candidate; the face then ranks them, and the body shifts them. Tuned on a library
of 1,445 faces: by face alone 22% of the best 12 have another ethnicity, with these 4%, and 7 in 10 of them stay.
"""

import base64
import collections
import datetime

import stashnet_body as body
import stashnet_core as core
import stashnet_gallery
import stashnet_identify

LIMIT = 24
BY = ("both", "face", "profile")

# How alike two average faces are: 1 pair in 1,000 of one gender passes 0.29, 1 in 100 passes 0.21. With ALIKE at 0.23 a
# typical performer gets 4 people and 1 in 6 gets nobody; at 0.2 it was 10, weak ones among them
VERY, ALIKE, SAME_PERSON = 0.3, 0.23, 0.5
FITS = 0.6  # the least of a face's score the main traits may leave: three unknown ones pass, another ethnicity doesn't
UNKNOWN = 0.85  # what a main trait that isn't known for both leaves
GUESSED = 0.5  # how much a guessed breast size counts, against a listed one

# near: as good as the same; far: nothing alike; said: named as a reason up to here. off: what a trait that clearly
# differs leaves of the face's score. Main traits decide who fits; the others only move people up or down
Trait = collections.namedtuple("Trait", "near far said off main weight", defaults=(None, None, None, 1.0, False, 1))
TRAITS = {
    "ethnicity": Trait(off=0.4, main=True, weight=3),
    "height": Trait(4, 20, 5.5, 0.4, True, 3),  # cm
    "age": Trait(4, 25, 5.5, 0.4, True, 3),  # years
    "bust": Trait(0.5, 4, 0.5, 0.75, weight=2),  # cups
    "body": Trait(0.7, 4, 1.0, 0.75, weight=2),  # inches, averaged over bust, waist and hips
    "hair": Trait(),
    "eyes": Trait(),
    "fake": Trait(),
}
SPELLINGS = {"brown": "brunette", "blond": "blonde", "gray": "grey", "augmented": "fake", "enhanced": "fake"}
SAYS_NOTHING = {"", "various", "other", "unknown", "n/a", "na"}
FIELDS = "id gender birthdate ethnicity height_cm hair_color eye_color fake_tits measurements"


def word(value, spellings=None):
    text = str(value or "").strip().lower()
    return None if text in SAYS_NOTHING else (spellings or {}).get(text, text)


def years(date):
    """A birthdate as a year with its fraction, None when it isn't one."""
    try:
        born = datetime.date.fromisoformat(str(date or "")[:10])
    except ValueError:
        return None
    return born.toordinal() / 365.25


def traits_of(performer, guesses):
    """A performer's traits as they're compared, None where Stash says nothing; `guessed` when bust is a guess."""
    size, shape = body.measured(performer.get("measurements"))
    guess = guesses.get(str(performer["id"])) if size is None else None
    return {"ethnicity": word(performer.get("ethnicity")), "height": performer.get("height_cm") or None,
            "age": years(performer.get("birthdate")), "bust": guess if size is None else size, "body": shape,
            "hair": word(performer.get("hair_color"), SPELLINGS), "eyes": word(performer.get("eye_color"), {"gray": "grey"}),
            "fake": word(performer.get("fake_tits"), SPELLINGS), "guessed": guess is not None}


NOTHING = {**dict.fromkeys(TRAITS), "guessed": False}


def overlap(a, b):
    """Ethnicities whose faces overlap: as groups, Latin and Caucasian faces hardly differ and mixed can be any, while
    two others clearly do. Half a fit, so the face still decides."""
    return "mixed" in (a, b) or {a, b} == {"caucasian", "latin"}


def compare(name, mine, theirs):
    """(fit 0 to 1, or None when one of them lacks it; the reason to name, or None) of one trait of two people."""
    trait, a, b = TRAITS[name], mine[name], theirs[name]
    if a is None or b is None:
        return None, None
    if trait.near is None:
        if a == b:
            return 1.0, {"trait": name, "value": b}
        return (0.5 if name == "ethnicity" and overlap(a, b) else 0.0), None
    if name == "body":
        signed = apart = sum(abs(x - y) for x, y in zip(a, b)) / len(a)
    else:
        signed = b - a
        apart = abs(signed)
    fit = min(1.0, max(0.0, 1 - (apart - trait.near) / (trait.far - trait.near)))
    if apart > trait.said:
        return fit, None
    reason = {"trait": name, "apart": round(signed, 1)}
    return fit, {**reason, "guessed": True} if name == "bust" and (mine["guessed"] or theirs["guessed"]) else reason


def judge(mine, theirs, face, by, used):
    """{score, face, same, why} of one person, or None when they're no lookalike. By face: a similar one. By profile:
    every main trait both have fits. Both: a similar face on someone who fits, or a very similar one on anyone,
    further down the less they fit."""
    gate, shape, extra, points, most, fits = 1.0, 1.0, 0, 0.0, 0, True
    why = [{"trait": "face", "very": face >= VERY}] if by != "profile" and face >= ALIKE else []
    for name in used if by != "face" else ():
        trait, (fit, reason) = TRAITS[name], compare(name, mine, theirs)
        sure = GUESSED if name == "bust" and (mine["guessed"] or theirs["guessed"]) else 1.0
        most += trait.weight
        points += trait.weight * sure * (fit or 0)
        left = 1 - (1 - trait.off) * (1 - fit) * sure if fit is not None else UNKNOWN if trait.main else 1.0
        if trait.main:
            gate, fits = gate * left, fits and reason is not None
        else:
            shape *= left
            extra += trait.near is None and fit == 1
        if reason:
            why.append(reason)
    profile = points / most if most else 0.0
    same = by != "profile" and face >= SAME_PERSON
    alike = fits and bool(why) if by == "profile" else face >= ALIKE and (by == "face" or gate >= FITS or face >= VERY)
    likeness = min(1.0, max(0.0, (face - 0.05) / 0.35))
    score = {"face": face, "profile": profile, "both": min(1.0, 0.85 * likeness * gate * shape + 0.03 * extra + 0.05 * profile)}[by]
    return {"score": round(max(0.0, float(score)), 3), "face": None if by == "profile" else round(float(face), 3),
            "same": same, "alike": alike or same, "why": why}


class Someone:
    """Who lookalikes are looked for: their row of the people index (None for a picture), each person's face score, the
    pictures behind it, their traits, and for a picture which performer of yours it shows, when that's sure."""

    def __init__(self, row=None, scores=None, faces=0, traits=None, performer=None, box=None):
        self.row, self.scores, self.faces, self.performer, self.box = row, scores, faces, performer, box
        self.traits = traits or NOTHING


def clearest(frames, images):
    """(frame number, face) of the largest, surest face of the frames."""
    found = [(face[0][5] * max(face[0][4], 0) ** 0.5, n, face) for n, faces in enumerate(frames) for face in faces]
    _, n, face = max(found, key=lambda f: f[:2])
    return n, face


def guess_size(root, store, image, box):
    """The breast size of the person in a picture; None with Visual search off or its model not answering: the face is
    enough to answer with."""
    if not core.search_feature(root):
        return None
    try:
        return store.size_of(image, box)
    except Exception as e:
        core.log("w", f"lookalikes: the body isn't compared: {e}")
        return None


def in_picture(stash, args, item, index, store, root):
    """(Someone, None) for the largest face of the caller's picture, else the clearest of the item's frames, followed
    through the others; or (None, the problem)."""
    read, problem = stashnet_identify.read_identify_frames(stash, args, item)
    if problem:
        return None, problem
    current, frames, weights, images = read
    if not frames:
        return None, "unreadable"
    if args.get("image"):  # the picture on screen decides, not someone else in the frames around it
        images = [base64.b64decode(args["image"]), *images[1:]]
        n, face = clearest([current], images) if current else (0, None)
    else:
        n, face = clearest(frames, images) if any(frames) else (0, None)
    if face is None:
        return None, "no_face"
    _, track = stashnet_identify.face_tracks([face], frames[:n] + frames[n + 1:])[0]
    scores = index.score(track, [weights[n], *weights[:n], *weights[n + 1:]])
    best = max(index.local, key=lambda row: scores[row], default=None)
    known = str(index.local[best]) if best is not None and scores[best] >= SAME_PERSON else None
    traits = None
    if known:  # their average face says more than this picture
        scores = index.centroids @ core.np.asarray(index.centroids[best], core.np.float32)
    else:  # a performer of yours has their fields; of anyone else only the body is looked at
        size = guess_size(root, store, images[n], face[0])
        traits = {**NOTHING, "bust": size, "guessed": size is not None}
    return Someone(None, scores, sum(1 for faces in track if faces), traits, known, face[0][:4]), None


def profiles(stash, ids=None):
    """{performer id: Stash's fields} of `ids`, or of everyone."""
    if ids is None:
        return {str(p["id"]): p for p in stash.query(
            f"{{ findPerformers(filter: {{per_page: -1}}) {{ performers {{ {FIELDS} }} }} }}")["findPerformers"]["performers"]}
    if not ids:
        return {}
    wanted = ", ".join(str(int(pid)) for pid in sorted(ids, key=int))
    return {str(p["id"]): p for p in stash.query(
        f"{{ findPerformers(performer_ids: [{wanted}], filter: {{per_page: -1}}) {{ performers {{ {FIELDS} }} }} }}")[
            "findPerformers"]["performers"]}


def request(args):
    """The checked arguments: (item, by, traits, genders or None, limit, include)."""
    item, by = core.parse_item(args.get("item")), args.get("by") or "both"
    used, limit = args.get("traits"), int(args.get("limit") or LIMIT)
    if not args.get("image") and (item.get("type") not in ("performer", "scene", "image") or not str(item.get("id") or "").isdigit()):
        raise ValueError("lookalikes needs an item ({type: performer, scene or image, id}) or an image")
    if args.get("image") and item.get("type") == "performer":
        raise ValueError("lookalikes takes a performer or an image, not both")
    if by not in BY:
        raise ValueError(f"by is one of {', '.join(BY)}")
    used = list(TRAITS) if used is None else [str(t) for t in used]
    unknown = set(used) - set(TRAITS)
    if unknown:
        raise ValueError(f"unknown traits {', '.join(sorted(unknown))}: use {', '.join(TRAITS)}")
    if limit < 1:
        raise ValueError("limit is at least 1")
    genders = core.parse_genders(args["genders"]) if args.get("genders") is not None else None
    include = {str(i) for i in args.get("include") or [] if str(i).isdigit()}
    return item, by, [t for t in TRAITS if t in used], genders, limit, include


def lookalikes(conn, args):
    """{item | image, by?, traits?, genders?, limit?, include?} -> {problem, performer, faces, box, traits, performers:
    [{id, score, face, same, alike, why}], others: [a match as identify's, with faces, gender and same]}, the most alike
    first. An item is a performer, or a scene or image whose clearest face is taken. Asks the ML server only for a
    picture, a scene or an image."""
    item, by, used, genders, limit, include = request(args)
    root = core.data_dir(conn)
    stash, store = core.Stash(conn), body.Body(root)
    mine = str(item["id"]) if item.get("type") == "performer" else None

    def answer(problem, someone=None, performers=(), others=()):
        someone = someone or Someone(performer=mine)
        return {"problem": problem, "performer": someone.performer, "faces": someone.faces, "box": someone.box,
                "traits": [name for name in TRAITS if someone.traits[name] is not None],
                "performers": list(performers), "others": list(others)}

    index = None
    if by == "profile" and mine:
        someone = Someone(performer=mine)
    else:
        index = stashnet_gallery.load_index(stash, stashnet_gallery.Gallery(conn))
        if index is None:
            return answer("gallery_empty")
        if mine:
            row = next((row for row, local_id in index.local.items() if str(local_id) == mine), None)
            if row is None:
                return answer("not_learned")
            scores = index.centroids @ core.np.asarray(index.centroids[row], core.np.float32)
            someone = Someone(row, scores, index.person(row)["faces"], performer=mine)
        else:
            someone, problem = in_picture(stash, args, item, index, store, root)
            if problem:
                return answer(problem)
        if genders is None:
            genders = default_genders(index, someone)
    others, added = ([], {}) if by == "profile" else outside(stash, index, someone, genders, limit)
    faces = {} if by == "profile" else {
        **added, **{str(local_id): float(someone.scores[row]) for row, local_id in index.local.items()}}
    wanted = None if by == "profile" else {
        pid for pid, score in faces.items() if score >= ALIKE and pid.isdigit()} | include | ({someone.performer} - {None})
    found, guesses = profiles(stash, wanted), store.sizes()
    if someone.performer in found:
        shown = found.pop(someone.performer)
        someone.traits = traits_of(shown, guesses)
        if genders is None and shown.get("gender"):
            genders = {shown["gender"]}
    mine_used = [name for name in used if someone.traits[name] is not None]
    performers = []
    for pid, performer in found.items():
        if genders and performer.get("gender") and performer["gender"] not in genders and pid not in include:
            continue
        judged = judge(someone.traits, traits_of(performer, guesses), faces.get(pid, 0.0), by, mine_used)
        if judged["alike"] or pid in include:
            performers.append({"id": pid, **judged})
    performers.sort(key=lambda p: (not p["same"], -p["score"]))
    return answer(None, someone, [p for n, p in enumerate(performers) if n < limit or p["id"] in include], others)


def default_genders(index, someone):
    """The gender of the performer lookalikes are looked for, else the Suggest genders setting."""
    row = next((row for row, local_id in index.local.items() if str(local_id) == someone.performer), None)
    gender = index.person(row).get("gender") if row is not None else None
    return {gender} if gender else core.SUGGEST_GENDERS


def outside(stash, index, someone, genders, limit):
    """(people of the performer indexes with a very similar face who aren't in your Stash, {id: face score} of the ones
    who were added to it since the index was built)."""
    scores = someone.scores.copy()
    if index.local:
        scores[list(index.local)] = -2.0  # below any likeness: yours are answered on their own
    found = [{**stashnet_identify.match_entry(score, person), "faces": person["faces"], "gender": person.get("gender"),
              "same": score >= SAME_PERSON} for score, person in index.top(scores, (), VERY, limit, genders)]
    others, added = [], {}
    for match in stashnet_identify.relink(stash, found):
        if match["local"]:
            added[match["id"]] = match["score"]
        else:
            others.append(match)
    return others, added
