"""StashNet: machine learning for Stash: performer suggestions, visual search and text reading (raw-interface plugin; numpy is pip-installed on first run).

Face detection and embeddings come from an Immich machine-learning container (CUDA / ROCm / OpenVINO / CPU),
reached at the "mlUrl" plugin setting (or FACE_ML_URL). This script keeps a gallery of face embeddings per performer
(<data>/gallery/, in the same format as a performer index) and matches faces against it.

The gallery is built in two phases (task "Update performer gallery", incremental):
  1. profile pictures and the faces/ drop folder
  2. mining: frames from scenes and images the performer is tagged in. A face is only learned when it matches the
     performer's existing faces and nobody else better (see accept_faces), so untagged co-stars are never learned.

Modes (args.mode). An item is {type, id, at?} everywhere (arguments also take a Stash link), `limit` caps results, and
`problem` is null or why there is no answer; a failed call means a bad request or a bug. search, similar, for_you,
studio and text also take `offset` (results to skip) and answer `total` (all results), for paging.
  identify  {image?: base64 jpeg, item?: {type: scene|image, id, start?, end?, at?}, exclude_ids?, genders?,
            limit?: per face};
            needs image, item or both -> {problem, frames, faces: [{box, matches: [{id, name, score}]}]} (one entry
            without an image: scores span all frames, box is [])
  search    {text, types?: [marker|image|scene], limit?, learned?} -> {problem, tag, results: [{type, id, score,
            at?}]}, best first; `at` is the second of the item's best-matching frame (in the scene's time for a
            marker). A text naming a learned tag searches by what its items look like (tag names it) unless learned
            is false or Learn your tags (the learnTags setting) is off
  similar   {item: {type: marker|image|scene, id, at?}, image?, types?, limit?} -> like search, without tag
  for_you   {types?, limit?, seed?} -> like search: what looks most like your rated and O-counted scenes and
            images, leaving those out; a random sample of them each call, so the order changes
  duplicates      {of?, against?: [image|scene|marker]} -> {problem, groups: [{keep, copies, cuts: [{type, id, at}],
                  markers}]}: items of `of` in the library more than once as items of `against` (each defaults to the
                  other, both to clips), best copy first; what to do with the others is up to the caller
            {item, against?} -> {problem, copies, cut_of, cuts, markers}: how other items relate to that one
  check_ml  {url} -> {reachable, problem}: whether an ML server answers there (problem not_a_url), before it's saved
  health    {checks?: true or [check ids], only those} -> {api, version, capabilities, ml_url, features: {faces: off|databases|one|all|null,
            search: quick|fewer|all|false|null, text: bool|null} (null: not chosen yet), workers, cpus, match_threshold, suggest_genders, faces: {problem, performers, learned, people,
            external: [{site, name, performers, source: stashnet|index|link|folder, version, updated_at}],
            built_at, learning: databases|one|all|null (not chosen), auto_update: {on, next_at}, task_error}, search: {problem, model,
            pictures, marker, image, scene, built_at, learned_tags, learn_tags, task_error}, checks?: [{id, feature, status, ok, total, items}]}
  update_faces   updates the performer gallery -> {performers, learned, new, failed}; reads as much of the library as
            the faceLearning setting says (all, one item per performer, databases: the performer indexes alone)
  update_search  builds the visual search index (search.py): CLIP vectors of several frames across each marker (its
            screenshot and frames up to its end, or 20 s) and each clip, an image's thumbnail, and each tile of a
            scene's scrubber sprite (decoded frames for a scene without one), then learns a query per tag on
            enough items (learned.py)
  update_text    reads the text in new and changed scenes and images (OCR) into search/text.json, for the studio and
            text modes -> {read, new, failed, unreadable}; needs Text reading on, not Visual search
  sources   {} -> {problem, catalogs: [{url, name, problem}], sources: [{site, name, performers, bytes, genders,
            added, connected, catalog, version, updated_at}]}: the performer indexes that can be added, those of each
            catalog added
  add_index     {source, catalog} or {url} -> {problem, site, performers, catalog}: adds an index from a catalog, or
            by link an index .zip or a catalog ({url, name, indexes}), and downloads an index now
  remove_index  {site} or {catalog} -> {problem}: removes an index added by link or from a catalog, with its files;
            or a catalog with its indexes. faces.external says which can be removed (source "link" or "catalog")
  (hook)    args.hookContext from Stash: with the autoUpdate setting, any edit queues "Update performer gallery",
            "Update search index" and "Read text" (after the search index), each once it has been run by hand; edits
            while they run queue them once more after. health queues them when they haven't run for a day

Problems: needs_numpy (numpy couldn't be installed), faces_off and search_off (the feature is turned off on Tools →
StashNet), ml_unreachable, faces_model and search_model (the model doesn't
run), gallery_empty, index_empty, nothing_liked, unreadable (no picture could be read from the item), not_indexed and
not_video (duplicates of an item), index_unreachable, not_an_index and wrong_model (add_index), catalog_unreachable, index_damaged and site_taken
(catalogs), not_removable (remove_index).
"""

import base64
import contextlib
import json
import os
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
# Sibling modules: one file lock on Linux, macOS and Windows; the unified people index; the visual search index.
import filelock  # noqa: E402
import learned  # noqa: E402
import people  # noqa: E402
import search  # noqa: E402
import stashnet_text as text  # noqa: E402
import stashnet_index  # noqa: E402
import textdb  # noqa: E402
import stashnet_core as core  # noqa: E402
import stashnet_frames  # noqa: E402
import stashnet_ml  # noqa: E402
import stashnet_gallery  # noqa: E402
import stashnet_sources  # noqa: E402
import stashnet_duplicates  # noqa: E402
import stashnet_indexing  # noqa: E402
import stashnet_reading  # noqa: E402
import stashnet_checks  # noqa: E402
MATCH_THRESHOLD_CLIP = core.env("FACE_MATCH_THRESHOLD_CLIP", "0.25")
CLIP_FRAMES = core.env("FACE_CLIP_FRAMES", "8", int)


def search_choice(value):
    """The visualSearch setting: a level (quick, fewer, all), or False for off; true counts as all."""
    text = str(value).strip().lower()
    if value is True or text == "true":
        return "all"
    if text in core.SEARCH_LEVELS:
        return text
    return False
AUTO_QUIET = 30  # an auto-update starts once no edit has come in for this long: a bulk edit ends first
AUTO_POLL = 5  # while it waits, it looks this often whether edits stopped or other Stash jobs are waiting
AUTO_MAX_WAIT = 3600  # edits that never stop: it runs anyway after this long
# A suggestion fetches all its clip frames at once: ffmpeg decodes on the CPU (16 cores here), Immich runs on the
# GPU, so 7 frames take one round instead of three (4K: 1.3 s -> 0.6 s).
# the frame on screen was picked by the user, so it counts this many times; the other frames come from the
# CLIP_WINDOW seconds around it when its time is known
CURRENT_WEIGHT = core.env("FACE_CURRENT_WEIGHT", "2", float)
TRACK_SIMILARITY = core.env("FACE_TRACK_SIMILARITY", "0.4", float)  # how alike a face in another frame must be to count as the same person
CLIP_WINDOW = core.env("FACE_CLIP_WINDOW", "12", float)
IDENTIFY_WORKERS = core.env("FACE_IDENTIFY_WORKERS", str(max(1, CLIP_FRAMES - 1)), int)
# Tagging already confirms who is in an item, so a face only has to resemble the tagged performer: different
# people score >= 0.25 against each other in under 0.1% of pairs (buffalo_l). It's still rejected when it
# resembles another tagged performer, or an untagged known performer clearly better (UNTAGGED_GUARD).
ACCEPT_SOLO = core.env("FACE_ACCEPT_SOLO", "0.25")
ACCEPT_MULTI = core.env("FACE_ACCEPT_MULTI", "0.30")
MULTI_MARGIN = 0.05
UNTAGGED_GUARD = 0.35
DUPLICATE = 0.92
BOOTSTRAP_FRAMES = 3
BOOTSTRAP_AGREE = 0.40
PROFILE_MIN_SCORE = 0.5
PROFILE_UPSCALE_BELOW = 480
LEARN_MIN_HEIGHT = core.env("FACE_LEARN_MIN_HEIGHT", "90")
LEARN_MIN_SCORE = core.env("FACE_LEARN_MIN_SCORE", "0.8")


def learnable(box):
    """Only sharp, reasonably large faces are learned; small or doubtful ones give noisy embeddings."""
    return box[3] - box[1] >= LEARN_MIN_HEIGHT and box[5] >= LEARN_MIN_SCORE


def auto_update_setting(settings, current):
    if settings.get("autoUpdate") is not None:
        return settings["autoUpdate"] is True or str(settings["autoUpdate"]).lower() == "true"
    if settings.get("autoUpdateHours"):  # the earlier "every N hours" setting: any hours turn it on
        return float(settings["autoUpdateHours"]) > 0
    return current


def face_learning_setting(settings, current):
    mode = (setting_text(settings, "faceLearning") or "").lower()
    if not mode:
        return current
    if mode not in core.LEARNING_MODES:
        core.log("w", f"Performers: {mode!r} isn't one of {', '.join(core.LEARNING_MODES)}; using {current or 'none'}")
        return current
    return mode


def genders_setting(settings, current):
    if not setting_text(settings, "suggestGenders"):
        return current
    try:
        return core.parse_genders(settings["suggestGenders"])
    except ValueError as e:
        core.log("w", f"Suggest genders: {e}")
        return current


def configure(stash):
    """Plugin settings (chosen on Tools → StashNet) override the FACE_* environment variables."""
    global MATCH_THRESHOLD_CLIP
    try:
        settings = (stash.query(f'{{ configuration {{ plugins(include: ["{core.PLUGIN_ID}"]) }} }}')
                    ["configuration"]["plugins"] or {}).get(core.PLUGIN_ID) or {}
    except Exception as e:
        core.log("w", f"couldn't read plugin settings, using environment: {e}")
        return
    if setting_text(settings, "mlUrl"):
        core.ML_URL = setting_text(settings, "mlUrl").rstrip("/")
    if settings.get("matchThreshold"):
        core.MATCH_THRESHOLD = MATCH_THRESHOLD_CLIP = float(settings["matchThreshold"])
    if setting_text(settings, "workers"):
        core.WORKERS = core.worker_count(settings["workers"])
        search.THREADS = core.WORKERS
    core.AUTO_UPDATE = auto_update_setting(settings, core.AUTO_UPDATE)
    if settings.get("learnTags") is not None:
        core.LEARN_TAGS = settings["learnTags"] is not False and str(settings["learnTags"]).lower() != "false"
    core.FACE_LEARNING = face_learning_setting(settings, core.FACE_LEARNING)
    if settings.get("readText") is not None:
        core.READ_TEXT = core.text_choice(settings["readText"])
        core.READ_TEXT_CHOSEN = True
    if settings.get("textMaxMinutes") is not None:
        core.TEXT_MAX_MINUTES = core.text_minutes(settings["textMaxMinutes"])
    if settings.get("searchTypes") is not None:
        core.SEARCH_TYPES = core.search_types_setting(settings["searchTypes"])
    if settings.get("visualSearch") is not None:
        core.VISUAL_SEARCH = search_choice(settings["visualSearch"])
    if setting_text(settings, "databaseUrls"):
        core.LEGACY_DATABASE_URLS = core.LEGACY_DATABASE_URLS + [u for u in core.LIST_SPLIT.split(str(settings["databaseUrls"])) if u]
    core.SUGGEST_GENDERS = genders_setting(settings, core.SUGGEST_GENDERS)


def setting_text(settings, key):
    """A plugin setting as stripped text; "" when it isn't set."""
    value = settings.get(key)
    return "" if value is None else str(value).strip()


def face_stamp(mode):
    """What decides what Update performer gallery reads: a change of any makes its next run full."""
    return f"{core.RULES}|{core.MODEL}|{mode}|{core.MINE_SCENES}|{core.MINE_IMAGES}|{core.MAX_PER_PERFORMER}|{core.LEARN_FROM_SCENES}"


def preview_frame_files(stash, frames):
    """{preview url: its file} for the previews `frames` read from, downloaded once each; the caller removes them."""
    files = {}
    for url, at in frames:
        if isinstance(at, core.PreviewAt) and url not in files:
            f = tempfile.NamedTemporaryFile(suffix=".mp4", delete=False)
            with f:
                f.write(stash.get(url))
            files[url] = f.name
    return files


def ml_text_vector(text):
    return stashnet_ml.as_vector(stashnet_ml.ml_predict({"clip": {"textual": {"modelName": core.CLIP_MODEL}}}, text=text)["clip"])


def upscale_small(image_bytes):
    """Small pictures (thumbnails) enlarged so the detector finds their faces; others unchanged."""
    side = PROFILE_UPSCALE_BELOW
    cmd = ["ffmpeg", "-v", "error", "-i", "-", *stashnet_frames.ONE_FRAME,
           "-vf", f"scale='if(lt(max(iw,ih),{side}),iw*{side * 2}/max(iw,ih),iw)':-2:flags=lanczos",
           "-f", "image2pipe", "-c:v", "mjpeg", "-q:v", "2", "-"]
    out = subprocess.run(cmd, input=image_bytes, capture_output=True, timeout=60)
    return out.stdout if out.returncode == 0 and out.stdout else image_bytes


def profile_face(image_bytes):
    """The performer's face in a profile picture: the largest one, at a lower detection score than frames need
    (the picture is known to show the performer)."""
    faces = stashnet_ml.ml_faces(upscale_small(image_bytes), PROFILE_MIN_SCORE)
    return max(faces, key=lambda f: f[0][4])[1] if faces else None


def refresh_profiles(stash, gallery, performers):
    """Phase 1: profile pictures and the faces/ drop folder. Returns (rows, failed, changed performer ids)."""
    known_emb = {row["key"]: emb for row, emb in gallery.embeddings()}
    known_url = {row["key"]: row["url"] for row in gallery.rows}
    wanted = [*stashnet_gallery.local_profile_pictures(performers), *stashnet_gallery.folder_pictures(gallery.root, performers)]
    rows, failed, changed = [], 0, set()
    for n, (key, pid, name, url) in enumerate(wanted):
        core.log("p", 0.2 * n / max(len(wanted), 1))
        emb = known_emb.get(key)
        if known_url.get(key) != url or (emb is None and gallery.rules != core.RULES):
            changed.add(pid)
            try:
                emb = read_profile(stash, key, url)
            except Exception as e:
                url = None
                failed += 1
                core.log("w", f"{key}: {e}")
        rows.append(({"key": key, "id": pid, "name": name, "url": url,
                      "source": "folder" if key.startswith(stashnet_gallery.FOLDER_PREFIX) else "profile"}, emb))
    return rows, failed, changed


def read_profile(stash, key, url):
    """The face of one profile picture: a Stash URL, or a drop-folder file ("file:" URL)."""
    if not url.startswith("file:"):
        return profile_face(stash.get(url))
    with open(url[5:].rsplit("#", 1)[0], "rb") as f:
        emb = profile_face(f.read())
    if emb is None:
        core.log("w", f"{key}: no performer found")
    return emb


def items_for(pid, candidates, refs, seen, mode="all"):
    """One performer's next items, solo first: not seen yet, within the scene and image caps. Someone without a
    profile picture starts from solo items only. Learning from one item: a scene first (4 frames), else an image."""
    picker = stashnet_gallery.Picker(pid, refs, seen, mode)
    for candidate in candidates:
        picker.add(candidate)
    return picker.chosen()


def read_item(stash, frames):
    """Learnable faces per frame: [[(box, emb), ...], ...] (frames are kept in memory for the second learning
    pass). Raises if every frame failed."""
    result, errors, lengths = [], [], {}
    try:
        previews = preview_frame_files(stash, frames)
    except Exception as e:
        previews, errors = {}, [f"preview: {e}"]
    try:
        for path, seconds in frames:
            try:
                if isinstance(seconds, core.PreviewAt):
                    if path not in previews:
                        continue
                    local = previews[path]
                    lengths[local] = lengths.get(local) or stashnet_frames.video_length(local)
                    image = stashnet_frames.extract_frame(local, round(lengths[local] * seconds, 2))
                elif path.startswith(("http://", "https://")):
                    image = stash.get(path)
                else:
                    image = stashnet_frames.extract_frame(path, seconds)
                faces = stashnet_ml.ml_faces(image)
                result.append([(box, emb) for box, emb in faces if learnable(box)])
            except Exception as e:
                errors.append(str(e))
    finally:
        for local in previews.values():
            os.unlink(local)
    if errors and not result:
        raise RuntimeError(errors[0])
    return result


class Matcher:
    """Snapshot of the gallery at the start of mining, so one run can't learn from its own guesses."""

    def __init__(self, refs):
        self.refs = {pid: core.np.asarray(embs, core.np.float32) for pid, embs in refs.items() if len(embs)}
        self.ids = list(self.refs)
        self.centroids = core.np.asarray([core.unit(e.mean(axis=0)) for e in self.refs.values()], core.np.float32)

    def best(self, emb, pid):
        refs = self.refs.get(pid)
        return float((refs @ emb).max()) if refs is not None else -1.0

    def best_untagged(self, emb, tagged):
        scores = self.centroids @ emb if self.ids else []
        return max((float(sc) for pid, sc in zip(self.ids, scores) if pid not in tagged), default=-1.0)


def accept_faces(matcher, tagged, wanted, frames):
    """Faces of the tagged performers in `wanted` from one item: {pid: [(score, emb, frame index)]}.
    A face goes to the tagged performer it resembles most; it needs ACCEPT_SOLO/ACCEPT_MULTI, a margin over the
    other tagged performers, and no untagged known performer that resembles it clearly better. At most one face
    per performer per frame."""
    accepted = {}
    known = [pid for pid in tagged if pid in matcher.refs]
    threshold = ACCEPT_SOLO if len(tagged) == 1 else ACCEPT_MULTI
    tagged_set = set(tagged)
    for index, faces in enumerate(frames):
        best_in_frame = {}
        for box, emb in faces:
            owner = face_owner(matcher, emb, known, tagged_set, threshold) if learnable(box) else None
            if owner and owner[1] in wanted and owner[0] > best_in_frame.get(owner[1], (-1.0,))[0]:
                best_in_frame[owner[1]] = (owner[0], emb, index)
        for pid, face in best_in_frame.items():
            accepted.setdefault(pid, []).append(face)
    return accepted


def face_owner(matcher, emb, known, tagged, threshold):
    """(score, performer id) of the tagged performer a face clearly belongs to, or None: the best match must reach
    `threshold`, beat the next tagged performer by MULTI_MARGIN, and not lose clearly to an untagged one."""
    scores = sorted(((matcher.best(emb, pid), pid) for pid in known), reverse=True)
    if not scores:
        return None
    score, pid = scores[0]
    margin = score - scores[1][0] if len(scores) > 1 else 1.0
    if score < threshold or margin < MULTI_MARGIN:
        return None
    untagged = matcher.best_untagged(emb, tagged)
    if untagged >= UNTAGGED_GUARD and untagged >= score + MULTI_MARGIN:
        return None
    return score, pid


def bootstrap_faces(frames_by_item):
    """Faces for a performer with no reference yet, from solo items only: the largest face per frame, then the
    biggest group that agrees with each other across at least BOOTSTRAP_FRAMES frames (one clip is enough)."""
    candidates = []
    for key, frames in frames_by_item.items():
        for index, faces in enumerate(frames):
            faces = [f for f in faces if learnable(f[0])]
            if faces:
                _, emb = max(faces, key=lambda f: f[0][4])
                candidates.append((key, index, emb))
    best_group = []
    for _, _, emb in candidates:
        group = [c for c in candidates if float(emb @ c[2]) >= BOOTSTRAP_AGREE]
        if len(group) > len(best_group):
            best_group = group
    if len(best_group) < BOOTSTRAP_FRAMES:
        return []
    return [(1.0, emb, (key, index)) for key, index, emb in best_group]


def add_diverse(existing, new, cap):
    """Appends faces from `new` (best first) that aren't near-duplicates of `existing`, up to `cap` in total."""
    added = []
    for item in sorted(new, key=lambda n: n[0], reverse=True):
        if len(existing) + len(added) >= cap:
            break
        emb = item[1]
        if all(float(emb @ e) < DUPLICATE for e in existing) and all(float(emb @ a[1]) < DUPLICATE for a in added):
            added.append(item)
    return added


def mine(stash, profile_rows, kept_rows, mined, names, errors, mode="all", reading=None, items=None):
    """Phase 2: picks from `items` (Stash.tagged_items: every scene and image with performers, or a delta's) and
    learns their faces. Returns (new rows, failed items)."""
    refs = {}
    for row, emb in profile_rows + kept_rows:
        if emb is not None:
            refs.setdefault(row["id"], []).append(emb)
    # "all" reads the files, at full size; the other choices what Stash generated (previews, thumbnails)
    if items is None:
        items = stash.tagged_items(previews=mode != "all")
    picked = stashnet_gallery.pick_items(items, refs, mined, names, mode)
    read, failed = read_picked(stash, picked, mined, errors, "" if mode == "all" else core.PREVIEW_MARK, reading)
    learned = Learned(refs, names)
    matcher, bootstrap = Matcher(refs), {}
    for key, tagged, wanted, frames in read:
        learned.add_item(key, accept_faces(matcher, tagged, wanted, frames))
        if len(tagged) == 1 and tagged[0] in wanted and tagged[0] not in refs:
            bootstrap.setdefault(tagged[0], {})[key] = frames
    for pid, frames_by_item in bootstrap.items():
        learned.add(pid, bootstrap_faces(frames_by_item))
    # Second pass over the same frames: faces learned above (other angles, bootstrapped performers) let more of
    # them be recognised. The matcher is still a fixed snapshot, so this pass can't feed on itself.
    matcher = Matcher(learned.faces)
    for key, tagged, wanted, frames in read:
        learned.add_item(key, accept_faces(matcher, tagged, wanted, frames))
    return learned.rows, failed


READING = "reading"  # <data>/gallery/reading.jsonl and .f32: faces read by an update that hasn't finished yet


class Reading:
    """The faces an update has read so far, appended every SAVE_SECONDS: a stopped or failed update leaves them, and
    the next one takes an item from here instead of reading it again, when the frames it would read are the same.
    Each save appends only what was read since the last (reading.f32: the embeddings; reading.jsonl: a header, then
    one line per item, written after its embeddings so a cut-off save loses only its own items). Removed once the
    gallery is saved. The learning that follows reads everything as before, so the faces learned don't change."""

    def __init__(self, folder, mark):
        self.base, self.header = os.path.join(folder, READING), {"rules": core.RULES, "model": core.MODEL, "mark": mark}
        self.lines, self.vectors = self.base + ".jsonl", self.base + ".f32"
        self.saved, self.pending, self.at = {}, [], time.time()
        try:
            self.saved = self.load()
        except (OSError, ValueError, KeyError):
            self.saved = {}
        if not self.saved:
            self.remove()

    def load(self):
        """The items saved, up to the first one a cut-off save left incomplete; both files are cut back to there,
        so what's appended next follows whole items."""
        with open(self.lines, "rb") as f:
            raw = f.read().split(b"\n")[:-1]  # what follows the last newline is incomplete
        try:
            header = json.loads(raw[0]) if raw else None
        except ValueError:
            header = None
        if header != self.header:
            return {}
        vectors, out = core.np.fromfile(self.vectors, "<f4"), {}
        lines_end, at = len(raw[0]) + 1, 0
        for line in raw[1:]:
            try:
                item = json.loads(line)
                size = sum(len(boxes) for boxes in item["boxes"]) * item["dim"]
            except (ValueError, KeyError, TypeError):
                break
            if at + size > len(vectors):
                break
            embs = iter(vectors[at:at + size].reshape(-1, item["dim"]) if size else [])
            out[item["key"]] = (item["spec"], [[(list(box), next(embs)) for box in boxes] for boxes in item["boxes"]])
            at, lines_end = at + size, lines_end + len(line) + 1
        os.truncate(self.lines, lines_end)
        os.truncate(self.vectors, at * 4)
        return out

    @staticmethod
    def spec(frames):
        """What an item's frames are, to tell whether a saved read still stands."""
        return [[path, None if at is None else float(at), isinstance(at, core.PreviewAt)] for path, at in frames]

    def get(self, key, frames):
        saved = self.saved.get(key)
        return saved[1] if saved and saved[0] == self.spec(frames) else None

    def add(self, key, frames, faces):
        self.pending.append((key, self.spec(frames), faces))
        if time.time() - self.at >= core.SAVE_SECONDS:
            self.flush()

    def flush(self):
        self.at = time.time()
        if not self.pending:
            return
        os.makedirs(os.path.dirname(self.base), exist_ok=True)
        new = not os.path.exists(self.lines)
        embs = [core.np.asarray(emb, "<f4") for _, _, faces in self.pending for frame in faces for _, emb in frame]
        with open(self.vectors, "wb" if new else "ab") as f:
            for emb in embs:
                f.write(emb.tobytes())
        lines = [json.dumps(self.header)] if new else []
        for key, spec, faces in self.pending:
            dims = [len(emb) for frame in faces for _, emb in frame]
            lines.append(json.dumps({"key": key, "spec": spec, "dim": dims[0] if dims else 0,
                                     "boxes": [[list(box) for box, _ in frame] for frame in faces]}))
        with open(self.lines, "a") as f:
            f.write("".join(line + "\n" for line in lines))
        self.pending = []

    def remove(self):
        for path in (self.lines, self.vectors):
            with contextlib.suppress(FileNotFoundError):
                os.remove(path)


def read_picked(stash, picked, mined, errors, mark="", reading=None):
    """Reads the faces of each picked item, in order, and marks it examined for the performers it was picked for
    (its key and `mark`: PREVIEW_MARK when read from what Stash generated). An item `reading` (a Reading) already
    has is taken from it. Returns ([(key, tagged, wanted, frames)], failed items)."""
    def work(entry):
        key, (tagged, frames, wanted) = entry
        return key, tagged, wanted, read_item(stash, frames)

    read, failed, keys = [], 0, list(picked)
    with core.ThreadPoolExecutor(core.WORKERS) as pool:
        futures = [saved_or_read(pool, work, entry, reading) for entry in picked.items()]
        try:
            for n, future in enumerate(futures):
                core.log("p", 0.2 + 0.8 * n / max(len(futures), 1))
                try:
                    key, tagged, wanted, faces = future if isinstance(future, tuple) else future.result()
                except Exception as e:
                    failed += 1
                    errors[keys[n]] = str(e)[:200]
                    core.log("w", f"{keys[n]}: {e}")
                    continue
                read.append((key, tagged, wanted, faces))
                if reading and not isinstance(future, tuple):
                    reading.add(key, picked[key][1], faces)
                for pid in wanted:
                    mined.setdefault(pid, []).append(key + mark)
        finally:
            if reading:
                reading.flush()  # an update that fails here keeps what it read
    return read, failed


def saved_or_read(pool, work, entry, reading):
    """read_picked's item: what `reading` already has, as (key, tagged, wanted, faces), or its read, queued."""
    key, (tagged, frames, wanted) = entry
    saved = reading.get(key, frames) if reading else None
    return (key, tagged, wanted, saved) if saved is not None else pool.submit(work, entry)


class Learned:
    """The faces each performer has while mining, and the gallery rows of the ones learned on the way."""
    def __init__(self, refs, names):
        self.faces = {pid: list(embs) for pid, embs in refs.items()}
        self.names, self.rows = names, []

    def add_item(self, key, accepted):
        """Faces accept_faces found in one item: {pid: [(score, emb, frame index)]}."""
        for pid, faces in accepted.items():
            self.add(pid, [(score, emb, (key, index)) for score, emb, index in faces])

    def add(self, pid, faces):
        """Keeps the faces [(score, emb, (item key, frame index))] that add something new, up to the cap."""
        for _, emb, (key, index) in add_diverse(self.faces.setdefault(pid, []), faces, core.MAX_PER_PERFORMER):
            self.faces[pid].append(emb)
            self.rows.append(({"key": f"{key}#{index}:{pid}", "id": pid, "name": self.names[pid], "url": key,
                               "source": "mined"}, emb))


def refresh(conn, auto=False):
    with core.auto_state(conn) as state:
        state["started_at"] = time.time()
    try:
        return update_gallery(conn, auto)
    finally:
        with core.auto_state(conn) as state:
            state["finished_at"] = time.time()


def settle(conn, mode):
    """Before an update auto-update queued: waits until no edit has come in for AUTO_QUIET, so a bulk add ends first.
    Stash runs its jobs one at a time, so a job of Stash's own waiting (a Generate, an Identify) goes first: the update
    queues itself again behind it and returns False, and its items have their previews and sprites by the time it
    runs. Other plugins' tasks don't count, so two plugins that both make way can't pass each other forever."""
    started, told = time.time(), False
    while True:
        core.beat(conn)
        jobs = core.stash_jobs(conn)
        if jobs and any(status == "READY" and not description.startswith("Running plugin task: ")
                        for description, status in jobs):
            core.log("i", f"auto-update: {core.TASKS[mode]} waits for the Stash jobs queued after it")
            return not core.queue_task(conn, core.TASKS[mode])
        with core.auto_state(conn) as state:
            quiet = time.time() - (state.get("edited_at") or 0)
        if quiet >= AUTO_QUIET or time.time() - started >= AUTO_MAX_WAIT:
            return True
        if not told:  # Stash shows the job at 0% meanwhile: the log says why
            core.log("i", f"auto-update: {core.TASKS[mode]} starts once no edit has come in for {AUTO_QUIET} s")
            told = True
        time.sleep(min(AUTO_POLL, AUTO_QUIET - quiet))


def update_ended(conn, task):
    """A task ended: when it was the last of the updates auto-update queued and edits came in meanwhile, queues
    them again."""
    now = time.time()
    with core.auto_state(conn) as state:
        round_ = state.get("round") or {}
        if task not in (round_.get("left") or []):
            return
        round_["left"] = [t for t in round_["left"] if t != task]
        if task == core.SEARCH_TASK and round_.get("then"):  # Read text, waiting for the search update to end
            round_["left"] = [t for t in round_["left"] if t not in round_["then"] or core.queue_task(conn, t)]
            round_["then"] = []
        state["round"] = round_
        if not round_["left"] and state.get("again") and core.AUTO_UPDATE:
            core.queue_updates(conn, state, now)


def hook(conn, context=None):
    """A Stash hook: any add, edit or delete starts the auto-update. A deleted scene, image or marker is noted
    (record_deletion), as the update that follows only asks Stash for what changed."""
    stashnet_indexing.record_deletion(conn, context or {})
    return {"queued": core.start_update(conn, edited=True)}


def update_gallery(conn, auto=False):
    """Task "Update performer gallery". Run by auto-update, it picks only from the scenes and images Stash changed
    since its last listing (delta_tagged_items); by hand, daily, or after a change of what it reads, from all."""
    core.lower_priority()
    mode = core.learning(core.data_dir(conn))
    if mode == "off":
        core.log("i", "Performers is off (Tools → StashNet): nothing to update")
        return {"performers": 0, "learned": 0, "new": 0, "failed": 0}
    if mode not in (None, "databases") and not stashnet_ml.ml_reachable():
        raise RuntimeError(f"The ML server (Immich ML or stashnet-ml) isn't reachable at {core.ML_URL}")
    stash, gallery = core.Stash(conn), stashnet_gallery.Gallery(conn)
    os.makedirs(os.path.join(gallery.root, "external"), exist_ok=True)
    stashnet_sources.download_databases(gallery.root, [e["url"] for e in stashnet_sources.linked_indexes(gallery.root)])
    stashnet_sources.update_from_catalogs(gallery.root)
    performers = stash.performers()
    if mode in (None, "databases"):
        return update_without_learning(gallery, performers)
    names = {p["id"]: p["name"] for p in performers}
    profile_rows, failed, changed = refresh_profiles(stash, gallery, performers)
    mined = {pid: keys for pid, keys in gallery.mined.items() if pid in names and pid not in changed}
    kept_rows = [(row, emb) for row, emb in gallery.embeddings()
                 if row.get("source") == "mined" and row["id"] in mined]
    for row, _ in kept_rows:
        row["name"] = names[row["id"]]
    errors, stamp, started = {}, face_stamp(mode), time.time()
    listing, since = stashnet_indexing.update_mode(conn, core.FACE_TASK, auto, stamp)
    items = None if listing == "full" else core.delta_tagged_items(
        stash, mode != "all", since, changed, people.read_json(os.path.join(gallery.root, "gallery", core.RETRY_FILE), {}))
    core.log("i", f"performer gallery: {'picking from every scene and image' if items is None else 'picking from what changed'}")
    reading = Reading(gallery.dir, "" if mode == "all" else core.PREVIEW_MARK)
    new_rows, mine_failed = (mine(stash, profile_rows, kept_rows, mined, names, errors, mode, reading, items)
                             if core.LEARN_FROM_SCENES else ([], 0))
    core.write_errors(os.path.join(gallery.root, "gallery", core.RETRY_FILE), errors)
    rows = profile_rows + kept_rows + new_rows
    gallery.save(rows, mined)
    reading.remove()  # the gallery has it all now
    built = stashnet_gallery.build_index(gallery, performers, reuse=True)
    core.log("i", f"people database: {built['people']} people ({built['local']} of them yours)")
    performers_with_face = len({r["id"] for r, e in rows if e is not None})
    faces = sum(1 for _, e in rows if e is not None)
    failed += mine_failed
    retry = f", {failed} failed and will be retried next update" if failed else ""
    core.log("i", f"performer gallery: {performers_with_face} performers · {faces} pictures "
             f"({len(new_rows)} new from scenes/images{retry})")
    stashnet_indexing.listing_done(conn, core.FACE_TASK, listing, started, stamp)
    return {"mode": listing, "performers": performers_with_face, "learned": faces, "new": len(new_rows), "failed": failed}


def update_without_learning(gallery, performers):
    """Performers: databases, or not chosen yet. Nothing of your library is read: faces learned before are kept as they are, and the
    people database is built again from them and the performer indexes."""
    faces = iter(gallery.vectors)
    gallery.save([(row, next(faces) if row["face"] else None) for row in gallery.rows], gallery.mined)
    built = stashnet_gallery.build_index(gallery, performers, reuse=True)
    core.log("i", f"people database: {built['people']} people ({built['local']} of them yours); "
             "faces aren't learned from your library (Performers: performer indexes only, or not chosen yet)")
    learned = [row for row in gallery.rows if row["face"]]
    return {"performers": len({row["id"] for row in learned}), "learned": len(learned), "new": 0, "failed": 0}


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
        out = subprocess.run(cmd, input=image, capture_output=True, timeout=30)
    except (OSError, subprocess.SubprocessError) as e:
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

    def answer(problem, faces=(), frames=0):
        return {"problem": problem, "faces": list(faces), "frames": frames}

    index = stashnet_gallery.load_index(stash, gallery)
    if index is None:
        return answer("gallery_empty")
    try:
        read = identify_frames(stash, args, item)
    except urllib.error.HTTPError as e:
        return answer(ml_problem(e, "faces"))
    except (urllib.error.URLError, TimeoutError, ConnectionError):
        read = None
    if read is None:
        return answer("ml_unreachable")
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
        match["handle"] = (on_screen.get(("local", match["id"])) if match["local"] else None) or next(
            (on_screen[(x["endpoint"], x["stash_id"])] for x in match["stash_ids"]
             if (x["endpoint"], x["stash_id"]) in on_screen), None)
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
        return {"problem": ml_problem(e, "search"), "tag": None, "results": [], "total": 0}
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
    file = item_file(stash, item)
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
        return None, ml_problem(e, "search")
    except (urllib.error.URLError, TimeoutError, ConnectionError):
        return None, "ml_unreachable"


FOR_YOU_SAMPLE = 100  # liked items picked at random per call, so the feed changes from call to call
FAVORITE_TAG = "StashGifs Favorite"  # the tag StashGifs' heart adds
FAVORITE_WEIGHT = 1.0  # a heart counts like a top rating


def liked_items(stash):
    """([(kind, id, weight)], {marker ids}) for every scene and image rated above 60 or with an O-count, weighted
    rating/100 + 0.3 per O (up to five) like StashGifs does, plus every scene, image and marker with StashGifs' heart
    (FAVORITE_WEIGHT more), and the markers of those scenes and the hearted markers."""
    rated = "{rating100: {value: 60, modifier: GREATER_THAN}}"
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
            weight = (row.get("rating100") or 0) / 100 + 0.3 * min(row.get("o_counter") or 0, 5)
            if weight > 0:
                out[(kind, str(row["id"]))] = weight
                markers.update(str(m["id"]) for m in row.get("scene_markers") or [])
    for kind, item_id in favorite_items(stash):
        out[(kind, item_id)] = out.get((kind, item_id), 0) + FAVORITE_WEIGHT
        if kind == "marker":
            markers.add(item_id)
    return [(kind, item_id, weight) for (kind, item_id), weight in out.items()], markers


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


def liked_sample(index, liked, rng, size=FOR_YOU_SAMPLE):
    """Unit vectors of up to `size` liked items that are in the index, picked at random, a better liked item more
    often. An item with several frames is the average of them."""
    stored, vectors = index.item_vectors(items=[(kind, item_id) for kind, item_id, _ in liked])
    weight = {(kind, item_id): w for kind, item_id, w in liked}
    found = [(vectors[n], weight[item]) for n, item in enumerate(stored)]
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
    liked, liked_markers = liked_items(core.Stash(conn))
    sample = liked_sample(index, liked, core.np.random.default_rng(args.get("seed")))
    if not sample:
        return {"problem": "nothing_liked", "results": [], "total": 0}
    sample = core.np.stack(sample).T
    exclude = {(kind, item_id) for kind, item_id, _ in liked} | {("marker", m) for m in liked_markers}
    types, (offset, limit) = search_types(args), stashnet_reading.page_arg(args, 500)
    return {"problem": None,
            "results": index.rank_by(lambda vectors: (vectors @ sample).max(axis=1), types,
                                     offset + limit, exclude)[offset:],
            "total": index.count(types, exclude)}


def check_ml(args):
    """Whether an ML server answers at `url`, before it is saved as the ML server address (Tools → StashNet)."""
    url = str(args.get("url") or "").strip()
    if not url.startswith(("http://", "https://")):
        return {"reachable": False, "problem": "not_a_url"}
    return {"reachable": stashnet_ml.ml_reachable(url), "problem": None}


BLAS_THREADS = ("OPENBLAS_NUM_THREADS", "OMP_NUM_THREADS", "MKL_NUM_THREADS")


def apply_features(root):
    """Text is read only while Text reading is on (Visual search needn't be). The search index is read at the
    chosen level."""
    core.READ_TEXT = core.text_feature(root) or False
    core.SEARCH_LEVEL = core.search_feature(root) or "all"


PAGED_MODES = ("search", "similar", "for_you", "studio", "text", "unmatched")  # take offset and answer a total
FEATURE_MODES = {"identify": ("faces", "faces_off"), "search": ("search", "search_off"),
                 "similar": ("search", "search_off"), "for_you": ("search", "search_off"),
                 "duplicates": ("search", "search_off"), "find_duplicates": ("search", "search_off")}


SEARCH_NAME = "Visual search"
SETUP_NAMES = {"update_faces": "Performers", "update_search": SEARCH_NAME, "find_duplicates": SEARCH_NAME,
               "update_text": "Text reading"}


def not_set_up(root, mode):
    """The message a task fails with while its feature hasn't been chosen on Settings → Tools → StashNet, else None."""
    name = SETUP_NAMES.get(mode)
    chosen = {"Performers": core.learning, SEARCH_NAME: core.search_feature, "Text reading": core.text_feature}.get(name)
    if chosen and chosen(root) is None:
        return f"StashNet isn't set up yet: open Settings → Tools → StashNet and choose {name} before running this task"
    return None


def feature_off(root, mode):
    """The problem a mode answers with when its feature is turned off (faces_off, search_off), else None."""
    feature, problem = FEATURE_MODES.get(mode, (None, None))
    if feature == "faces" and core.learning(root) == "off":
        return problem
    if feature == "search" and core.search_feature(root) is False:
        return problem
    return None


def without_numpy(mode, args):
    """What a mode answers when numpy couldn't be installed; a task fails, so that Stash says why."""
    return empty_answer(mode, args, "needs_numpy")


def empty_answer(mode, args, problem):
    """A mode's answer with nothing in it and why (`problem`); a task has none, so it fails and Stash says why."""
    empty = {"identify": ("faces",), "search": ("results",), "similar": ("results",), "for_you": ("results",),
             "duplicates": ("copies", "cut_of", "cuts", "markers") if args.get("item") is not None else ("groups",),
             "studio": ("items",), "text": ("items",), "unmatched": ("items",)}
    if mode not in empty:  # a task: it fails, and Stash's log says why
        raise RuntimeError({"search_off": "Visual search is off: turn it on under Settings → Tools → StashNet",
                            "faces_off": "Performers is off: turn it on under Settings → Tools → StashNet"}.get(
            problem, "numpy couldn't be installed (pip needs internet on the first run)"))
    frames = {"identify": {"frames": 0}, "search": {"tag": None}, "studio": {"read": 0}, "text": {"read": 0}, "unmatched": {"read": 0}}
    frames = {**frames.get(mode, {}), **({"total": 0} if mode in PAGED_MODES else {})}
    return {"problem": problem, **{key: [] for key in empty[mode]}, **frames}


def run_task(conn, mode, run):
    """A task's error only reaches Stash's log, so keep the last one for health to show, until a run succeeds."""
    error = None
    core.log("i", f"StashNet {core.VERSION}: {core.TASKS.get(mode, mode)} started")
    if mode in core.TASKS:
        core.beat(conn)
    try:
        return run(conn)
    except Exception as e:
        error = str(e)
        raise
    finally:
        with core.auto_state(conn) as state:
            errors = {key: value for key, value in (state.get("errors") or {}).items() if key != mode}
            state["errors"] = {**errors, mode: error} if error else errors
        task = core.TASKS.get(mode)
        if task:
            update_ended(conn, task)


def main():
    payload = json.load(sys.stdin)
    conn, args = payload.get("server_connection") or {}, payload.get("args") or {}
    mode = args.get("mode", "health")
    try:
        configure(core.Stash(conn))
        apply_features(core.data_dir(conn))
        if args.get("hookContext") is not None:  # before numpy: a bulk edit runs one hook per item
            print(json.dumps({"output": hook(conn, args["hookContext"])}))
            return
        for name in BLAS_THREADS:  # before numpy loads: ranking the index mustn't take every core from Stash
            os.environ.setdefault(name, str(core.WORKERS))
        core.np = people.ensure_numpy(core.data_dir(conn))
        if mode in core.TASKS and args.get("auto") and not settle(conn, mode):
            print(json.dumps({"output": {"deferred": True}}))
            return
        handlers = {"identify": lambda: identify(conn, args),
                    "update_faces": lambda: run_task(conn, mode, lambda c: refresh(c, bool(args.get("auto")))),
                    "health": lambda: stashnet_checks.health(conn, args),
                    "update_search": lambda: run_task(conn, mode, lambda c: stashnet_indexing.build_search(c, bool(args.get("auto")))),
                    "update_text": lambda: run_task(conn, mode, lambda c: stashnet_reading.build_text(c, bool(args.get("auto")))),
                    "search": lambda: search_text(conn, args), "similar": lambda: similar(conn, args),
                    "for_you": lambda: for_you(conn, args),
                    "duplicates": lambda: stashnet_duplicates.duplicates(conn, args),
                    "find_duplicates": lambda: run_task(conn, mode, lambda c: stashnet_duplicates.find_duplicates(c, args)),
                    "studio": lambda: stashnet_reading.studio(conn, args),
                    "text": lambda: stashnet_reading.text_mode(conn, args),
                    "unmatched": lambda: stashnet_reading.unmatched_mode(conn, args),
                    "sources": lambda: stashnet_sources.list_sources(conn),
                    "add_index": lambda: stashnet_sources.add_index(conn, args),
                    "remove_index": lambda: stashnet_sources.remove_index(conn, args),
                    "check_ml": lambda: check_ml(args)}
        if mode not in handlers:
            raise ValueError(f"unknown mode {mode}")
        if core.np is None and mode not in ("health", "sources", "add_index", "remove_index", "check_ml"):
            print(json.dumps({"output": without_numpy(mode, args)}))
            return
        setup = not args.get("auto") and not_set_up(core.data_dir(conn), mode)
        if setup:
            def refuse(c):
                raise RuntimeError(setup)
            run_task(conn, mode, refuse)
        off = feature_off(core.data_dir(conn), mode)
        if off:
            print(json.dumps({"output": empty_answer(mode, args, off)}))
            return
        print(json.dumps({"output": handlers[mode]()}))
    except Exception as e:
        print(json.dumps({"error": f"StashNet {core.VERSION}: {e}"}))


if __name__ == "__main__":
    main()
