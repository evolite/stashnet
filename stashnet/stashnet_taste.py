"""Taste: how the items you reacted to look, kept apart from Stash so a deleted item still counts.

A reaction is a like (StashGifs: watched to the end or looped) or a dislike (rated 20 or lower, one star of five),
noted without numpy by the hook or the react mode, and turned into the item's look from the search index the next
time the index is open (For you, or a search update before it forgets deleted items). Looks are kept with the model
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
SIGNALS = {"like": 1, "dislike": -1}
KINDS = ("scene", "image", "marker")
DISLIKE_RATING = 20  # a rating at or below this (one star of five) is a dislike
PENDING_DAYS = 14  # a reaction to an item not in the index yet waits this long for it
HALF_LIFE_DAYS = 120
MAX_LOOKS = 5000
HOOK_KINDS = {"Scene": "scene", "Image": "image"}


def taste_dir(conn):
    return os.path.join(core.data_dir(conn), TASTE_DIR)


def reaction(item_type, item_id, signal, at=None):
    """A reaction as stored, or None when it isn't one: signal like, dislike or clear (forget this item)."""
    if item_type not in KINDS or not str(item_id).isdigit() or signal not in (*SIGNALS, "clear"):
        return None
    return {"item": f"{item_type}:{item_id}", "signal": signal, "at": at or time.time()}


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
    """The hook's part for a rating: a scene or image rated DISLIKE_RATING or lower is disliked; rated higher or
    cleared, the dislike is forgotten. Other edits are ignored."""
    hook_type = str(context.get("type") or "")
    kind = HOOK_KINDS.get(hook_type.split(".")[0])
    data = context.get("input") or {}
    if kind is None or ".Update." not in hook_type or "rating100" not in data or context.get("id") is None:
        return
    rating = data.get("rating100")
    disliked = rating is not None and 0 < int(rating) <= DISLIKE_RATING
    note(conn, [reaction(kind, context["id"], "dislike" if disliked else "clear")])


def forget(conn):
    """Forgets every reaction and look."""
    for name in (EVENTS_FILE, LOOKS_FILE):
        with contextlib.suppress(FileNotFoundError):
            os.remove(os.path.join(taste_dir(conn), name))
    return {"forgotten": True}


def load_looks(conn, model):
    """{item: (signal, at, vector)} of the looks made by `model`."""
    np = core.np
    path = os.path.join(taste_dir(conn), LOOKS_FILE)
    if not os.path.exists(path):
        return {}
    with np.load(path, allow_pickle=False) as data:
        if str(data["model"]) != model:
            return {}
        return {str(item): (int(signal), float(at), vector)
                for item, signal, at, vector in zip(data["items"], data["signals"], data["at"], data["vectors"])}


def save_looks(conn, model, looks):
    np = core.np
    kept = sorted(looks.items(), key=lambda entry: -entry[1][1])[:MAX_LOOKS]
    path = os.path.join(taste_dir(conn), LOOKS_FILE)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    part = path + ".part.npz"
    dim = len(kept[0][1][2]) if kept else 0
    np.savez(part, model=np.array(model), items=np.array([item for item, _ in kept], dtype=str),
             signals=np.array([s for _, (s, _, _) in kept], np.int8), at=np.array([a for _, (_, a, _) in kept], np.float64),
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
        looks, waiting = load_looks(conn, index.model), []
        for event in events:
            item, signal = str(event.get("item") or ""), event.get("signal")
            if signal == "clear":
                looks.pop(item, None)
                continue
            kind, _, item_id = item.partition(":")
            vector = index.vector_of(kind, item_id) if signal in SIGNALS else None
            if vector is not None:
                looks[item] = (SIGNALS[signal], float(event.get("at") or time.time()), core.np.asarray(vector, core.np.float32))
            elif signal in SIGNALS and (event.get("at") or 0) >= time.time() - PENDING_DAYS * 86400:
                waiting.append(event)
        save_looks(conn, index.model, looks)
        f.seek(0)
        f.truncate()
        f.writelines(json.dumps(e) + "\n" for e in waiting)


def taste(conn, index):
    """(liked, disliked): [(item, weight, vector)] each, the weight halving every HALF_LIFE_DAYS."""
    resolve(conn, index)
    now = time.time()
    liked, disliked = [], []
    for item, (signal, at, vector) in load_looks(conn, index.model).items():
        weight = 0.5 ** (max(0.0, now - at) / (HALF_LIFE_DAYS * 86400))
        (liked if signal > 0 else disliked).append((item, weight, vector))
    return liked, disliked
