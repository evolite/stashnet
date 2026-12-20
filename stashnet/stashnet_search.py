"""Visual search: items found by a text, items that look like an item, what looks like the items you like, and what
looks least like them (the search, similar and for_you modes).
"""

import base64
import urllib.error

import learned
import search

import stashnet_core as core
import stashnet_frames
import stashnet_ml
import stashnet_reading
import stashnet_identify
import stashnet_indexing
import stashnet_taste


def ml_text_vector(text):
    return stashnet_ml.as_vector(stashnet_ml.ml_predict({"clip": {"textual": {"modelName": core.CLIP_MODEL}}}, text=text)["clip"])


def search_types(args):
    types = args.get("types") or core.SEARCH_TYPES
    types = types if isinstance(types, (list, tuple)) else [types]
    unknown = [t for t in types if t not in search.TYPES]
    if unknown:
        raise ValueError(f"types takes marker, image and scene, not {unknown[0]!r}")
    return tuple(types)


def search_text(conn, args):
    """{text, types?, limit?, offset?, learned?} -> {problem, tag, results: [{type, id, score, at?}], total}, best
    match first; total counts every result, for paging with offset. A
    text naming a learned tag (learned.py) searches with what the tag's items look like, unless learned is false
    or Learn your tags is off; tag says which, else null."""
    text = str(args.get("text") or "").strip()
    if not text:
        raise ValueError("search needs a text")
    index = stashnet_indexing.open_index(conn)
    if not len(index):
        return {"problem": "index_empty", "tag": None, "results": [], "total": 0}
    types, (offset, limit) = search_types(args), stashnet_reading.page_arg(args, 500)
    use = core.LEARN_TAGS and args.get("learned", True) is not False
    tag = learned.Learned(core.np, index.dir, core.CLIP_MODEL).find(text) if use else None
    if tag:
        name, query, bias = tag
        return {"problem": None, "tag": name, "results": index.rank_average(query, bias, types, offset + limit)[offset:],
                "total": index.count(types)}
    try:
        query = ml_text_vector(text)
    except urllib.error.HTTPError as e:
        return {"problem": stashnet_identify.ml_problem(e, "search"), "tag": None, "results": [], "total": 0}
    except (urllib.error.URLError, TimeoutError, ConnectionError):
        return {"problem": "ml_unreachable", "tag": None, "results": [], "total": 0}
    return {"problem": None, "tag": None, "results": index.rank(query, types, offset + limit)[offset:],
            "total": index.count(types)}


def item_picture(stash, item):
    """A picture of an item that isn't in the index yet: the marker's screenshot, the image's thumbnail, or the
    scene's frame at `at` (else its middle). None when it has none."""
    kind, item_id = item.get("type"), str(item.get("id") or "")
    if not item_id.isdigit():
        raise ValueError(f"unknown item {item}")
    read = {"marker": marker_picture, "image": image_picture, "scene": scene_picture}.get(kind)
    return read(stash, item_id, item) if read else None


def marker_picture(stash, item_id, _item):
    marker = stash.query(f"{{ findSceneMarkers(ids: [{item_id}]) {{ scene_markers {{ screenshot }} }} }}")
    found = marker["findSceneMarkers"]["scene_markers"]
    return stash.get(found[0]["screenshot"]) if found and found[0].get("screenshot") else None


def image_picture(stash, item_id, _item):
    image = stash.query(f"{{ findImage(id: {item_id}) {{ paths {{ thumbnail }} }} }}")["findImage"]
    return stash.get(image["paths"]["thumbnail"]) if image and image["paths"].get("thumbnail") else None


def scene_picture(stash, _item_id, item):
    """The scene's frame at `at`, else its middle."""
    file = stashnet_identify.item_file(stash, item)
    if not (file.get("path") and file.get("duration")):
        return None
    at = item.get("at")
    at = at if isinstance(at, (int, float)) and 0 <= at <= file["duration"] else file["duration"] / 2
    return stashnet_frames.extract_frame(file["path"], round(at, 1), stashnet_frames.SEARCH_SCALE)


def same_scene(stash, kind, item_id):
    """The item and everything from its scene: the scene itself and all its markers. An image is only itself."""
    scene = None
    if kind == "marker":
        found = stash.query(f"{{ findSceneMarkers(ids: [{item_id}]) {{ scene_markers {{ scene {{ id scene_markers {{ id }} }} }} }} }}")
        scene = (found["findSceneMarkers"]["scene_markers"] or [{}])[0].get("scene")
    elif kind == "scene":
        scene = stash.query(f"{{ findScene(id: {item_id}) {{ id scene_markers {{ id }} }} }}")["findScene"]
    items = {(kind, item_id)}
    if scene:
        items |= {("scene", scene["id"])} | {("marker", m["id"]) for m in scene.get("scene_markers") or []}
    return items


def similar(conn, args):
    """{item: {type: marker|image|scene, id, at?} or a Stash link, average?, types?, limit?, offset?} -> like search_text, ranked by
    how much each item looks like this one. The item's own scene and that scene's markers are left out, so the
    results come from other videos. With `image` (base64 JPEG, the frame on screen) that picture is compared;
    else a scene with `at` is compared by the frame nearest that moment, else by all its frames. Each result counts
    with its best frame; with `average`, with the average of its frames, so two scenes are compared as wholes."""
    item = args.get("item")
    item = item if isinstance(item, dict) else core.parse_item(item)
    kind, item_id = item.get("type"), str(item.get("id") or "")
    if kind not in search.TYPES or not item_id:
        raise ValueError("similar needs an item: {type: marker|image|scene, id}")
    index = stashnet_indexing.open_index(conn)
    if not len(index):
        return {"problem": "index_empty", "results": [], "total": 0}
    at = item.get("at") if isinstance(item.get("at"), (int, float)) else None
    stash = core.Stash(conn)
    query = None if args.get("image") else index.vector_of(kind, item_id, at)
    if query is None:
        query, problem = picture_vector(stash, item, args)
        if problem:
            return {"problem": problem, "results": [], "total": 0}
    exclude, types, (offset, limit) = same_scene(stash, kind, item_id), search_types(args), stashnet_reading.page_arg(args, 500)
    results = index.rank(query, types, offset + limit, exclude=exclude, average=args.get("average") is True)[offset:]
    return {"problem": None, "results": results, "total": index.count(types, exclude)}


def picture_vector(stash, item, args):
    """(vector, None) for the picture sent with the call, else the item's own picture; (None, problem) if that fails."""
    try:
        picture = base64.b64decode(args["image"]) if args.get("image") else item_picture(stash, item)
        if picture is None:
            return None, "unreadable"
        return stashnet_ml.ml_image_vector(picture), None
    except urllib.error.HTTPError as e:
        return None, stashnet_identify.ml_problem(e, "search")
    except (urllib.error.URLError, TimeoutError, ConnectionError):
        return None, "ml_unreachable"


FOR_YOU_SAMPLE = 100  # liked items picked at random per call, so the feed changes from call to call
FAVORITE_TAG = "StashGifs Favorite"  # the tag StashGifs' heart adds
FAVORITE_WEIGHT = 1.0  # a heart counts like a top rating
DISLIKE_NEAR = 0.85  # likeness to a disliked look from which a picture is pushed down (about its 100 nearest)
DISLIKE_SAME = 0.93  # likeness from which it is left out (a near copy)
DISLIKE_PUSH = 0.1  # how far down a picture at DISLIKE_SAME would be pushed; liked likeness spans about 0.85 to 0.95


def liked_items(stash):
    """([(kind, id, weight)], {marker ids}, [(kind, id, strength)], scale, {(kind, id)}) from your ratings, O's and hearts. The scale
    is stashnet_taste.rating_scale of every rating. Liked: every scene and image rated at its like cut-off or more or
    with an O-count, weighted rating/100 (a liked rating only) + 0.3 per O (up to five), and every scene, image and
    marker with StashGifs' heart (FAVORITE_WEIGHT more), plus the markers of those scenes and the hearted markers.
    Disliked: rated at its dislike cut-off or less, whatever its O's, with its strength. Last, what is rated in between."""
    rated = "{rating100: {value: 0, modifier: GREATER_THAN}}"
    loved = "{o_counter: {value: 0, modifier: GREATER_THAN}}"
    every = "filter: {per_page: -1}"
    scene = "{ scenes { id rating100 o_counter scene_markers { id } } }"
    image = "{ images { id rating100 o_counter } }"
    data = stash.query(
        f"{{ ratedScenes: findScenes({every}, scene_filter: {rated}) {scene} "
        f"lovedScenes: findScenes({every}, scene_filter: {loved}) {scene} "
        f"ratedImages: findImages({every}, image_filter: {rated}) {image} "
        f"lovedImages: findImages({every}, image_filter: {loved}) {image} }}")
    rows = {(kind, str(row["id"])): row
            for field, kind, key in (("ratedScenes", "scene", "scenes"), ("lovedScenes", "scene", "scenes"),
                                     ("ratedImages", "image", "images"), ("lovedImages", "image", "images"))
            for row in (data.get(field) or {}).get(key) or []}
    scale = stashnet_taste.rating_scale([row.get("rating100") for row in rows.values()])
    out, markers, disliked, between = {}, set(), [], set()
    for item, row in rows.items():
        signal, weight = stashnet_taste.judge(row.get("rating100"), scale)
        if signal == "dislike":
            disliked.append((*item, weight))
            continue
        if signal is None and row.get("rating100"):
            between.add(item)
        weight += 0.3 * min(row.get("o_counter") or 0, 5)  # judge gives 0 in between
        if weight > 0:
            out[item] = weight
            markers.update(str(m["id"]) for m in row.get("scene_markers") or [])
    for item in favorite_items(stash):
        out[item] = out.get(item, 0) + FAVORITE_WEIGHT
    markers.update(item_id for kind, item_id in out if kind == "marker")
    return [(*item, weight) for item, weight in out.items()], markers, disliked, scale, between


def in_stash(stash, items, batch=200):
    """The scenes and images of `items` ("kind:id") that Stash still has."""
    found = set()
    for start in range(0, len(items), batch):
        part = items[start:start + batch]
        query = " ".join(f'i{n}: find{item.split(":", 1)[0].title()}(id: "{item.split(":", 1)[1]}") {{ id }}'
                         for n, item in enumerate(part))
        data = stash.query("{ " + query + " }") or {}
        found.update(item for n, item in enumerate(part) if data.get(f"i{n}"))
    return found


def favorite_items(stash):
    """[(kind, id)] of the scenes, images and markers with StashGifs' favourite tag (its heart); [] without the tag."""
    tags = stash.query('{ findTags(tag_filter: {name: {value: "' + FAVORITE_TAG + '", modifier: EQUALS}}, '
                       'filter: {per_page: 1}) { tags { id } } }')
    found = ((tags or {}).get("findTags") or {}).get("tags") or []
    if not found:
        return []
    tagged = '{tags: {value: ["' + str(found[0]["id"]) + '"], modifier: INCLUDES}}'
    every = "filter: {per_page: -1}"
    data = stash.query(
        f"{{ favScenes: findScenes({every}, scene_filter: {tagged}) {{ scenes {{ id }} }} "
        f"favImages: findImages({every}, image_filter: {tagged}) {{ images {{ id }} }} "
        f"favMarkers: findSceneMarkers({every}, scene_marker_filter: {tagged}) {{ scene_markers {{ id }} }} }}")
    return [(kind, str(row["id"])) for field, kind, rows in (("favScenes", "scene", "scenes"), ("favImages", "image", "images"),
                                                             ("favMarkers", "marker", "scene_markers"))
            for row in ((data or {}).get(field) or {}).get(rows) or []]


def liked_sample(index, liked, rng, size=FOR_YOU_SAMPLE, looks=()):
    """Unit vectors of up to `size` liked items that are in the index, and liked looks of the taste store ([(vector,
    weight)], a deleted item's too), picked at random, a better liked one more often. An item with several frames is
    the average of them."""
    stored, vectors = index.item_vectors(items=[(kind, item_id) for kind, item_id, _ in liked])
    weight = {(kind, item_id): w for kind, item_id, w in liked}
    found = [(vectors[n], weight[item]) for n, item in enumerate(stored)] + list(looks)
    if len(found) > size:
        weights = core.np.array([w for _, w in found])
        found = [found[i] for i in rng.choice(len(found), size, replace=False, p=weights / weights.sum())]
    return [vector for vector, _ in found]


def reactions(conn, index, args):
    """What you like and dislike, for for_you either way, after noting the reactions sent along (`react`):
    {stash, liked, markers, low, judged: as liked_items gives them, kept, gone: the taste store's liked and disliked
    looks of items Stash's ratings, O's and hearts say nothing about now ([(item, weight, vector)] each)}."""
    if args.get("react"):
        stashnet_taste.react(conn, {"items": args["react"]})
    stash = core.Stash(conn)
    liked, markers, low, scale, judged = liked_items(stash)
    stashnet_taste.save_scale(conn, scale)
    stashnet_taste.remember(conn, index, liked, low, lambda items: in_stash(stash, items))
    live = {f"{kind}:{item_id}" for kind, item_id, _ in liked}
    kept, gone = stashnet_taste.taste(conn, index, live | {f"{kind}:{item_id}" for kind, item_id, _ in low})
    return {"stash": stash, "liked": liked, "markers": markers, "low": low, "judged": judged,
            "kept": [look for look in kept if look[0] not in live], "gone": gone}


def disliked_looks(index, low, gone):
    """[(item, strength, vector)] of the disliked items in the index and the disliked looks kept."""
    found, vectors = index.item_vectors(items=[(kind, item_id) for kind, item_id, _ in low])
    strength = {(kind, item_id): w for kind, item_id, w in low}
    return gone + [(f"{kind}:{item_id}", strength[(kind, item_id)], vectors[n]) for n, (kind, item_id) in enumerate(found)]


def for_you(conn, args):
    """{types?, limit?, offset?, seed?, reverse?, react?} -> like search: what looks most like something you like
    (most_for_you), or with reverse true what you'd miss least (least_for_you)."""
    reverse = args.get("reverse", False)
    if not isinstance(reverse, bool):  # never the wrong way round: one of them is reviewed for deletion
        raise ValueError("reverse takes true or false")
    index = stashnet_indexing.open_index(conn)
    if not len(index):
        return {"problem": "index_empty", "results": [], "total": 0}
    return (least_for_you if reverse else most_for_you)(index, reactions(conn, index, args), args)


def most_for_you(index, yours, args):
    """Each picture scores its similarity to the closest of a random sample of your liked items (FOR_YOU_SAMPLE, a
    better liked one more often), so the order changes from call to call; the same `seed` gives the same order.
    Liked items and the markers of liked scenes are left out: you know those already."""
    liked, looks = yours["liked"], [(vector, weight) for _, weight, vector in yours["kept"]]
    disliked = disliked_looks(index, yours["low"], yours["gone"])
    sample = liked_sample(index, liked, core.np.random.default_rng(args.get("seed")), looks=looks)
    if not sample:
        return {"problem": "nothing_liked", "results": [], "total": 0}
    sample = core.np.stack(sample).T
    exclude = ({(kind, item_id) for kind, item_id, _ in liked} | {("marker", m) for m in yours["markers"]}
               | {tuple(item.split(":", 1)) for item, _, _ in disliked})
    types, (offset, limit) = search_types(args), stashnet_reading.page_arg(args, 500)
    score = for_you_score(sample, (core.np.stack([vector for _, _, vector in disliked]).T,
                                   core.np.array([weight for _, weight, _ in disliked], core.np.float32)) if disliked else None)
    results = [r for r in index.rank_by(score, types, offset + limit, exclude) if r["score"] > -1]
    return {"problem": None, "results": results[offset:], "total": index.count(types, exclude)}


def for_you_score(sample, disliked):
    """Each picture's likeness to its closest liked look, pushed down by up to DISLIKE_PUSH times a dislike's strength
    as it nears that disliked look (from DISLIKE_NEAR), and left out (-2) from DISLIKE_SAME to a full-strength one.
    `disliked` is (unit vectors as columns, strengths) or None."""
    np = core.np

    def score(vectors):
        best = (vectors @ sample).max(axis=1)
        if disliked is None:
            return best
        looks, strength = disliked
        near = vectors @ looks
        push = (np.clip((near - DISLIKE_NEAR) / (DISLIKE_SAME - DISLIKE_NEAR), 0.0, 1.0) * strength).max(axis=1) * DISLIKE_PUSH
        same = ((near >= DISLIKE_SAME) & (strength >= 1.0)).any(axis=1)
        return np.where(same, -2.0, best - push)
    return score


REVERSE_TYPES = ("image", "scene")  # what deleting frees space for; a marker only when asked for
REVERSE_LOOKS = 2000  # liked and disliked looks compared with, each: the best liked, the most disliked
# How much likeness to a disliked look counts against likeness to a liked one. With a quarter of a library's ratings
# held back, 5.7% of its dislikes came in the first 1% (1.6% at 0, 6.7% at 1) and none of its likes did; at 1 dislikes
# and likes were told apart less well (0.85 against 0.91).
DISLIKE_PULL = 0.5


def marker_scenes(stash, markers):
    """The ids of the scenes the markers (ids) are in. Every marker is read, as Stash fails a list of ids when one
    of them is gone."""
    if not markers:
        return set()
    data = stash.query("{ findSceneMarkers(filter: {per_page: -1}) { scene_markers { id scene { id } } } }")
    return {str(m["scene"]["id"]) for m in data["findSceneMarkers"]["scene_markers"]
            if str(m["id"]) in markers and m.get("scene")}


def least_for_you(index, yours, args):
    """for_you in reverse, images and scenes unless `types` says, with `why` on each result: what you'd miss least, to
    review for deletion; StashNet deletes nothing. First what you rated low (why rated, score 1), then what looks
    least like anything you like and, next to that, most like what you dislike (why look). Every liked item is
    compared, not a sample, so the order stays the same until a reaction or the index changes, and a scene counts by
    its most liked-looking frame. Left out: what you like, its scene and markers, and what you rated in between."""
    found, vectors = index.item_vectors(items=[(kind, item_id) for kind, item_id, _ in yours["liked"]])
    weight = {(kind, item_id): w for kind, item_id, w in yours["liked"]}
    liked = [(weight[item], vectors[n]) for n, item in enumerate(found)] + [(w, vector) for _, w, vector in yours["kept"]]
    if not liked:
        return {"problem": "nothing_liked", "results": [], "total": 0}
    disliked = [(w, vector) for _, w, vector in disliked_looks(index, yours["low"], yours["gone"])]
    types = search_types({"types": args.get("types") or REVERSE_TYPES})
    offset, limit = stashnet_reading.page_arg(args, 500)
    keep = kept_items(yours)
    rated = rated_low(index, yours, types, keep)
    results = [{"type": kind, "id": item_id, "score": 1.0, "why": "rated"} for kind, item_id in rated[offset:offset + limit]]
    exclude = keep | {tuple(item.split(":", 1)) for item, _, _ in yours["gone"]} | set(rated)
    if len(results) < limit:
        skip = max(0, offset - len(rated))
        ranked = index.rank_by(reverse_score(top_looks(liked), top_looks(disliked)), types,
                               skip + limit - len(results), exclude, every=True)
        results += [{**r, "why": "look"} for r in ranked[skip:]]
    return {"problem": None, "results": results, "total": len(rated) + index.count(types, exclude)}


def rated_low(index, yours, types, keep):
    """[(kind, id)] of the indexed items of `types` you disliked, the most disliked first: rated low, or disliked in
    a viewer and still in Stash. Items of `keep` ({(kind, id)}) aren't."""
    gone = [(item, w) for item, w, _ in yours["gone"] if index.has(item) and item.split(":", 1)[0] in ("scene", "image")]
    there = in_stash(yours["stash"], [item for item, _ in gone])
    low = {(kind, item_id): w for kind, item_id, w in yours["low"] if index.has(f"{kind}:{item_id}")}
    low.update({tuple(item.split(":", 1)): w for item, w in gone if item in there})
    low = {item: w for item, w in low.items() if item[0] in types and item not in keep}
    return sorted(low, key=lambda item: (-low[item], item[0], int(item[1])))


def kept_items(yours):
    """{(kind, id)} never suggested: liked or rated in between, the markers of liked scenes, the scenes of liked markers."""
    liked = {(kind, item_id) for kind, item_id, _ in yours["liked"]} | {tuple(item.split(":", 1)) for item, _, _ in yours["kept"]}
    markers = {item_id for kind, item_id in liked if kind == "marker"}
    return (liked | yours["judged"] | {("marker", m) for m in yours["markers"]}
            | {("scene", s) for s in marker_scenes(yours["stash"], markers)})


def top_looks(looks):
    """The vectors of the REVERSE_LOOKS strongest of [(weight, vector)], as columns; None without any."""
    strongest = sorted(looks, key=lambda look: -look[0])[:REVERSE_LOOKS]
    return core.np.stack([vector for _, vector in strongest]).T if strongest else None


def reverse_score(liked, disliked):
    """Each picture's unlikeness to its closest liked look plus DISLIKE_PULL of its likeness to its closest disliked
    one, scaled to stay below 1. Both are unit vectors as columns; disliked may be None."""
    def score(vectors):
        unlike = 1 - (vectors @ liked).max(axis=1).clip(0)
        near = 0 if disliked is None else (vectors @ disliked).max(axis=1)
        return (unlike + DISLIKE_PULL * near) / (1 + DISLIKE_PULL)
    return score
