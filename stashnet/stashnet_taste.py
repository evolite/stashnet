"""Taste: how the items you reacted to look, kept apart from Stash so a deleted item still counts.

Ratings are judged against how you rate (your own percentiles, rating_scale): your top LIKE_SHARE of ratings is a
like, your bottom DISLIKE_SHARE a dislike (at full strength in the bottom STRONG_SHARE), and in between counts for
nothing; with fewer than MIN_RATED ratings, FIXED_SCALE is used. A reaction is such a rating or a like from StashGifs
(watched to the end or looped), noted without numpy by the hook or the react mode, and turned into the item's look from the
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
import search
import stashnet_core as core

TASTE_DIR = "taste"
EVENTS_FILE = "events.jsonl"  # reactions not yet turned into looks
LOOKS_FILE = "looks.npz"
SIGNALS = ("like", "dislike")
KINDS = ("scene", "image", "marker")
LIKE_SHARE = 0.25  # your top quarter of ratings is a like, weighted rating/100 like For you does
DISLIKE_SHARE = 0.10  # your bottom tenth is a dislike
STRONG_SHARE = 0.05  # your bottom twentieth a full-strength one (leaves near copies out); the rest of the tenth half
MIN_RATED = 30  # fewer ratings than this can't give percentiles: FIXED_SCALE instead
FIXED_SCALE = {"like": 80, "dislike": 20, "strong": 20}  # four stars or 8.0 and up, one star or 2.0 and down
SCALE_FILE = "scale.json"  # the last scale For you worked out, for the hook
WATCHED_WEIGHT = 0.6  # a look watched to the end (StashGifs) counts like a rating of 60
PENDING_DAYS = 14  # a reaction to an item not in the index yet waits this long for it
HALF_LIFE_DAYS = 120
MAX_LOOKS = 5000
HOOK_KINDS = {"Scene": "scene", "Image": "image"}
SOURCE_STASH, SOURCE_VIEWER = "stash", "viewer"


def taste_dir(conn):
    return os.path.join(core.data_dir(conn), TASTE_DIR)


def rating_scale(ratings):
    """{like, dislike, strong}: rating100 cut-offs from your ratings (above 0). A like is rated `like` or more, a
    dislike `dislike` or less (never as much as a like), at full strength `strong` or less."""
    rated = sorted(r for r in ratings if r and r > 0)
    if len(rated) < MIN_RATED:
        return dict(FIXED_SCALE)
    at = lambda share: rated[max(0, int(len(rated) * share + 0.5) - 1)]
    like = rated[min(len(rated) - 1, int(len(rated) * (1 - LIKE_SHARE)))]
    dislike, strong = at(DISLIKE_SHARE), at(STRONG_SHARE)
    if dislike >= like:
        dislike = strong = 0
    return {"like": like, "dislike": dislike, "strong": min(strong, dislike)}


def save_scale(conn, scale):
    path = os.path.join(taste_dir(conn), SCALE_FILE)
    if load_scale(conn) == scale and os.path.exists(path):
        return
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path + ".part", "w") as f:
        json.dump(scale, f)
    os.replace(path + ".part", path)


def load_scale(conn):
    with contextlib.suppress(OSError, ValueError), open(os.path.join(taste_dir(conn), SCALE_FILE)) as f:
        return {k: int(v) for k, v in json.load(f).items() if k in FIXED_SCALE}
    return dict(FIXED_SCALE)


def judge(rating, scale):
    """("like", weight), ("dislike", strength) or (None, 0) for a rating100 on `scale`."""
    rating = int(rating or 0)
    if rating <= 0:
        return None, 0
    if rating >= scale["like"]:
        return "like", rating / 100
    if rating <= scale["dislike"]:
        return "dislike", 1.0 if rating <= scale["strong"] else 0.5
    return None, 0


def reaction(item_type, item_id, signal, at=None, weight=None, source=SOURCE_VIEWER):
    """A reaction as stored, or None when it isn't one: signal like, dislike or clear (forget this item), and how much
    it counts (a like WATCHED_WEIGHT, a dislike 1 unless given)."""
    if item_type not in KINDS or not str(item_id).isdigit() or signal not in (*SIGNALS, "clear"):
        return None
    out = {"item": f"{item_type}:{item_id}", "signal": signal, "at": at or time.time(), "source": source}
    if signal != "clear":
        if weight is None:
            weight = WATCHED_WEIGHT if signal == "like" else 1.0
        out["weight"] = weight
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
    """The hook's part for a rating, judged on the last scale For you worked out: liked or disliked, or forgotten
    when rated in between or cleared. Other edits are ignored."""
    hook_type = str(context.get("type") or "")
    kind = HOOK_KINDS.get(hook_type.split(".")[0])
    data = context.get("input") or {}
    if kind is None or ".Update." not in hook_type or "rating100" not in data or context.get("id") is None:
        return
    signal, weight = judge(data.get("rating100"), load_scale(conn))
    note(conn, [reaction(kind, context["id"], signal or "clear", weight=weight if signal else None,
                         source=SOURCE_STASH if signal else SOURCE_VIEWER)])


def forget(conn):
    """Forgets every reaction and look."""
    for name in (EVENTS_FILE, LOOKS_FILE, SCALE_FILE):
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


def remap(folder, items):
    """Re-keys the taste store in `folder` for another Stash: `items` {old item: new item}. Looks of items not in
    it are kept as deleted items (search.gone_item); waiting reactions to them are dropped."""
    np = core.np
    path = os.path.join(folder, LOOKS_FILE)
    if os.path.exists(path):
        with np.load(path, allow_pickle=False) as data:
            arrays = {name: data[name] for name in data.files}
        arrays["items"] = np.array([items.get(str(item)) or search.gone_item(str(item)) for item in arrays["items"]], dtype=str)
        part = path + ".part.npz"
        np.savez(part, **arrays)
        os.replace(part, path)
    path = os.path.join(folder, EVENTS_FILE)
    if os.path.exists(path):
        events = []
        with open(path) as f:
            for line in f:
                with contextlib.suppress(ValueError):
                    event = json.loads(line)
                    if str(event.get("item")) in items:
                        events.append({**event, "item": items[str(event["item"])]})
        with open(path, "w") as f:
            f.writelines(json.dumps(e) + "\n" for e in events)


def apply_event(looks, index, event):
    """Applies one noted reaction to `looks`; False when it waits for its item to be indexed."""
    item, signal = str(event.get("item") or ""), event.get("signal")
    if signal == "clear":
        looks.pop(item, None)
        return True
    if signal not in SIGNALS:
        return True
    kind, _, item_id = item.partition(":")
    vector = index.vector_of(kind, item_id)
    if vector is None:
        return (event.get("at") or 0) < time.time() - PENDING_DAYS * 86400
    weight = float(event.get("weight") or (WATCHED_WEIGHT if signal == "like" else 1.0))
    looks[item] = (weight if signal == "like" else -weight, float(event.get("at") or time.time()),
                   core.np.asarray(vector, core.np.float32), str(event.get("source") or SOURCE_VIEWER))
    return True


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
        looks = load_looks(conn, index.model)
        waiting = [event for event in events if not apply_event(looks, index, event)]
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
