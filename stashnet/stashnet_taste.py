"""Taste: how the items you reacted to look, kept apart from Stash so a deleted item still counts.

A reaction is a like (StashGifs: watched to the end or looped; rated above LIKE_RATING) or a dislike (rated
DISLIKE_RATING or lower), noted without numpy by the hook or the react mode, and turned into the item's look from the
search index the next time the index is open (For you, or a search update before it forgets deleted items). For you
also keeps the looks of every liked item it reads from Stash (ratings, O's, hearts). Ratings are rating100, the same
whatever rating system Stash shows. Looks are kept with the model that made them and count for less as they age."""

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
DISLIKE_RATING = 20  # a rating at or below this (one star of five, 2.0 of ten) is a dislike
LIKE_RATING = 60  # a rating above this (four stars, 6.1 of ten) is a like, weighted rating/100 like For you does
WATCHED_WEIGHT = 0.6  # a look watched to the end (StashGifs) counts like a rating of 60
PENDING_DAYS = 14  # a reaction to an item not in the index yet waits this long for it
HALF_LIFE_DAYS = 120
MAX_LOOKS = 5000
HOOK_KINDS = {"Scene": "scene", "Image": "image"}


def taste_dir(conn):
    return os.path.join(core.data_dir(conn), TASTE_DIR)


def reaction(item_type, item_id, signal, at=None, weight=None):
    """A reaction as stored, or None when it isn't one: signal like, dislike or clear (forget this item), and for a
    like how much it counts (WATCHED_WEIGHT unless given)."""
    if item_type not in KINDS or not str(item_id).isdigit() or signal not in (*SIGNALS, "clear"):
        return None
    out = {"item": f"{item_type}:{item_id}", "signal": signal, "at": at or time.time()}
    if signal == "like":
        out["weight"] = WATCHED_WEIGHT if weight is None else weight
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
    """The hook's part for a rating: a scene or image rated DISLIKE_RATING or lower is disliked, above LIKE_RATING
    liked; rated in between or cleared, it is forgotten. Other edits are ignored."""
    hook_type = str(context.get("type") or "")
    kind = HOOK_KINDS.get(hook_type.split(".")[0])
    data = context.get("input") or {}
    if kind is None or ".Update." not in hook_type or "rating100" not in data or context.get("id") is None:
        return
    rating = int(data.get("rating100") or 0)
    if 0 < rating <= DISLIKE_RATING:
        note(conn, [reaction(kind, context["id"], "dislike")])
    elif rating > LIKE_RATING:
        note(conn, [reaction(kind, context["id"], "like", weight=rating / 100)])
    else:
        note(conn, [reaction(kind, context["id"], "clear")])


def forget(conn):
    """Forgets every reaction and look."""
    for name in (EVENTS_FILE, LOOKS_FILE):
        with contextlib.suppress(FileNotFoundError):
            os.remove(os.path.join(taste_dir(conn), name))
    return {"forgotten": True}


def load_looks(conn, model):
    """{item: (weight, at, vector)} of the looks made by `model`: a like's weight is above 0, a dislike's -1."""
    np = core.np
    path = os.path.join(taste_dir(conn), LOOKS_FILE)
    if not os.path.exists(path):
        return {}
    with np.load(path, allow_pickle=False) as data:
        if str(data["model"]) != model:
            return {}
        weights = data["weights"] if "weights" in data else [WATCHED_WEIGHT if s > 0 else -1.0 for s in data["signals"]]
        return {str(item): (float(weight), float(at), vector)
                for item, weight, at, vector in zip(data["items"], weights, data["at"], data["vectors"])}


def save_looks(conn, model, looks):
    np = core.np
    kept = sorted(looks.items(), key=lambda entry: -entry[1][1])[:MAX_LOOKS]
    path = os.path.join(taste_dir(conn), LOOKS_FILE)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    part = path + ".part.npz"
    dim = len(kept[0][1][2]) if kept else 0
    np.savez(part, model=np.array(model), items=np.array([item for item, _ in kept], dtype=str),
             weights=np.array([w for _, (w, _, _) in kept], np.float32), at=np.array([a for _, (_, a, _) in kept], np.float64),
             vectors=np.array([v for _, (_, _, v) in kept], np.float32).reshape(len(kept), dim))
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
                weight = float(event.get("weight") or WATCHED_WEIGHT) if signal == "like" else -1.0
                looks[item] = (weight, float(event.get("at") or time.time()), core.np.asarray(vector, core.np.float32))
            elif signal in SIGNALS and (event.get("at") or 0) >= time.time() - PENDING_DAYS * 86400:
                waiting.append(event)
        save_looks(conn, index.model, looks)
        f.seek(0)
        f.truncate()
        f.writelines(json.dumps(e) + "\n" for e in waiting)


def remember(conn, index, liked):
    """Keeps the looks of liked items ([(kind, id, weight)], as For you reads them from Stash) that have none yet, so
    they still count once deleted. Writes only when one is new."""
    looks = load_looks(conn, index.model)
    missing = [(kind, item_id) for kind, item_id, _ in liked if f"{kind}:{item_id}" not in looks]
    if not missing:
        return
    found, vectors = index.item_vectors(items=missing)
    if not found:
        return
    weight = {f"{kind}:{item_id}": w for kind, item_id, w in liked}
    now = time.time()
    for n, (kind, item_id) in enumerate(found):
        looks[f"{kind}:{item_id}"] = (weight[f"{kind}:{item_id}"], now, vectors[n])
    save_looks(conn, index.model, looks)


def taste(conn, index):
    """(liked, disliked): [(item, weight, vector)] each, a like's weight halving every HALF_LIFE_DAYS."""
    resolve(conn, index)
    now = time.time()
    liked, disliked = [], []
    for item, (weight, at, vector) in load_looks(conn, index.model).items():
        fade = 0.5 ** (max(0.0, now - at) / (HALF_LIFE_DAYS * 86400))
        (liked if weight > 0 else disliked).append((item, weight * fade, vector))
    return liked, disliked
