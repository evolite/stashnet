"""The health checks: what each feature has done and what's left, for the StashNet page (health with checks).
"""

import collections
import os

import learned
import people
import search

import stashnet_core as core
import stashnet_frames
import stashnet_ml
import stashnet_gallery
import stashnet_sources
import stashnet_duplicates


CHECK_ITEMS = 50  # most items a health check lists; its ok and total count them all


class Tally:
    """A health check over a library read a page at a time: counts what passes and what doesn't, and keeps the first
    CHECK_ITEMS that don't to name them."""

    def __init__(self):
        self.total, self.failed, self.items = 0, 0, []

    def add(self, total, failing):
        self.total += total
        self.failed += len(failing)
        self.items.extend(failing[:max(CHECK_ITEMS - len(self.items), 0)])

    def result(self, name, status="warn"):
        return {"id": name, "status": status if self.failed else "ok", "ok": self.total - self.failed,
                "total": self.total, "items": self.items}


def check_result(name, total, failing, status="warn"):
    """One health check of `total` things: `failing` are those that don't pass, `status` what they make of it."""
    failing = list(failing)
    return {"id": name, "status": status if failing else "ok", "ok": total - len(failing), "total": total,
            "items": failing[:CHECK_ITEMS]}


def count_check(name, ok, total):
    """A check that only counts: some things not passing is how a library is, not a fault."""
    return {"id": name, "status": "ok" if ok == total else "info", "ok": ok, "total": total, "items": []}


def unknown_check(name):
    """A check that couldn't be made, which says nothing about whether it would pass."""
    return {"id": name, "status": "unknown", "ok": 0, "total": 0, "items": []}


def video_file(scene, kind):
    """(duration, file hash named by `kind`) of a scene's first file; Nones when it has none."""
    f = ((scene or {}).get("files") or [None])[0] or {}
    return f.get("duration"), next((p["value"] for p in f.get("fingerprints") or [] if p["type"] == kind), None)


def sprite_files(scenes, root, kind):
    """(videos, scenes with a hash, [those without their scrubber sprite files])."""
    videos, sprites, missing = 0, 0, []
    for scene in scenes:
        duration, name = video_file(scene, kind)
        videos += bool(duration)
        if duration and name:
            sprites += 1
            base = os.path.join(root, "vtt", name)
            if not (os.path.isfile(f"{base}_sprite.jpg") and os.path.isfile(f"{base}_thumbs.vtt")):
                missing.append({"type": "scene", "id": str(scene["id"])})
    return videos, sprites, missing


def marker_shots(markers, root, kind):
    """(markers on a video, markers with a hash, [those without a screenshot], [those past their video's end])."""
    timed, shots, missing, past = 0, 0, [], []
    for marker in markers:
        duration, name = video_file(marker.get("scene"), kind)
        if not duration:
            continue
        timed += 1
        item = {"type": "marker", "id": str(marker["id"]), "scene": str(marker["scene"]["id"])}
        seconds = float(marker.get("seconds") or 0)
        if seconds >= duration:
            past.append(item)
        elif name:
            shots += 1
            if not os.path.isfile(os.path.join(root, "markers", name, f"{int(seconds)}.jpg")):
                missing.append(item)
    return timed, shots, missing, past


def generated_checks(stash):
    """Scrubber sprites and marker screenshots, looked up as files: Stash answers the URL of a missing screenshot
    with a placeholder. "unknown" when the generated folder or the files' hashes can't be found."""
    general = stash.query("{ configuration { general { generatedPath videoFileNamingAlgorithm } } }")
    general = general["configuration"]["general"]
    root, kind = general.get("generatedPath") or "", (general.get("videoFileNamingAlgorithm") or "").lower()
    files = "files { duration fingerprints { type value } }"
    videos, sprites, shots, past = 0, Tally(), Tally(), Tally()
    for rows in core.prefetched(stash.pages("scene", files)):
        found, hashed, missing = sprite_files(rows, root, kind)
        videos += found
        sprites.add(hashed, missing)
    for rows in core.prefetched(stash.pages("marker", f"seconds scene {{ id {files} }}")):
        timed, hashed, missing, late = marker_shots(rows, root, kind)
        shots.add(hashed, missing)
        past.add(timed, late)
    return [sprites.result("scrubber_sprites")
            if (sprites.total or not videos) and os.path.isdir(os.path.join(root, "vtt"))
            else unknown_check("scrubber_sprites"),
            shots.result("marker_screenshots")
            if (shots.total or not past.total) and os.path.isdir(os.path.join(root, "markers"))
            else unknown_check("marker_screenshots"),
            past.result("markers_past_end")]


THUMBNAIL = 640  # Stash makes an image thumbnail when a side is longer than this
SCAN_OPTIONS = ("scanGenerateCovers", "scanGenerateSprites", "scanGenerateThumbnails", "scanGeneratePreviews",
                "scanGenerateClipPreviews")


def preview_checks(stash):
    """Scene previews and clip previews, looked up as files: face learning reads them instead of the video files
    (scene_frames, image_frames). "unknown" when the generated folder can't be found."""
    general = stash.query("{ configuration { general { generatedPath videoFileNamingAlgorithm } } }")
    general = general["configuration"]["general"]
    root, kind = general.get("generatedPath") or "", (general.get("videoFileNamingAlgorithm") or "").lower()
    if not os.path.isdir(root):
        return [unknown_check("scene_previews"), unknown_check("clip_previews")]
    return [scene_preview_check(stash, root, kind), clip_preview_check(stash, root)]


def scene_preview_check(stash, root, kind):
    """Scenes with a video file but no preview in the generated folder `root`."""
    tally = Tally()
    for scenes in core.prefetched(stash.pages("scene", "files { duration fingerprints { type value } }")):
        videos, no_preview = 0, []
        for scene in scenes:
            duration, name = video_file(scene, kind)
            if duration and name:
                videos += 1
                if not os.path.isfile(os.path.join(root, "screenshots", f"{name}.mp4")):
                    no_preview.append({"type": "scene", "id": str(scene["id"])})
        tally.add(videos, no_preview)
    return tally.result("scene_previews")


def clip_preview_check(stash, root):
    """Clips (video files shown as images) without a preview in the generated folder `root`."""
    tally = Tally()
    for images in core.prefetched(stash.pages("image", "visual_files { ... on VideoFile { duration fingerprints { type "
                                                  "value } } }", stashnet_duplicates.VIDEO_IMAGES)):
        clips, no_clip_preview = 0, []
        for image in images:
            f = (image.get("visual_files") or [None])[0] or {}
            md5 = next((p["value"] for p in f.get("fingerprints") or [] if p["type"] == "md5"), None)
            if md5 and f.get("duration"):  # a clip: a video file shown as an image
                clips += 1
                if not os.path.isfile(os.path.join(root, "thumbnails", md5[:2], md5[2:4], f"{md5}_{THUMBNAIL}.webm")):
                    no_clip_preview.append({"type": "image", "id": str(image["id"])})
        tally.add(clips, no_clip_preview)
    return tally.result("clip_previews")


def cover_checks(stash):
    """Scenes without a cover, which Stash can list itself."""
    missing = stash.query('{ all: findScenes(filter: {per_page: 0}) { count } missing: findScenes(filter: '
                          f'{{per_page: {CHECK_ITEMS}}}, scene_filter: {{is_missing: "cover"}}) {{ count scenes {{ id }} }} }}')
    tally = Tally()
    tally.total, tally.failed = missing["all"]["count"], missing["missing"]["count"]
    tally.items = [{"type": "scene", "id": str(s["id"])} for s in missing["missing"]["scenes"]]
    return [tally.result("scene_covers")]


def thumbnail_checks(stash):
    """Still images large enough to get a thumbnail, looked up as files."""
    root = stash.query("{ configuration { general { generatedPath } } }")["configuration"]["general"]["generatedPath"]
    folder = os.path.join(root or "", "thumbnails")  # Stash makes it with the first thumbnail
    if not os.path.isdir(root or ""):
        return [unknown_check("image_thumbnails")]
    tally = Tally()
    for images in core.prefetched(stash.pages("image", "visual_files { ... on ImageFile { width height fingerprints { "
                                                  "type value } } }")):
        tally.add(*page_thumbnails(images, folder))
    return [tally.result("image_thumbnails", "info")]


def page_thumbnails(images, folder):
    """(images on a page large enough to get a thumbnail, [those without one in `folder`])."""
    total, missing = 0, []
    for image in images:
        f = (image.get("visual_files") or [None])[0] or {}
        md5 = next((p["value"] for p in f.get("fingerprints") or [] if p["type"] == "md5"), None)
        if md5 and max(f.get("width") or 0, f.get("height") or 0) > THUMBNAIL:
            total += 1
            if not os.path.isfile(os.path.join(folder, md5[:2], md5[2:4], f"{md5}_{THUMBNAIL}.jpg")):
                missing.append({"type": "image", "id": str(image["id"])})
    return total, missing


def version_key(version):
    """"0.29.1" as (0, 29, 1), for comparing versions."""
    return tuple(int(part) if part.isdigit() else 0 for part in str(version).split("-")[0].split(".")[:3])


def update_checks(stash):
    """Whether the plugin source StashNet was installed from has a newer version than the one running. Asking Stash
    for source_package makes it read the source's index there and then (its own plugins page asks only after Check
    for updates). Unknown when StashNet wasn't installed from a source, or Stash can't read it."""
    try:
        packages = stash.query("{ installedPackages(type: Plugin) { package_id source_package { version } } }")["installedPackages"] or []
    except Exception:  # Stash can't reach the source
        return [unknown_check("stashnet_update")]
    latest = ((next((p for p in packages if p["package_id"] == core.PLUGIN_ID), None) or {}).get("source_package") or {}).get("version")
    if not latest:
        return [unknown_check("stashnet_update")]
    newer = version_key(latest) > version_key(core.VERSION)
    return [check_result("stashnet_update", 1, [{"type": "version", "id": latest, "installed": core.VERSION}] if newer else [])]


def scan_option_checks(stash):
    """Whether Stash's saved Scan options make the pictures StashNet reads for new files."""
    ui = stash.query("{ configuration { ui } }")["configuration"].get("ui") or {}
    scan = (ui.get("taskDefaults") or {}).get("scan") or {}  # none saved: Scan makes none of them
    return [check_result("scan_options", len(SCAN_OPTIONS),
                         [{"type": "option", "id": name} for name in SCAN_OPTIONS if not scan.get(name)])]


def missing_file(source):
    """The video or picture file a search source is read from, when it's gone from disk; else None."""
    what = source[1]
    if what[0] in ("clip", "sprite"):
        path = what[3]
    elif what[0] == "frame":
        path = what[1]
    else:
        return None
    return path if path and not stashnet_frames.file_exists(path) else None


SEARCHABLE = {"marker": None, "image": None, "scene": {"file_count": {"value": 0, "modifier": "GREATER_THAN"}}}


def search_totals(stash, index_dir):
    """What a full index holds, for Info's "indexed / total": Stash's counts of the markers, images and scenes the
    update reads, and the tags learned (None with Learn your tags off)."""
    totals = {kind: stash.count(kind, SEARCHABLE[kind]) if kind in core.SEARCH_TYPES else 0 for kind in search.TYPES}
    totals["tags"] = len(learned.Learned(core.np, index_dir, core.CLIP_MODEL)) if core.LEARN_TAGS else None
    return totals


def changed_waiting(stash, index, since, unreadable):
    """([item], changed): up to CHECK_ITEMS items Stash added or changed since `since` (the last listing) that the next
    update reads, and how many of them are indexed already (the rest are in Stash's count and not the index's)."""
    found, changed = [], 0
    pages = (sources for kind in core.SEARCH_TYPES for where in (core.changed_since(kind, since) if since else [])
             for _, sources in stash.search_source_pages(kind, where))
    for sources in pages:
        for (item, (src, _)), known in zip(sources, index.lookup([item for item, _ in sources])):
            if item not in unreadable and item not in found and (known is None or known[0] != search.src_hash(src)):
                found.append(item)
                changed += known is not None
        if len(found) >= CHECK_ITEMS:
            break
    return found[:CHECK_ITEMS], changed


def search_index_checks(stash, conn):
    """What the next "Update search index" would read, and what it skips as unreadable. Counted with Stash's own
    filters, so the StashNet page opens as fast on a library of millions as on a small one."""
    index = search.Index(core.np, core.data_dir(conn), core.CLIP_MODEL)
    totals, counts = search_totals(stash, index.dir), index.counts()
    total = sum(totals[kind] for kind in search.TYPES)
    unreadable = {item: entry.get("error") for item, entry in
                  people.read_json(os.path.join(index.dir, core.FAILED_FILE), {}).items() if entry.get("version") == core.VERSION}
    retry = people.read_json(os.path.join(index.dir, core.RETRY_FILE), {})
    with core.auto_state(conn) as state:
        since = ((state.get("listed") or {}).get(core.SEARCH_TASK) or {}).get("listed_at")
    changed, indexed = changed_waiting(stash, index, since and since - core.DELTA_MARGIN, unreadable)
    waiting = indexed + sum(max(0, totals[kind] - counts[kind] - sum(i.startswith(f"{kind}:") for i in unreadable))
                                 for kind in search.TYPES)
    named = list(dict.fromkeys(list(retry)[:CHECK_ITEMS] + list(unreadable)[:CHECK_ITEMS]))
    sources = {}
    for kind in search.TYPES:
        ids = [item.split(":", 1)[1] for item in named if item.startswith(f"{kind}:")]
        for _, page in stash.search_source_pages(kind, ids=ids) if ids else []:
            sources.update(page)

    def as_item(key):
        kind, item_id = key.split(":", 1)
        return {"type": kind, "id": item_id}

    def why(item, error):
        gone = missing_file(sources[item]) if item in sources else None  # ffmpeg's message names neither file nor fix
        return f"File is missing: {gone}" if gone else error

    pending = {"id": "search_pending", "status": "info" if waiting else "ok", "ok": max(total - waiting, 0),
               "total": total, "items": [as_item(item) for item in changed], "counts": totals}
    return [pending,
            check_result("search_failed", total, [{**as_item(item), "error": why(item, e)} for item, e in retry.items()]),
            check_result("search_unreadable", total,
                         [{**as_item(item), "error": why(item, e)} for item, e in unreadable.items()])]


TEXT_COUNTED = {"scene": SEARCHABLE["scene"], "image": None}


def text_checks(stash, conn):
    """With Text reading on: how many scenes and images the next Read text reads, the changed ones by name, and those
    it couldn't read. Counted with Stash's own filters, without listing the library."""
    folder = os.path.join(core.data_dir(conn), "search")
    with core.read_text_file(folder) as read:
        stored = read.counts()
        unreadable = {code: entry.get("error") for code, entry in
                      people.read_json(os.path.join(folder, core.TEXT_FAILED_FILE), {}).items()
                      if entry.get("version") == core.VERSION}
        retry = people.read_json(os.path.join(folder, core.TEXT_RETRY_FILE), {})
        with core.auto_state(conn) as state:
            since = ((state.get("listed") or {}).get(core.TEXT_TASK) or {}).get("listed_at")
        changed = []
        for kind in core.TEXT_TYPES:
            for where in core.changed_since(kind, since - core.DELTA_MARGIN) if since else []:
                for _, sources in stash.text_source_pages(kind, where):
                    old = read.src_of(code for code, _ in sources)
                    changed += [code for code, (src, _, _) in sources
                                if code in old and old[code] != src and code not in unreadable]
    counts, waiting = {}, len(set(changed))
    for kind in core.TEXT_TYPES:
        total = stash.count(kind, TEXT_COUNTED[kind])
        done = min(stored.get(kind, 0) + sum(code.startswith(f"{kind}:") for code in unreadable), total)
        counts[kind] = {"read": done, "total": total}  # read or tried: an unreadable item waits until it changes
        waiting += total - done
    total = sum(c["total"] for c in counts.values())

    def as_item(code, error=None):
        kind, item_id = code.split(":", 1)
        return {"type": kind, "id": item_id, **({"error": error} if error is not None else {})}

    pending = {"id": "text_pending", "status": "info" if waiting else "ok", "ok": max(total - waiting, 0),
               "total": total, "items": [as_item(c) for c in dict.fromkeys(changed)][:CHECK_ITEMS], "counts": counts}
    return [pending,
            check_result("text_failed", total, [*(as_item(c, e) for c, e in retry.items()),
                                                *(as_item(c, e) for c, e in unreadable.items())])]


def face_update_checks(stash, gallery):
    """What the next "Update performer gallery" would read (new profile pictures, scenes and images), picked the way the
    update picks it, and why the last one couldn't read some. Learning no faces, it reads nothing."""
    if core.reads_nothing(gallery.root):
        return [check_result("faces_pending", 0, [], "info"), check_result("faces_failed", 0, [])]
    performers = stash.performers()
    names = {p["id"]: p["name"] for p in performers}
    known = {row["key"]: row["url"] for row in gallery.rows}
    wanted = [*stashnet_gallery.local_profile_pictures(performers), *stashnet_gallery.folder_pictures(gallery.root, performers)]
    changed = {pid for key, pid, _, url in wanted if known.get(key) != url}
    mined = {pid: keys for pid, keys in gallery.mined.items() if pid in names and pid not in changed}
    refs = {}
    for row, emb in gallery.embeddings():
        if emb is not None:
            refs.setdefault(row["id"], []).append(emb)
    mode = core.learning(gallery.root)
    since = (((people.read_json(os.path.join(gallery.root, "auto_update.json"), {}).get("listed") or {})
              .get(core.FACE_TASK) or {}).get("listed_at"))
    previews = mode != "all"
    if not core.LEARN_FROM_SCENES:
        items = []
    elif since:  # the next update picks only from what changed since it last listed everything
        items = core.delta_tagged_items(stash, previews, since - core.DELTA_MARGIN, changed,
                                   people.read_json(os.path.join(gallery.root, "gallery", core.RETRY_FILE), {}))
    else:
        items = stash.tagged_items(previews)
    picked = stashnet_gallery.pick_items(items, refs, mined, names, mode)
    tagged = sum(stash.count(kind, core.HAS_PERFORMERS) for kind in core.TAGGED_KINDS) if core.LEARN_FROM_SCENES else 0

    def as_item(key):
        kind, item_id = key.split(":", 1)
        return {"type": kind, "id": item_id}

    pending = [{"type": "performer", "id": str(pid)} for pid in changed] + [as_item(key) for key in picked]
    retry = people.read_json(os.path.join(gallery.root, "gallery", core.RETRY_FILE), {})
    total = max(len(wanted) + tagged, len(pending))
    return [check_result("faces_pending", total, pending, "info"),
            check_result("faces_failed", total,
                         [{**as_item(key), "error": error} for key, error in retry.items() if key in picked])]


def model_checks(root):
    """Whether Immich ML can load and run the models of the features that are on: it answers /ping without them.
    The first call loads them, and downloads them when they are new."""
    if not stashnet_ml.ml_reachable():
        return [unknown_check("ml_models")]
    picture, failing = stashnet_ml.blank_picture(), []
    models = (*((("search", stashnet_ml.ml_image_vector),) if core.search_feature(root) is not False else ()),
              *((("faces", stashnet_ml.ml_faces),) if core.learning(root) != "off" else ()),
              *((("ocr", stashnet_ml.ml_text),) if core.READ_TEXT else ()))
    for name, run in models:
        try:
            run(picture)
        except Exception as e:
            failing.append({"type": "model", "id": name, "error": str(e)[:200]})
    return [check_result("ml_models", len(models), failing)]


def performer_checks(stash, gallery):
    """Who has a face, who has a picture to start from, and how much of the library names its performers."""
    performers = stash.performers()
    learned = {row["id"] for row in gallery.rows if row["face"]}
    pictured = {pid for _, pid, _, _ in stashnet_gallery.local_profile_pictures(performers)}

    def without(ids):
        return [{"type": "performer", "id": str(p["id"]), "name": p["name"]} for p in performers if p["id"] not in ids]

    tagged = "performer_count: {value: 0, modifier: GREATER_THAN}"
    counts = stash.query(
        "{ scenes: findScenes(filter: {per_page: 0}) { count } "
        f"taggedScenes: findScenes(filter: {{per_page: 0}}, scene_filter: {{{tagged}}}) {{ count }} "
        "images: findImages(filter: {per_page: 0}) { count } "
        f"taggedImages: findImages(filter: {{per_page: 0}}, image_filter: {{{tagged}}}) {{ count }} }}")
    people_checks = [check_result("performer_faces", len(performers), without(learned), "info"),
                     check_result("performer_pictures", len(performers), without(pictured), "info")]
    if core.reads_nothing(gallery.root):  # nobody's face is learned on purpose: not worth listing
        people_checks.pop(0)
    if not performers:  # nobody to learn: not a pass
        for entry in people_checks:
            entry["status"] = "warn"
    return [*people_checks,
            count_check("scenes_with_performers", counts["taggedScenes"]["count"], counts["scenes"]["count"]),
            count_check("images_with_performers", counts["taggedImages"]["count"], counts["images"]["count"])]


def name_markers(stash, checks):
    """A marker's number says little: the markers listed also get their `name` (title, else primary tag) and scene."""
    listed = [item for check in checks for item in check["items"] if item["type"] == "marker"]
    if not listed:
        return
    ids = ", ".join(sorted({item["id"] for item in listed}))
    found = stash.query(f"{{ findSceneMarkers(ids: [{ids}]) {{ scene_markers {{ id title primary_tag {{ name }} "
                        "scene { id } } } }")
    markers = {str(m["id"]): m for m in found["findSceneMarkers"]["scene_markers"]}
    for item in listed:
        marker = markers.get(item["id"])
        if marker:
            item["name"] = marker.get("title") or (marker.get("primary_tag") or {}).get("name") or ""
            item["scene"] = str((marker.get("scene") or {}).get("id") or "")


# which feature a check is about; the rest are about both
CHECK_FEATURES = {
    **dict.fromkeys(("faces_pending", "faces_failed", "scene_covers", "scene_previews", "clip_previews",
                     "performer_faces", "performer_pictures",
                     "scenes_with_performers", "images_with_performers"), "faces"),
    **dict.fromkeys(("scrubber_sprites", "marker_screenshots", "markers_past_end", "image_thumbnails",
                     "search_pending", "search_failed", "search_unreadable"), "search"),
    **dict.fromkeys(("text_pending", "text_failed"), "text"),
}


def health_checks(conn, gallery, only=None):
    """health's `checks`, one entry per check; with `only` (check ids), just the groups that make one of those. A group
    that fails reports "unknown" instead of failing health."""
    stash = core.Stash(conn)
    faces_on, search_on = core.learning(gallery.root) != "off", core.search_feature(gallery.root) is not False
    out = []
    for names, run in (
            (("ml_models",), lambda: model_checks(gallery.root)),
            *(((("faces_pending", "faces_failed"), lambda: face_update_checks(stash, gallery)),
               (("scene_covers",), lambda: cover_checks(stash)),
               (("scene_previews", "clip_previews"), lambda: preview_checks(stash)),
               (("performer_faces", "performer_pictures", "scenes_with_performers", "images_with_performers"),
                lambda: performer_checks(stash, gallery))) if faces_on else ()),
            *(((("scrubber_sprites", "marker_screenshots", "markers_past_end"), lambda: generated_checks(stash)),)
              if search_on and {"scene", "marker"} & set(core.SEARCH_TYPES) else ()),
            *(((("image_thumbnails",), lambda: thumbnail_checks(stash)),) if search_on and "image" in core.SEARCH_TYPES else ()),
            *(((("search_pending", "search_failed", "search_unreadable"), lambda: search_index_checks(stash, conn)),)
              if search_on else ()),
            (("scan_options",), lambda: scan_option_checks(stash)),
            (("stashnet_update",), lambda: update_checks(stash)),
            (("library",), lambda: library_counts(stash)),
            *(((("text_pending", "text_failed"), lambda: text_checks(stash, conn)),) if core.READ_TEXT else ())):
        if only is not None and not set(names) & only:
            continue
        try:
            out += run()
        except Exception as e:
            core.log("w", f"health checks {', '.join(names)}: {e}")
            out += [unknown_check(name) for name in names]
    try:
        name_markers(stash, out)
    except Exception as e:
        core.log("w", f"health checks: marker names: {e}")
    for check in out:
        check["feature"] = CHECK_FEATURES.get(check["id"])
    return out


def library_counts(stash):
    """How much a feature would read, for the time each choice takes on Tools → StashNet: performers, scenes,
    images and markers (info, never failing)."""
    counts = stash.query("{ performers: findPerformers(filter: {per_page: 0}) { count } "
                         "scenes: findScenes(filter: {per_page: 0}) { count } "
                         "images: findImages(filter: {per_page: 0}) { count } "
                         "markers: findSceneMarkers(filter: {per_page: 0}) { count } }")
    check = check_result("library", 0, [], "info")
    check["counts"] = {kind: counts[kind]["count"] for kind in ("performers", "scenes", "images", "markers")}
    return [check]


def health(conn, args=None):
    result = blank_health(conn)
    faces, searching = result["faces"], result["search"]
    if core.np is None:
        return result
    gallery = stashnet_gallery.Gallery(conn)
    with_face = [row for row in gallery.rows if row["face"]]
    performers = len({row["id"] for row in with_face
                      if not stashnet_gallery.is_folder_person(row["id"]) and not stashnet_gallery.is_dormant(row["id"])})
    index = people_index(conn, gallery)
    problem = faces_problem(index, performers)
    if not problem:
        core.start_update_if_due(conn)  # health is asked whenever StashGifs opens
    with core.auto_state(conn) as state:
        last = last_update_at(state)
        waiting = state.get("again") and (state.get("edited_at") or 0)  # relaxed: when the last waiting edit came in
        errors = state.get("errors") or {}
    # where the learned faces come from: profile pictures, scenes, images, your faces folder
    sources = collections.Counter(str(row.get("key") or "").split(":", 1)[0] for row in with_face)
    faces.update(problem=problem, performers=performers, learned=len(with_face),
                 faces_from={"pictures": sources["local"], "scenes": sources["scene"], "images": sources["image"],
                             "folder": sources["folder"]},
                 people=index.manifest["people"] if index else performers,
                 external=[stashnet_sources.external_entry(gallery.root, db) for db in people.summary(gallery.root, core.MODEL)],
                 built_at=gallery.updated_at or None,
                 task_error=errors.get("update_faces"))
    faces["auto_update"]["next_at"] = next_auto_update(last, waiting)
    fill_search_health(conn, gallery, searching, problem, errors)
    if core.learning(gallery.root) == "off":
        faces["problem"] = "faces_off"
    checks = (args or {}).get("checks")
    if checks:  # reads the whole library: only for callers that ask
        add_health_checks(result, conn, gallery, set(checks) if isinstance(checks, list) else None)
    return result


def next_auto_update(last, waiting):
    """When auto-update runs at the latest: any edit runs it sooner (relaxed: edits waiting run once their gap
    passes); None when it's off."""
    if not core.AUTO_UPDATE:
        return None
    if core.AUTO_RELAXED and waiting:
        return min(last + core.AUTO_DAILY, max(waiting + core.RELAXED_QUIET, last + core.RELAXED_GAP))
    return last + core.AUTO_DAILY


def blank_health(conn):
    """The health answer before anything is counted."""
    faces = {"problem": "needs_numpy", "performers": 0, "learned": 0, "people": 0, "external": [], "built_at": None,
             "learning": core.learning(core.data_dir(conn)), "auto_update": {"on": core.AUTO_UPDATE, "mode": core.auto_mode(), "next_at": None}, "task_error": None}
    searching = {"problem": "needs_numpy", "model": core.CLIP_MODEL, "pictures": 0, "built_at": None,
                 **dict.fromkeys(search.TYPES, 0), "types": list(core.SEARCH_TYPES), "ocr": {"on": bool(core.READ_TEXT), "read": 0, "problem": None, "task_error": None},
                 "task_error": None}
    result = {"api": core.API, "version": core.VERSION, "capabilities": core.CAPABILITIES, "ml_url": core.ML_URL, "faces": faces,
              "search": searching, "features": core.features(core.data_dir(conn)), "workers": core.WORKERS, "text_max_minutes": core.TEXT_MAX_MINUTES, "cpus": core.available_cpus(),
              "programs": {name: core.program(name) for name in ("ffmpeg", "ffprobe")}, "match_threshold": core.MATCH_THRESHOLD,
              "suggest_genders": sorted(core.SUGGEST_GENDERS)}
    return result


def last_update_at(state):
    """When the auto-update last started, finished or did a round; 0 if never."""
    return max(state.get("started_at") or 0, state.get("finished_at") or 0, (state.get("round") or {}).get("at") or 0)


def fill_search_health(conn, gallery, searching, face_problem, errors):
    """Fills health's search part; the ML server being away (`face_problem`) is search's problem too."""
    searching.update(core.search_health(conn), task_error=errors.get("update_search"))
    with core.read_text_file(os.path.join(core.data_dir(conn), "search")) as read:
        searching["ocr"].update(read=len(read), task_error=errors.get("update_text"))
    if core.search_feature(gallery.root) is False:
        searching["problem"] = "search_off"
    elif face_problem == "ml_unreachable":
        searching["problem"] = "ml_unreachable"
    else:
        searching["problem"] = None if searching["pictures"] else "index_empty"


def people_index(conn, gallery):
    try:
        return stashnet_gallery.load_index(core.Stash(conn), gallery)
    except Exception as e:
        core.log("w", f"people database unavailable: {e}")
        return None


def faces_problem(index, performers):
    if not stashnet_ml.ml_reachable():
        return "ml_unreachable"
    if not index and not performers:  # performer indexes alone are enough to suggest from
        return "gallery_empty"
    return None


def add_health_checks(result, conn, gallery, only=None):
    result["checks"] = health_checks(conn, gallery, only)
    # only the checks try the models, so only they can say one doesn't run
    for check in result["checks"]:
        for model in check["items"] if check["id"] == "ml_models" else []:
            feature = result["search"]["ocr"] if model["id"] == "ocr" else result[model["id"]]
            feature["problem"] = f"{model['id']}_model"
