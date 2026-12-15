"""Taste: how the items you reacted to look, kept apart from Stash so a deleted item still counts.

Ratings follow the net promoter score's bands: rated LIKE_RATING or more is a like (a promoter), DISLIKE_RATING or
less a dislike (a detractor), the stronger the lower it is, and in between counts for nothing. A reaction is such a
rating or a like from StashGifs (watched to the end or looped), noted without numpy by the hook or the react mode, and turned into the item's look from the
search index the next time the index is open (For you, or a search update before it forgets deleted items). For you
also keeps the looks of every liked and disliked item it reads from Stash (ratings, O's, hearts). Ratings are
rating100, the same whatever rating system Stash shows. A look from Stash (SOURCE_STASH) counts only once its item is
deleted, since For you reads the rest live; a viewer's (SOURCE_VIEWER) always counts. Looks are kept with the model
that made them and count for less as they age."""

import contextlib
import json
import os
import time

import filelock
import stashnet_core as core

TASTE_DIR = "taste"
EVENTS_FILE = "events.jsonl"  # reactions not yet turned into looks
LOOKS_FILE = "looks.npz"
SIGNALS = ("like", "dislike")
KINDS = ("scene", "image", "marker")
LIKE_RATING = 90  # a rating at or above this (9.0 of ten, 4.5 stars) is a like, weighted rating/100 like For you does
DISLIKE_RATING = 60  # a rating at or below this (6.0 of ten, 3 stars) is a dislike
STRONG_RATING = 20  # at or below this (2.0 of ten, 1 star) a dislike is at full strength; at DISLIKE_RATING a fifth


def dislike_strength(rating):
    """How strongly a rating of DISLIKE_RATING or less dislikes: 1 at STRONG_RATING or less, a fifth at DISLIKE_RATING."""
    return min(1.0, 0.2 + 0.8 * (DISLIKE_RATING - rating) / (DISLIKE_RATING - STRONG_RATING))
WATCHED_WEIGHT = 0.6  # a look watched to the end (StashGifs) counts like a rating of 60
PENDING_DAYS = 14  # a reaction to an item not in the index yet waits this long for it
HALF_LIFE_DAYS = 120
MAX_LOOKS = 5000
HOOK_KINDS = {"Scene": "scene", "Image": "image"}
SOURCE_STASH, SOURCE_VIEWER = "stash", "viewer"


def taste_dir(conn):
    return os.path.join(core.data_dir(conn), TASTE_DIR)


def reaction(item_type, item_id, signal, at=None, weight=None, source=SOURCE_VIEWER):
    """A reaction as stored, or None when it isn't one: signal like, dislike or clear (forget this item), and how much
    it counts (a like WATCHED_WEIGHT, a dislike 1 unless given)."""
    if item_type not in KINDS or not str(item_id).isdigit() or signal not in (*SIGNALS, "clear"):
        return None
    out = {"item": f"{item_type}:{item_id}", "signal": signal, "at": at or time.time(), "source": source}
    if signal != "clear":
        out["weight"] = (WATCHED_WEIGHT if signal == "like" else 1.0) if weight is None else weight
    return out


def note(conn, reactions):
    """Adds reactions to the events file; returns how many were kept."""
    kept = [r for r in reactions if r]
    if not kept:
        return 0
    path = os.path.join(taste_dir(conn), EVENTS_FILE)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "a") as f:
        filelock.lock(f)
        f.writelines(json.dumps(r) + "\n" for r in kept)
    return len(kept)


def react(conn, args):
    """{items: [{type, id, signal}]} -> {noted}: likes, dislikes or clears from a viewer such as StashGifs."""
    items = args.get("items") or []
    return {"noted": note(conn, [reaction(i.get("type"), i.get("id"), i.get("signal")) for i in items if isinstance(i, dict)])}


def note_rating(conn, context):
    """The hook's part for a rating: a scene or image rated LIKE_RATING or more is liked, DISLIKE_RATING or less
    disliked; rated in between or cleared, it is forgotten. Other edits are ignored."""
    hook_type = str(context.get("type") or "")
    kind = HOOK_KINDS.get(hook_type.split(".")[0])
    data = context.get("input") or {}
    if kind is None or ".Update." not in hook_type or "rating100" not in data or context.get("id") is None:
        return
    rating = int(data.get("rating100") or 0)
    if 0 < rating <= DISLIKE_RATING:
        note(conn, [reaction(kind, context["id"], "dislike", weight=dislike_strength(rating), source=SOURCE_STASH)])
    elif rating >= LIKE_RATING:
        note(conn, [reaction(kind, context["id"], "like", weight=rating / 100, source=SOURCE_STASH)])
    else:
        note(conn, [reaction(kind, context["id"], "clear")])


def forget(conn):
    """Forgets every reaction and look."""
    for name in (EVENTS_FILE, LOOKS_FILE):
        with contextlib.suppress(FileNotFoundError):
            os.remove(os.path.join(taste_dir(conn), name))
    return {"forgotten": True}


def load_looks(conn, model):
    """{item: (weight, at, vector, source)} of the looks made by `model`: a like's weight is above 0, a dislike's
    below (its strength)."""
    np = core.np
    path = os.path.join(taste_dir(conn), LOOKS_FILE)
    if not os.path.exists(path):
        return {}
    with np.load(path, allow_pickle=False) as data:
        if str(data["model"]) != model:
            return {}
        weights = data["weights"] if "weights" in data else [WATCHED_WEIGHT if s > 0 else -1.0 for s in data["signals"]]
        sources = data["sources"] if "sources" in data else [SOURCE_STASH] * len(weights)
        return {str(item): (float(weight), float(at), vector, str(source))
                for item, weight, at, vector, source in zip(data["items"], weights, data["at"], data["vectors"], sources)}


def save_looks(conn, model, looks):
    np = core.np
    kept = sorted(looks.items(), key=lambda entry: -entry[1][1])[:MAX_LOOKS]
    path = os.path.join(taste_dir(conn), LOOKS_FILE)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    part = path + ".part.npz"
    dim = len(kept[0][1][2]) if kept else 0
    np.savez(part, model=np.array(model), items=np.array([item for item, _ in kept], dtype=str),
             weights=np.array([w for _, (w, _, _, _) in kept], np.float32), at=np.array([a for _, (_, a, _, _) in kept], np.float64),
             vectors=np.array([v for _, (_, _, v, _) in kept], np.float32).reshape(len(kept), dim),
             sources=np.array([src for _, (_, _, _, src) in kept], dtype=str))
    os.replace(part, path)


def resolve(conn, index):
    """Turns the noted reactions into looks from the open search index. A reaction to an item the index doesn't have
    yet waits PENDING_DAYS for it."""
    path = os.path.join(taste_dir(conn), EVENTS_FILE)
    if not os.path.exists(path):
        return
    with open(path, "r+") as f:
        filelock.lock(f)
        events = []
        for line in f:
            with contextlib.suppress(ValueError):
                events.append(json.loads(line))
        if not events:
            return
        looks, waiting = load_looks(conn, index.model), []
        for event in events:
            item, signal = str(event.get("item") or ""), event.get("signal")
            if signal == "clear":
                looks.pop(item, None)
                continue
            kind, _, item_id = item.partition(":")
            vector = index.vector_of(kind, item_id) if signal in SIGNALS else None
            if vector is not None:
                weight = float(event.get("weight") or (WATCHED_WEIGHT if signal == "like" else 1.0))
                weight = weight if signal == "like" else -weight
                looks[item] = (weight, float(event.get("at") or time.time()), core.np.asarray(vector, core.np.float32),
                               str(event.get("source") or SOURCE_VIEWER))
            elif signal in SIGNALS and (event.get("at") or 0) >= time.time() - PENDING_DAYS * 86400:
                waiting.append(event)
        save_looks(conn, index.model, looks)
        f.seek(0)
        f.truncate()
        f.writelines(json.dumps(e) + "\n" for e in waiting)


def remember(conn, index, liked, disliked, exists):
    """Keeps the looks of liked and disliked items as For you reads them from Stash ([(kind, id, weight)] each, a
    dislike's weight its strength), so they still count once deleted, and forgets Stash's looks of scenes and images
    still in Stash (exists([item]) -> the ones that are) that are neither any more. Writes only when something
    changed."""
    looks = load_looks(conn, index.model)
    weight = {f"{kind}:{item_id}": w for kind, item_id, w in liked}
    weight.update({f"{kind}:{item_id}": -w for kind, item_id, w in disliked})
    changed = [item for item, w in weight.items()
               if item not in looks or (looks[item][3] == SOURCE_STASH and abs(looks[item][0] - w) > 0.01)]
    stale = [item for item, look in looks.items() if look[3] == SOURCE_STASH and item not in weight and index.has(item)
             and item.split(":", 1)[0] in HOOK_KINDS.values()]
    stale = exists(stale) if stale else set()
    for item in stale:
        del looks[item]
    found, vectors = index.item_vectors(items=[tuple(item.split(":", 1)) for item in changed]) if changed else ([], None)
    if not found and not stale:
        return
    now = time.time()
    for n, (kind, item_id) in enumerate(found):
        looks[f"{kind}:{item_id}"] = (weight[f"{kind}:{item_id}"], now, vectors[n], SOURCE_STASH)
    save_looks(conn, index.model, looks)


def taste(conn, index, live=()):
    """(liked, disliked): [(item, weight, vector)] each of the looks that count: a viewer's, and Stash's of items no
    longer liked or disliked in Stash (`live`, "kind:id"): deleted ones, once remember has forgotten the rest. A
    dislike's weight is its strength (above 0); both halve every HALF_LIFE_DAYS."""
    resolve(conn, index)
    now = time.time()
    liked, disliked = [], []
    for item, (weight, at, vector, source) in load_looks(conn, index.model).items():
        if source == SOURCE_STASH and item in live:
            continue
        fade = 0.5 ** (max(0.0, now - at) / (HALF_LIFE_DAYS * 86400))
        (liked if weight > 0 else disliked).append((item, abs(weight) * fade, vector))
    return liked, disliked
