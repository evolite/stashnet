"""The performer mode: what is known of someone, and who matches them best (Same type): your performers, and people of
your performer indexes. Someone is one of your performers, the person in a scene or an image, or in a picture a plugin
sends. They needn't look alike: the
face is one trait of several, and can be left out. The face is compared by the average in the people index, the rest by the fields in Stash, with breast size guessed from their pictures where no
measurements are listed (stashnet_body).

Hard facts come first: someone of another ethnicity, height, age or breast size is never compared further. Similarity
(the face, then body, hair and eyes) ranks who is left.
"""

import base64
import collections
import datetime

import stashnet_body as body
import stashnet_core as core
import stashnet_gallery
import stashnet_identify

LIMIT = 24

# How alike two average faces are: 1 pair in 1,000 of one gender passes 0.29, 1 in 100 passes 0.21
VERY, ALIKE, SAME_PERSON = 0.3, 0.2, 0.5
UNKNOWN = 0.85  # what a fact that isn't known for both leaves of the score
GUESSED = 0.5  # how much a guessed breast size counts, against a listed one
GUESS_SLACK = 1  # cups more that a guessed one may be apart

# limit: a hard fact, and how far apart two people may be in it (0: the same). near: as good as the same; far: nothing
# alike; said: close enough to count as shared when only the profile ranks them. off: what nothing alike leaves of the score. With these limits and ALIKE, on a
# library of 1,445 faces, a typical performer gets 3 people, 1 in 10 gets more than 10 and 1 in 7 nobody
Trait = collections.namedtuple("Trait", "limit near far said off weight", defaults=(None, None, None, None, 1.0, 1))
TRAITS = {
    "ethnicity": Trait(limit=0, weight=3),
    "height": Trait(8, 4, 20, 5.5, 0.4, 3),  # cm
    "age": Trait(8, 4, 25, 5.5, 0.4, 3),  # years
    "bust": Trait(2, 0.5, 4, 0.5, 0.75, 2),  # cups
    "body": Trait(None, 0.7, 4, 1.0, 0.75, 2),  # inches, averaged over bust, waist and hips
    "hair": Trait(),
    "eyes": Trait(),
    "fake": Trait(),
}
FACTS = [name for name, trait in TRAITS.items() if trait.limit is not None]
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
    """A performer's traits as they're compared, None where Stash says nothing; `guessed` when bust is a guess, from
    `pictures` of hers ({id: (size, pictures)} body.Body.guesses)."""
    size, shape = body.measured(performer.get("measurements"))
    guess, pictures = guesses.get(str(performer["id"]), (None, None)) if size is None else (None, None)
    return {"ethnicity": word(performer.get("ethnicity")), "height": performer.get("height_cm") or None,
            "age": years(performer.get("birthdate")), "bust": guess if size is None else size, "body": shape,
            "hair": word(performer.get("hair_color"), SPELLINGS), "eyes": word(performer.get("eye_color"), {"gray": "grey"}),
            "fake": word(performer.get("fake_tits"), SPELLINGS), "guessed": guess is not None, "pictures": pictures,
            "bra": body.bra(performer.get("measurements")) if size is not None else None}


NOTHING = {**dict.fromkeys(TRAITS), "guessed": False, "pictures": None, "bra": None}


def facts(traits):
    """What is known of the person asked about, as the answer gives it: age in years, bust in cups with how it's known,
    body as (bust, waist, hips) in inches."""
    known = {name: traits[name] for name in TRAITS if traits[name] is not None}
    if "age" in known:
        known["age"] = int(datetime.date.today().toordinal() / 365.25 - known["age"])
    if "bust" in known:  # US and EU sizes: Stash's band and cup, or for a guess the cup at a 32 band
        band, cup = traits["bra"] or (None, known["bust"])
        known["bust"] = {"cups": round(float(known["bust"]), 1), **body.bra_sizes(cup, band),
                         "guessed": traits["guessed"],
                         **({"pictures": traits["pictures"]} if traits["guessed"] and traits["pictures"] else {})}
    if "body" in known:
        known["body"] = [round(float(x), 1) for x in known["body"]]
    return known


def matches(mine, theirs, used):
    """Whether someone may be compared at all: no hard fact of `used` differs, and at least half of those known of `mine`
    are known of them too."""
    facts, shared = [name for name in FACTS if name in used and mine[name] is not None], 0
    for name in facts:
        a, b = mine[name], theirs[name]
        if b is None:
            continue
        shared += 1
        slack = GUESS_SLACK if guessed(name, mine, theirs) else 0
        if (a != b) if TRAITS[name].near is None else abs(a - b) > TRAITS[name].limit + slack:
            return False
    return shared * 2 >= len(facts)


def compare(name, mine, theirs):
    """(fit 0 to 1, or None when one of them lacks it; the reason to name, with its match, or None when nothing of it
    is shared; whether they're close in it) of one trait of two people."""
    trait, a, b = TRAITS[name], mine[name], theirs[name]
    if a is None or b is None:
        return None, None, False
    if trait.near is None:
        if a == b:
            return 1.0, {"trait": name, "value": b, "match": 1.0}, True
        return 0.0, None, False
    signed, apart = _apart(name, a, b)
    fit = min(1.0, max(0.0, 1 - (apart - trait.near) / (trait.far - trait.near)))
    if not fit:
        return fit, None, False
    reason = {"trait": name, "apart": round(signed, 1), "match": round(fit, 2)}
    if guessed(name, mine, theirs):  # how sure: the fewer pictures of the guessed one(s)
        counts = [t["pictures"] for t in (mine, theirs) if t["guessed"] and t["pictures"]]
        reason.update(guessed=True, **({"pictures": min(counts)} if counts else {}))
    return fit, reason, apart <= trait.said


def _apart(name, a, b):
    """(theirs minus mine, how far apart) in one trait: for body the inches between bust, waist and hips on average."""
    if name == "body":
        apart = sum(abs(x - y) for x, y in zip(a, b)) / len(a)
        return apart, apart
    signed = a - b if name == "age" else b - a  # age is kept as the year born: older is born earlier
    return signed, abs(signed)


def guessed(name, mine, theirs):
    """Whether `name` is breast size and either one's is guessed."""
    return name == "bust" and (mine["guessed"] or theirs["guessed"])


def judge(mine, theirs, face, by, used):
    """{score, same, alike, why} of one person. Alike: the hard facts match (matches) and, except by profile, the face
    is similar. `by` says what ranks them: the face and the profile, or the profile."""
    likeness = min(1.0, max(0.0, (face - 0.05) / 0.35))
    why = [{"trait": "face", "match": round(float(likeness), 2)}] if by != "profile" and face >= ALIKE else []
    profile, left, extra, close, reasons = _profile(mine, theirs, used)
    why += reasons
    alike = matches(mine, theirs, used) and (close if by == "profile" else face >= ALIKE)
    score = profile if by == "profile" else min(1.0, 0.85 * likeness * left + 0.03 * extra + 0.05 * profile)
    return {"score": round(max(0.0, float(score)), 3), "same": by != "profile" and face >= SAME_PERSON, "alike": alike,
            "why": why}


def _profile(mine, theirs, used):
    """(how well the profiles fit 0 to 1, what's left of the face score after the traits that differ, how many
    must-be-the-same traits are, whether they're close in any, the reasons) of two people in the `used` traits."""
    left, extra, points, most, close, why = 1.0, 0, 0.0, 0, False, []
    for name in used:
        trait, (fit, reason, near) = TRAITS[name], compare(name, mine, theirs)
        close = close or near
        sure = GUESSED if guessed(name, mine, theirs) else 1.0
        most += trait.weight
        points += trait.weight * sure * (fit or 0)
        if fit is not None:
            left *= 1 - (1 - trait.off) * (1 - fit) * sure
        elif trait.limit is not None:
            left *= UNKNOWN
        extra += trait.limit is None and trait.near is None and fit == 1
        if reason:
            why.append(reason)
    return (points / most if most else 0.0), left, extra, close, why


class Someone:
    """Who matches are looked for: their row of the people index (None for a picture), each person's face score,
    their traits, and for a picture which performer of yours it shows, when that's sure."""

    def __init__(self, row=None, scores=None, traits=None, performer=None, box=None):
        self.row, self.scores, self.performer, self.box = row, scores, performer, box
        self.traits = traits or NOTHING


def clearest(frames):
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
        core.log("w", f"performer: the body isn't compared: {e}")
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
        n, face = clearest([current]) if current else (0, None)
    else:
        n, face = clearest(frames) if any(frames) else (0, None)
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
        traits = {**NOTHING, "bust": size, "guessed": size is not None, "pictures": 1 if size is not None else None}
    return Someone(None, scores, traits, known, face[0][:4]), None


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
    """The checked arguments: (item, by: both or profile, traits but the face, genders or None, limit)."""
    item = core.parse_item(args.get("item"))
    used = args.get("traits")
    limit = LIMIT if args.get("limit") is None else int(args["limit"])
    if not args.get("image") and (item.get("type") not in ("performer", "scene", "image") or not str(item.get("id") or "").isdigit()):
        raise ValueError("performer needs an item ({type: performer, scene or image, id}, or its Stash link) or an image")
    if args.get("image") and item.get("type") == "performer":
        raise ValueError("performer takes a performer or an image, not both")
    for gone, instead in (("by", "put face in traits, or leave it out"), ("include", "a plugin keeps the user's says itself")):
        if gone in args:
            raise ValueError(f"performer doesn't take {gone}: {instead}")
    used = ["face", *TRAITS] if used is None else [str(t) for t in used]
    unknown = set(used) - {"face", *TRAITS}
    if unknown:
        raise ValueError(f"unknown traits {', '.join(sorted(unknown))}: use face, {', '.join(TRAITS)}")
    if limit < 0:
        raise ValueError("limit is 0 (only the facts) or more")
    genders = core.parse_genders(args["genders"]) if args.get("genders") is not None else None
    return item, "both" if "face" in used else "profile", [t for t in TRAITS if t in used], genders, limit


def of_performer(args):
    return not args.get("image") and core.parse_item(args.get("item")).get("type") == "performer"


def facts_only(args):
    """Whether only a performer's facts are asked for (limit 0): Stash and the stored guesses, no numpy, no ML."""
    return of_performer(args) and args.get("limit") is not None and str(args["limit"]) == "0"


def by_profile(args):
    """Whether performer compares only what Stash says, which needs no feature: facts only, or no face asked for."""
    used = args.get("traits")
    return of_performer(args) and (facts_only(args) or (used is not None and "face" not in used))


def performer(conn, args):
    """{item | image, traits?, genders?, limit?} -> {problem, performer, box, facts, matches: [{id, score, same, why:
    [{trait, match, ...}]}], others: [a match as identify's, with same]}: what is known of someone, and who matches
    them best, best first. Someone is a performer, or the clearest face of a scene, an image or a picture. Without
    `face` in traits what Stash says ranks them; with limit 0 only the facts are answered. Asks the ML server only for
    a picture, a scene or an image."""
    item, by, used, genders, limit = request(args)
    root = core.data_dir(conn)
    stash, store = core.Stash(conn), body.Body(root)
    guesses = store.guesses()
    mine, shown = asked_performer(stash, item)

    def answer(problem, someone=None, matches=(), others=()):
        someone = someone or Someone(performer=mine, traits=traits_of(shown, guesses) if shown else None)
        return {"problem": problem, "performer": someone.performer, "box": someone.box, "facts": facts(someone.traits),
                "matches": list(matches), "others": list(others)}

    if mine and not limit:
        return answer(None)
    someone, index, problem = looked_for(conn, stash, args, item, by, mine, (store, root))
    if problem:
        return answer(problem)
    if genders is None and index is not None:
        genders = default_genders(index, someone)
    others, added = ([], {}) if by == "profile" or not limit else outside(stash, index, someone, genders, limit)
    faces, wanted = face_scores(someone, index, added) if by != "profile" else ({}, None)
    found = profiles(stash, wanted if limit else {someone.performer} - {None})
    genders = own_profile(someone, found, guesses, genders)
    return answer(None, someone, ranked(someone, found, faces, (by, used, genders), guesses)[:limit], others)


def own_profile(someone, found, guesses, genders):
    """Takes the one asked about out of `found` (profiles by id) into their traits; the genders to compare with: as
    asked, else theirs."""
    shown = found.pop(someone.performer, None)
    if shown is None:
        return genders
    someone.traits = traits_of(shown, guesses)
    return {shown["gender"]} if genders is None and shown.get("gender") else genders


def asked_performer(stash, item):
    """(id, Stash profile) of the performer asked about, (None, None) for a picture, scene or image; a performer who
    doesn't exist is a bad request."""
    if item.get("type") != "performer":
        return None, None
    mine = str(item["id"])
    shown = profiles(stash, [mine]).get(mine)
    if shown is None:
        raise ValueError(f"performer: there is no performer {mine}")
    return mine, shown


def face_scores(someone, index, added):
    """({performer id: how alike their face is}, the ids worth comparing: an alike face, and the one asked about) of
    yours and of the people `added` to Stash since the index was built."""
    faces = {**added, **{str(local_id): float(someone.scores[row]) for row, local_id in index.local.items()}}
    wanted = {pid for pid, score in faces.items() if score >= ALIKE and pid.isdigit()} | ({someone.performer} - {None})
    return faces, wanted


def looked_for(conn, stash, args, item, by, mine, kept):
    """(Someone, the people index or None, a problem or None) of who matches are looked for: a performer, by profile
    alone without the index, else the clearest face of a picture, scene or image. `kept`: (body.Body, data dir)."""
    if by == "profile" and mine:
        return Someone(performer=mine), None, None
    index = stashnet_gallery.load_index(stash, stashnet_gallery.Gallery(conn))
    if index is None:
        return None, None, "gallery_empty"
    if not mine:
        someone, problem = in_picture(stash, args, item, index, *kept)
        return someone, index, problem
    row = next((row for row, local_id in index.local.items() if str(local_id) == mine), None)
    if row is None:
        return None, index, "not_learned"
    scores = index.centroids @ core.np.asarray(index.centroids[row], core.np.float32)
    return Someone(row, scores, performer=mine), index, None


def ranked(someone, found, faces, asked, guesses):
    """The matches of `found` ({id: profile}) for `someone`, the same person first, then the best. `asked`: (by,
    traits, genders)."""
    by, used, genders = asked
    mine_used = [name for name in used if someone.traits[name] is not None]
    matches = []
    for pid, other in found.items():
        if genders and other.get("gender") and other["gender"] not in genders:
            continue
        verdict = judge(someone.traits, traits_of(other, guesses), faces.get(pid, 0.0), by, mine_used)
        if verdict.pop("alike"):
            matches.append({"id": pid, **verdict})
    matches.sort(key=lambda p: (not p["same"], -p["score"]))
    return matches


def default_genders(index, someone):
    """The gender of the performer matches are looked for, else the Suggest genders setting."""
    row = next((row for row, local_id in index.local.items() if str(local_id) == someone.performer), None)
    gender = index.person(row).get("gender") if row is not None else None
    return {gender} if gender else core.SUGGEST_GENDERS


def outside(stash, index, someone, genders, limit):
    """(people of the performer indexes with a very similar face who aren't in your Stash, {id: face score} of the ones
    who were added to it since the index was built)."""
    scores = someone.scores.copy()
    if index.local:
        scores[list(index.local)] = -2.0  # below any likeness: yours are answered on their own
    found = [{**stashnet_identify.match_entry(score, person), "same": score >= SAME_PERSON}
             for score, person in index.top(scores, (), VERY, limit, genders)]
    others, added = [], {}
    for match in stashnet_identify.relink(stash, found):
        if match["local"]:
            added[match["id"]] = match["score"]
        else:
            others.append(match)
    return others, added
