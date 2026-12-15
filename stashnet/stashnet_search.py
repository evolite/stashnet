"""Visual search: items found by a text, items that look like an item, and what looks like the items you like
(the search, similar and for_you modes).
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
    index = search.Index(core.np, core.data_dir(conn), core.CLIP_MODEL)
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
    """{item: {type: marker|image|scene, id, at?} or a Stash link, types?, limit?, offset?} -> like search_text, ranked by
    how much each item looks like this one. The item's own scene and that scene's markers are left out, so the
    results come from other videos. With `image` (base64 JPEG, the frame on screen) that picture is compared;
    else a scene with `at` is compared by the frame nearest that moment, else by all its frames."""
    item = args.get("item")
    item = item if isinstance(item, dict) else core.parse_item(item)
    kind, item_id = item.get("type"), str(item.get("id") or "")
    if kind not in search.TYPES or not item_id:
        raise ValueError("similar needs an item: {type: marker|image|scene, id}")
    index = search.Index(core.np, core.data_dir(conn), core.CLIP_MODEL)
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
    results = index.rank(query, types, offset + limit, exclude=exclude)[offset:]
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
    """([(kind, id, weight)], {marker ids}) for every scene and image rated stashnet_taste.LIKE_RATING or more or with an
    O-count, weighted rating/100 (a liked rating only) + 0.3 per O (up to five), leaving out one rated
    stashnet_taste.DISLIKE_RATING or less whatever its O's, plus every scene, image and marker with StashGifs' heart
    (FAVORITE_WEIGHT more), and the markers of those scenes and the hearted markers."""
    rated = "{rating100: {value: " + str(stashnet_taste.LIKE_RATING - 1) + ", modifier: GREATER_THAN}}"
    loved = "{o_counter: {value: 0, modifier: GREATER_THAN}}"
    every = "filter: {per_page: -1}"
    scene = "{ scenes { id rating100 o_counter scene_markers { id } } }"
    image = "{ images { id rating100 o_counter } }"
    data = stash.query(
        "{ ratedScenes: findScenes(" + every + ", scene_filter: " + rated + ") " + scene + " "
        "lovedScenes: findScenes(" + every + ", scene_filter: " + loved + ") " + scene + " "
        "ratedImages: findImages(" + every + ", image_filter: " + rated + ") " + image + " "
        "lovedImages: findImages(" + every + ", image_filter: " + loved + ") " + image + " }")
    out, markers = {}, set()
    for field, kind, rows in (("ratedScenes", "scene", "scenes"), ("lovedScenes", "scene", "scenes"),
                              ("ratedImages", "image", "images"), ("lovedImages", "image", "images")):
        for row in (data.get(field) or {}).get(rows) or []:
            rating = row.get("rating100") or 0
            if 0 < rating <= stashnet_taste.DISLIKE_RATING:
                continue
            weight = (rating / 100 if rating >= stashnet_taste.LIKE_RATING else 0) + 0.3 * min(row.get("o_counter") or 0, 5)
            if weight > 0:
                out[(kind, str(row["id"]))] = weight
                markers.update(str(m["id"]) for m in row.get("scene_markers") or [])
    for kind, item_id in favorite_items(stash):
        out[(kind, item_id)] = out.get((kind, item_id), 0) + FAVORITE_WEIGHT
        if kind == "marker":
            markers.add(item_id)
    return [(kind, item_id, weight) for (kind, item_id), weight in out.items()], markers


def disliked_items(stash):
    """[(kind, id, strength)] of every scene and image rated stashnet_taste.DISLIKE_RATING or less."""
    low = "{rating100: {value: " + str(stashnet_taste.DISLIKE_RATING + 1) + ", modifier: LESS_THAN}}"
    every = "filter: {per_page: -1}"
    data = stash.query("{ dislikedScenes: findScenes(" + every + ", scene_filter: " + low + ") { scenes { id rating100 } } "
                       "dislikedImages: findImages(" + every + ", image_filter: " + low + ") { images { id rating100 } } }")
    return [(kind, str(row["id"]), stashnet_taste.dislike_strength(row["rating100"]))
            for field, kind, rows in (("dislikedScenes", "scene", "scenes"), ("dislikedImages", "image", "images"))
            for row in ((data or {}).get(field) or {}).get(rows) or [] if (row.get("rating100") or 0) > 0]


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
        "{ favScenes: findScenes(" + every + ", scene_filter: " + tagged + ") { scenes { id } } "
        "favImages: findImages(" + every + ", image_filter: " + tagged + ") { images { id } } "
        "favMarkers: findSceneMarkers(" + every + ", scene_marker_filter: " + tagged + ") { scene_markers { id } } }")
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


def for_you(conn, args):
    """{types?, limit?, offset?, seed?} -> like search: what looks most like something you like. Each picture scores its
    similarity to the closest of a random sample of your liked items (FOR_YOU_SAMPLE, a better liked one more
    often), so the order changes from call to call; the same `seed` gives the same order. Liked items and the
    markers of liked scenes are left out: you know those already."""
    index = search.Index(core.np, core.data_dir(conn), core.CLIP_MODEL)
    if not len(index):
        return {"problem": "index_empty", "results": [], "total": 0}
    if args.get("react"):
        stashnet_taste.react(conn, {"items": args["react"]})
    stash = core.Stash(conn)
    liked, liked_markers = liked_items(stash)
    low = disliked_items(stash)
    stashnet_taste.remember(conn, index, liked, low, lambda items: in_stash(stash, items))
    live = {f"{kind}:{item_id}" for kind, item_id, _ in liked}
    kept, gone_low = stashnet_taste.taste(conn, index, live | {f"{kind}:{item_id}" for kind, item_id, _ in low})
    looks = [(vector, weight) for item, weight, vector in kept if item not in live]
    found, vectors = index.item_vectors(items=[(kind, item_id) for kind, item_id, _ in low])
    strength = {(kind, item_id): w for kind, item_id, w in low}
    disliked = gone_low + [(f"{kind}:{item_id}", strength[(kind, item_id)], vectors[n]) for n, (kind, item_id) in enumerate(found)]
    sample = liked_sample(index, liked, core.np.random.default_rng(args.get("seed")), looks=looks)
    if not sample:
        return {"problem": "nothing_liked", "results": [], "total": 0}
    sample = core.np.stack(sample).T
    exclude = ({(kind, item_id) for kind, item_id, _ in liked} | {("marker", m) for m in liked_markers}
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
