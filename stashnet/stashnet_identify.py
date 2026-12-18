"""Performer suggestions: who each face on screen is, followed through the frames around it (the identify mode).
"""

import base64
import json
import os
import subprocess
import urllib.error

import stashnet_text as text

import stashnet_core as core
import stashnet_frames
import stashnet_ml
import stashnet_gallery
import stashnet_reading


MATCH_THRESHOLD_CLIP = core.env("FACE_MATCH_THRESHOLD_CLIP", "0.25")
CLIP_FRAMES = core.env("FACE_CLIP_FRAMES", "8", int)
# A suggestion fetches all its clip frames at once: ffmpeg decodes on the CPU (16 cores here), Immich runs on the
# GPU, so 7 frames take one round instead of three (4K: 1.3 s -> 0.6 s).
# the frame on screen was picked by the user, so it counts this many times; the other frames come from the
# CLIP_WINDOW seconds around it when its time is known
CURRENT_WEIGHT = core.env("FACE_CURRENT_WEIGHT", "2", float)
TRACK_SIMILARITY = core.env("FACE_TRACK_SIMILARITY", "0.4", float)  # how alike a face in another frame must be to count as the same person
CLIP_WINDOW = core.env("FACE_CLIP_WINDOW", "12", float)
IDENTIFY_WORKERS = core.env("FACE_IDENTIFY_WORKERS", str(max(1, CLIP_FRAMES - 1)), int)


def item_file(stash, item):
    """The item's first file: {path, duration} for a video, {path} for a still image, {} if unknown."""
    kind, item_id = item.get("type"), str(item.get("id") or "")
    if not item_id.isdigit():
        return {}
    if kind == "scene":
        files = stash.query(f"{{ findScene(id: {item_id}) {{ files {{ path duration }} }} }}")["findScene"]
        files = (files or {}).get("files") or []
    elif kind == "image":
        image = stash.query(f"{{ findImage(id: {item_id}) {{ visual_files {{ ... on ImageFile {{ path }} "
                            "... on VideoFile { path duration } } } }")
        files = (image["findImage"] or {}).get("visual_files") or []
    else:
        return {}
    return files[0] if files else {}


def clip_frames(stash, item, count=None):
    """(path, seconds) of `count` (default CLIP_FRAMES - 1) keyframes of the post's video: a scene (within the
    played start/end range) or an image that is a clip. Spread over the CLIP_WINDOW seconds around `at` (the
    moment on screen) when given, else over the whole range. Empty for still images and unknown items."""
    item = item or {}
    file = item_file(stash, item)
    if not file.get("path") or not file.get("duration"):
        return []
    start = max(float(item.get("start") or 0), 0.0)
    end = min(float(item.get("end") or file["duration"]), file["duration"])
    if end <= start:
        start, end = 0.0, file["duration"]
    at = item.get("at")
    if isinstance(at, (int, float)) and start <= at <= end and end - start > CLIP_WINDOW:
        start = min(max(at - CLIP_WINDOW / 2, start), end - CLIP_WINDOW)
        end = start + CLIP_WINDOW
    count = count or CLIP_FRAMES - 1
    return [(file["path"], round(start + (end - start) * (k + 0.5) / count, 1)) for k in range(count)]


def item_frames(stash, item):
    """Frames to read when the caller sends no image: CLIP_FRAMES frames of a video, or the still image itself."""
    frames = clip_frames(stash, item, CLIP_FRAMES)
    if frames:
        return frames
    file = item_file(stash, item)
    return [(file["path"], None)] if file.get("path") and not file.get("duration") else []


def clip_faces(frames):
    """(faces, JPEG) of each readable frame; unreadable frames are skipped (the current frame alone still works).
    The JPEGs are kept until the answer is ready, for face_picture()."""
    def read(frame):
        try:
            image = stashnet_frames.extract_frame(*frame)
            return stashnet_ml.ml_faces(image), image
        except Exception as e:
            core.log("w", f"identify: skipping frame {frame[1]}s: {e}")
            return None
    with core.ThreadPoolExecutor(max(1, min(IDENTIFY_WORKERS, len(frames)))) as pool:
        return [r for r in pool.map(read, frames) if r is not None]


FACE_PICTURE = 192  # px, the side of the square face picture identify sends when no face is on screen


def face_picture(frames, images):
    """Base64 JPEG of the clearest face in the frames (detection score times size), a square around it, for an
    answer with no face on screen to show; None when there's no face or it can't be cut out. It's pooled like the
    match: with two or more people in the frames, it may not be the one matched."""
    found = [(face[0], image) for faces, image in zip(frames, images) if image for face in faces]
    if not found:
        return None
    box, image = max(found, key=lambda f: f[0][5] * max(f[0][4], 0) ** 0.5)
    x1, y1, x2, y2 = box[:4]
    side = round(max(x2 - x1, y2 - y1) * 1.6)
    cx, cy = (x1 + x2) / 2, (y1 + y2) / 2
    crop = (f"crop='min({side},min(iw,ih))':'min({side},min(iw,ih))':'max(0,min({cx}-out_w/2,iw-out_w))'"
            f":'max(0,min({cy}-out_h/2,ih-out_h))',scale={FACE_PICTURE}:{FACE_PICTURE}")
    cmd = ["ffmpeg", "-v", "error", "-i", "-", *stashnet_frames.ONE_FRAME, "-vf", crop, "-f", "image2pipe", *stashnet_frames.JPEG, "-"]
    try:
        out = core.run(cmd, input=image, capture_output=True, timeout=30)
    except (OSError, subprocess.SubprocessError, core.NotInstalled) as e:
        core.log("w", f"identify: no face picture: {e}")
        return None
    if out.returncode != 0 or not out.stdout:
        core.log("w", f"identify: no face picture: {out.stderr.decode(errors='replace').strip()[:200]}")
        return None
    return base64.b64encode(out.stdout).decode()


def match_entry(score, person):
    stash_ids = [{"endpoint": person["endpoints"][site], "stash_id": sid} for site, sid in person["ids"].items()
                 if person["endpoints"].get(site)]
    if person.get("local_id") is not None:
        return {"id": person["local_id"], "name": person["name"], "score": round(score, 3), "local": True,
                "stash_ids": stash_ids, "disambiguation": person.get("disambiguation") or ""}
    site, sid = next(iter(person["ids"].items()))
    return {"id": f"person:{site}:{sid}", "name": person["name"], "score": round(score, 3), "local": False,
            "stash_ids": stash_ids, "image_url": person.get("image_url"),
            "disambiguation": person.get("disambiguation") or ""}


def relink(stash, matches):
    """Matches the index doesn't know as yours, but whom Stash now has (e.g. created from a suggestion since the
    index was built), as your performers: one query, a findPerformers by stash_ids per endpoint."""
    wanted = {}
    for match in matches:
        for s in match["stash_ids"] if not match["local"] else ():
            wanted.setdefault(s["endpoint"], set()).add(s["stash_id"])
    if not wanted:
        return matches
    endpoints = sorted(wanted)
    query = "{ " + " ".join(
        f"e{n}: findPerformers(performer_filter: {{stash_ids_endpoint: {{endpoint: {json.dumps(endpoint)}, "
        f"stash_ids: {json.dumps(sorted(wanted[endpoint]))}, modifier: EQUALS}}}}, filter: {{per_page: -1}}) "
        "{ performers { id name stash_ids { endpoint stash_id } } }" for n, endpoint in enumerate(endpoints)) + " }"
    try:
        data = stash.query(query)
    except Exception as e:
        core.log("w", f"couldn't look up suggested people in Stash: {e}")
        return matches
    yours = {(s["endpoint"], s["stash_id"]): performer for n in range(len(endpoints))
             for performer in data[f"e{n}"]["performers"] for s in performer.get("stash_ids") or []}
    out = []
    for match in matches:
        found = None if match["local"] else next(
            (yours[key] for key in ((s["endpoint"], s["stash_id"]) for s in match["stash_ids"]) if key in yours), None)
        out.append({**match, "id": found["id"], "name": found["name"], "local": True} if found else match)
    return out


def ml_problem(error, model):
    """The problem an HTTP error from Immich ML stands for: it answers 500 when a model can't run, 422 for one it
    doesn't have."""
    return f"{model}_model" if error.code in (422, 500) else "ml_unreachable"


def read_identify_frames(stash, args, item):
    """(identify_frames' answer, None), or (None, the ML server's problem)."""
    try:
        read = identify_frames(stash, args, item)
    except urllib.error.HTTPError as e:
        return None, ml_problem(e, "faces")
    except (urllib.error.URLError, TimeoutError, ConnectionError):
        read = None
    return (read, None) if read is not None else (None, "ml_unreachable")


def handle_of(match, on_screen):
    """The handle on screen of a suggested performer: by their local id, else by one of their stash ids."""
    if match["local"] and on_screen.get(("local", match["id"])):
        return on_screen[("local", match["id"])]
    return next((on_screen[(x["endpoint"], x["stash_id"])] for x in match["stash_ids"]
                 if (x["endpoint"], x["stash_id"]) in on_screen), None)


def identify(conn, args):
    """Suggests who each face on screen is. With an item (`{type: scene|image, id, start, end, at}`) that is a
    video, frames around the moment are added: each face on screen is followed through them (the most alike face
    per frame) and scored by its person's average face over that track, which is steadier than one frame and
    ignores other people in the clip. One threshold for everyone."""
    gallery = stashnet_gallery.Gallery(conn)
    exclude = {str(i) for i in args.get("exclude_ids") or []}
    limit = int(args.get("limit") or 3)
    genders = core.parse_genders(args["genders"]) if args.get("genders") else core.SUGGEST_GENDERS
    stash = core.Stash(conn)
    item = core.parse_item(args.get("item"))
    if not args.get("image") and not item:
        raise ValueError("identify needs an image, or an item (a scene or image id, or its Stash link)")
    if item and item.get("type") not in ("scene", "image"):
        raise ValueError("identify's item is a scene or an image: {type: scene|image, id} or its Stash link")

    def answer(problem, faces=(), frames=0):
        return {"problem": problem, "faces": list(faces), "frames": frames}

    index = stashnet_gallery.load_index(stash, gallery)
    if index is None:
        return answer("gallery_empty")
    read, problem = read_identify_frames(stash, args, item)
    if problem:
        return answer(problem)
    current, frames, weights, images = read
    if frames is None:
        return answer("unreadable")
    if not any(frames):
        return answer(None)
    # anchored on the faces on screen; with none there, everyone in the clip is pooled: no box to show, so the
    # clearest face of the other frames is sent as a picture instead
    tracks = face_tracks(current, frames[1:]) if current else [([], frames)]
    faces = [{"box": box, "matches": suggest_for_track(stash, index, track, weights, exclude, limit, genders)}
             for box, track in tracks]
    on_screen = handles_on_screen(conn, stash, item)
    for match in (m for face in faces for m in face["matches"]):
        match["handle"] = handle_of(match, on_screen)
    picture = None if current else face_picture(frames, images)
    if picture:
        faces[0]["picture"] = picture
    return answer(None, faces, sum(1 for f in frames if f))


def handles_on_screen(conn, stash, item):
    """{("local", performer id) or (endpoint, stash id): handle} of the people the account handles read in `item`
    (a scene or image, Text reading) name (handle_entries): a face suggestion that one names is all but sure. Empty
    without an item, with Text reading off or before the item's text is read."""
    if not item or item.get("type") not in stashnet_reading.STUDIO_TYPES or not core.READ_TEXT:
        return {}
    root, code = core.data_dir(conn), f"{item['type']}:{item['id']}"
    with core.read_text_file(os.path.join(root, "search")) as read:
        texts = stashnet_reading.read_words(read, code)
    found = text.handles(texts, text.handle_hosts(text.host_set())) if texts else []
    out = {}
    for h in stashnet_reading.handle_entries(stash, root, {code: found})[0][code] if found else []:
        if h["performer"]:
            out[("local", h["performer"]["id"])] = h["handle"]
        for x in (h["new_performer"] or {}).get("stash_ids") or []:
            out[(x["endpoint"], x["stash_id"])] = h["handle"]
    return out


def identify_frames(stash, args, item):
    """(faces on screen, faces per frame, weights, JPEG per frame) for identify, None when Immich ML isn't
    reachable, with faces per frame None when nothing of the item can be read. The frame from the caller counts
    most (its JPEG isn't kept: a face found there has a box); without one, all frames are read from the item's
    file (no faces on screen then, since the caller has no image to put boxes on)."""
    if args.get("image"):
        current = stashnet_ml.ml_faces(base64.b64decode(args["image"]))
        read = clip_faces(clip_frames(stash, item))
        frames = [current] + [faces for faces, _ in read]
        return current, frames, [CURRENT_WEIGHT] + [1.0] * (len(frames) - 1), [None] + [image for _, image in read]
    targets = item_frames(stash, item)
    if not targets:
        return [], None, [], []  # no such item, or no file to read
    if not stashnet_ml.ml_reachable():
        return None
    read = clip_faces(targets)
    if not read:
        return [], None, [], []
    return [], [faces for faces, _ in read], [1.0] * len(read), [image for _, image in read]


def suggest_for_track(stash, index, track, weights, exclude, limit, genders=None):
    """The best matches for one face followed through the frames; a longer track gets the clip threshold."""
    threshold = MATCH_THRESHOLD_CLIP if sum(1 for faces in track if faces) >= 3 else core.MATCH_THRESHOLD
    found = index.top(index.score(track, weights), exclude, threshold, limit, genders)
    matches = [match_entry(score, person) for score, person in found]
    matches = relink(stash, matches)
    return [m for m in matches if not (m["local"] and m["id"] in exclude)]


def face_tracks(current, others):
    """One track per face on screen: that face, and in each other frame the face most like it (if alike enough).
    Other people in the clip stay out of the track, so they can't outscore the face being looked at."""
    tracks = []
    for face in sorted(current, key=lambda f: f[0][4], reverse=True):
        track = [[face]]
        for faces in others:
            sims = [float(core.np.dot(face[1], emb)) for _, emb in faces]
            best = max(range(len(sims)), key=sims.__getitem__) if sims else None
            track.append([faces[best]] if best is not None and sims[best] >= TRACK_SIMILARITY else [])
        tracks.append((face[0][:4], track))
    return tracks
