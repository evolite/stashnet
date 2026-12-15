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
import collections
import contextlib
import datetime
import functools
import gzip
import hashlib
import heapq
import io
import json
import os
import queue
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
import zipfile
import zlib
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
# Sibling modules: one file lock on Linux, macOS and Windows; the unified people index; the visual search index.
import filelock  # noqa: E402
import learned  # noqa: E402
import people  # noqa: E402
import search  # noqa: E402
import stashnet_text as text  # noqa: E402
import stashnet_index  # noqa: E402
import textdb  # noqa: E402

np = None  # numpy, set by main() (people.ensure_numpy)
PLUGIN_ID = "stashnet"
VERSION = "0.28.0"
API = 2  # reported by health; raised when a change breaks callers (2: 0.19 renamed the index modes)
# What callers can rely on, reported by health. Add a name for each new mode, argument or result field; never reuse
# one, and drop one only with its mode (docs/developers/plugin-api.md, "Capabilities").
CAPABILITIES = ["identify", "search", "similar", "for_you", "duplicates", "find_duplicates", "health", "update_faces", "update_search",
                "sources", "add_index", "remove_index", "studio", "text", "check_ml", "update_text", "unmatched"]
DATA_DIR = "stashnet"
MANIFEST = people.MANIFEST
IMAGE_KEY = "image:"
SCENE_KEY = "scene:"
PART = ".part"  # a file being written, renamed into place when done
PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"
ONE_FRAME = ("-frames:v", "1")
LIST_SPLIT = re.compile(r"[\s,]+")


def env(name, default, kind=float):
    return kind(os.environ.get(name, default))


ML_URL = os.environ.get("FACE_ML_URL", "http://immich-ml:3003").rstrip("/")
RETRY_FILE = "retry.json"  # what failed for a reason that can pass; tried again next update
FAILED_FILE = "failed.json"  # what can never be read
LEARN_FROM_SCENES = True  # off only in tests
MODEL = "buffalo_l"  # every performer index (yours and those you add) is built with it; not a setting
# Visual search. SigLIP ViT-B-16 at 384 px: SigLIP2 and the SO400M models have text encoders of 1.1 GB and more,
# which Immich ML couldn't prepare for an AMD GPU next to the face models in 32 GB of RAM.
CLIP_MODEL = "ViT-B-16-SigLIP-384__webli"
SCENE_FRAME_EVERY = env("SEARCH_SCENE_FRAME_EVERY", "60")  # seconds of video per indexed frame
SCENE_FRAMES = (3, env("SEARCH_SCENE_FRAMES_MAX", "12", int))  # fewest and most frames per scene without a sprite
# A scene is read from Stash's scrubber sprite: 81 tiles of 160 px, one every duration/81 seconds. Measured on one
# scene, each tile's vector is closest to the full 1280 px frame of its moment (0.83-0.87, against at most 0.82 for
# the scene's other frames), so tiles keep what is shown while covering the whole scene, without decoding video.
# Bump when the way scenes are read changes: they are read again.
SCENE_RULES = 2
# A marker or clip is read from frames spread over it, so a search finds what it shows after its first moment: one
# per CLIP_FRAME_EVERY seconds, within CLIP_SEARCH_FRAMES. A marker without an end covers MARKER_LENGTH seconds.
CLIP_FRAME_EVERY = env("SEARCH_CLIP_FRAME_EVERY", "4")
CLIP_SEARCH_FRAMES = (3, env("SEARCH_CLIP_FRAMES_MAX", "8", int))
MARKER_LENGTH = 20  # also the length of Stash's marker preview, which a marker's first 20 s are read from
# Bump when the way markers and clips are read changes: they are read again (pictures already in the index that are
# read the same way keep their vectors).
CLIP_RULES = 1
# Visual search levels (Tools → StashNet): every how-many-th sprite tile of a scene is read, and the most frames of
# a clip. Markers are read in full at every level. Measured on 158k pictures (Accuracy): fewer reads 77k with 97% of
# the tag search quality, quick 51k with 95%; a scene's moment is placed to ~1 min and ~4 min instead of 26 s.
SEARCH_LEVELS = {"all": (1, CLIP_SEARCH_FRAMES[1]), "fewer": (3, 3), "quick": (9, 2)}
SEARCH_LEVEL = "all"
# The model sees 384 px, so frames for search are decoded with their short side at most SEARCH_SIDE (faces need
# more: FACE_SCALE). Measured on a 1080p file: ~15% less ffmpeg CPU and faster Immich ML calls than 1280 px.
SEARCH_SIDE = 448
SEARCH_SCALE = (f"scale='if(gt(iw,ih),-2,min({SEARCH_SIDE},iw))':'if(gt(iw,ih),min({SEARCH_SIDE},ih),-2)'"
                ":flags=bilinear")
FACE_SCALE = "scale='min(1280,iw)':-2"
# A clip or a short stretch of a scene is decoded by one ffmpeg run (its keyframes, keeping the ones needed): about
# 3x less CPU than a run per frame for clips, 1.5x for 20 s of a scene. Past these lengths, decoding every keyframe
# costs more than seeking to each frame: scenes are larger files (53 s of one took 2.7 s, seeking 1.0 s).
ONE_RUN_UPTO = {"clip": 120, "scene": 30}
# The search index build decodes on the CPU and embeds on Immich ML's GPU; with 3 workers both sat half idle, so
# it reads WORKERS items at once. Immich ML takes one picture per request, and 4 at once already reach its
# throughput, so more are held back (leaving room for identify and search calls during a build).
ML_SEARCH_SLOTS = threading.Semaphore(env("SEARCH_ML_REQUESTS", "4", int))
MIN_FACE_SCORE = env("FACE_MIN_SCORE", "0.7")
# Text in frames (the studio mode, stashnet_text.py): PaddleOCR's PP-OCRv5 mobile, which Immich ML downloads by default and
# stashnet-ml serves too, with the options measured in #29
OCR_MODEL = "PP-OCRv5_mobile"
OCR_ENTRIES = {"ocr": {"detection": {"modelName": OCR_MODEL, "options": {"maxResolution": 736, "minScore": 0.5}},
                       "recognition": {"modelName": OCR_MODEL, "options": {"minScore": 0.8}}}}
TEXT_FRAMES = (0.03, 0.25, 0.5, 0.75, 0.97)  # where a video is read: averaged into one picture, else one by one
TEXT_FILE, TEXT_RETRY_FILE, TEXT_FAILED_FILE = "text.json", "text-retry.json", "text-failed.json"  # text.json: before 0.23.0
# Matching compares faces with each performer's average face, averaged over CLIP_FRAMES frames of a clip. The
# default 0.25 favours finding the performer, since a person picks from the list; 0.35 and 0.40 put fewer wrong
# performers on top (docs: Configuration, Choosing a match threshold).
MATCH_THRESHOLD = env("FACE_MATCH_THRESHOLD", "0.25")
MATCH_THRESHOLD_CLIP = env("FACE_MATCH_THRESHOLD_CLIP", "0.25")
CLIP_FRAMES = env("FACE_CLIP_FRAMES", "8", int)
SAVE_SECONDS = 60  # every update (faces, search index, text) stores what it has read at least this often
SEARCH_SLOW_SECONDS = 600  # an item read for longer than this is named in the log, once
SEARCH_FAILS_IN_A_ROW = 20  # items failing in a row (not for good) that stop an update: the ML server is down
SEARCH_TIMEOUTS = 3  # updates in a row an item times out in before it waits until it changes (failed.json)
MINE_SCENES = env("FACE_MINE_SCENES", "8", int)
MINE_IMAGES = env("FACE_MINE_IMAGES", "12", int)
MINE_FRAMES = (0.15, 0.38, 0.62, 0.85)[: env("FACE_MINE_FRAMES", "4", int)]
MAX_PER_PERFORMER = env("FACE_MAX_PER_PERFORMER", "16", int)
# Face learning, speed against accuracy: how much of your library Update performer gallery reads. all (up to MINE_SCENES
# scenes and MINE_IMAGES images per performer, from the files), previews (as many, from what Stash generated), one
# (their profile picture and one scene, else one image, from what Stash generated: ~9 times less) or databases
# (nothing: the performer indexes alone). How they compare: docs, Accuracy.
# Chosen on the Tools page (the faceLearning setting); until then nothing is read, unless faces were learned before.
LEARNING_MODES = ("off", "databases", "one", "previews", "all")
PREVIEW_MARK = "~preview"  # an item in mined.json read from what Stash generated: "all" reads its file again
FACE_LEARNING = os.environ.get("FACE_LEARNING", "").strip().lower()
FACE_LEARNING = FACE_LEARNING if FACE_LEARNING in LEARNING_MODES else ""


def learning(root):
    """The Performers feature: the setting (off, databases, one, previews, all), else "all" where faces were learned before it
    existed, else None (not chosen yet: nothing is read)."""
    if FACE_LEARNING:
        return FACE_LEARNING
    return "all" if people.read_json(os.path.join(root, "gallery", MANIFEST), {}).get("performers") else None


def reads_nothing(root):
    return learning(root) in (None, "off", "databases")


# The Visual search and Text reading features once chosen (visualSearch: a level of SEARCH_LEVELS or False; readText:
# "files", "previews" or False), else None. A library with a search index from before they could be chosen has Visual search at
# "all" and Text reading as it was.
VISUAL_SEARCH = None
READ_TEXT_CHOSEN = "FACE_READ_TEXT" in os.environ


def search_choice(value):
    """The visualSearch setting: a level (quick, fewer, all), or False for off; true counts as all."""
    text = str(value).strip().lower()
    if value is True or text == "true":
        return "all"
    if text in SEARCH_LEVELS:
        return text
    return False


def search_feature(root):
    if VISUAL_SEARCH is not None:
        return VISUAL_SEARCH
    return "all" if os.path.exists(os.path.join(root, "search", MANIFEST)) else None


def text_feature(root):
    """Text reading's choice; it doesn't need Visual search (it has its own task, Read text)."""
    if READ_TEXT_CHOSEN:
        return READ_TEXT
    return False if os.path.exists(os.path.join(root, "search", MANIFEST)) else None


def features(root):
    """What health reports: each feature's choice, None while not chosen."""
    return {"faces": learning(root), "search": search_feature(root), "text": text_feature(root)}


def cpu_limit(cgroup="/sys/fs/cgroup"):
    """The CPUs a container limit (docker --cpus, cgroup v2 or v1) allows, or None without one."""
    try:
        with open(os.path.join(cgroup, "cpu.max")) as f:
            quota, period = f.read().split()[:2]
        if quota != "max":
            return max(1, -(-int(quota) // int(period)))
    except (OSError, ValueError):
        pass
    try:
        with open(os.path.join(cgroup, "cpu", "cpu.cfs_quota_us")) as f:
            quota = int(f.read())
        with open(os.path.join(cgroup, "cpu", "cpu.cfs_period_us")) as f:
            period = int(f.read())
        if quota > 0 and period > 0:
            return max(1, -(-quota // period))
    except (OSError, ValueError):
        pass
    return None


def available_cpus():
    """The CPU cores Stash may use: those it's pinned to (--cpuset-cpus), within a container's CPU limit (--cpus)."""
    try:
        count = len(os.sched_getaffinity(0))
    except (AttributeError, OSError):
        count = os.cpu_count() or 2
    limit = cpu_limit()
    return min(count, limit) if limit else count


def worker_count(value):
    """Items read at once by the performer gallery and search index updates; 0 (the default) is half the CPU cores
    Stash may use."""
    count = int(float(value))
    return count if count > 0 else max(1, available_cpus() // 2)


WORKERS = worker_count(os.environ.get("FACE_WORKERS", "0"))
search.THREADS = WORKERS
AUTO_UPDATE = os.environ.get("FACE_AUTO_UPDATE", "").lower() in ("1", "true", "yes", "on") or \
    env("FACE_AUTO_UPDATE_HOURS", "0") > 0  # the old hours setting turns it on
# Learn your tags (the learnTags setting, on unless turned off): Update search index learns a query per tag
# (learned.py, ~7 s for 16,000 tagged items, nothing when nothing changed); off, searches read tag names as words.
LEARN_TAGS = os.environ.get("FACE_LEARN_TAGS", "").lower() not in ("0", "false", "no", "off")


def search_types_setting(value):
    """The searchTypes setting: what Update search index reads, as a tuple in search.TYPES' order. Empty, or nothing
    it knows, means all of them."""
    given = value if isinstance(value, (list, tuple)) else LIST_SPLIT.split(str(value or ""))
    return tuple(t for t in search.TYPES if t in given) or tuple(search.TYPES)


# What the search index holds (the searchTypes setting): markers, images and scenes unless only some are chosen. A
# type taken out leaves the index at the next update, and isn't searched or compared for duplicates.
SEARCH_TYPES = search_types_setting(os.environ.get("FACE_SEARCH_TYPES", ""))
def text_choice(value):
    """The readText setting: "files" (true counts as files), "previews", or False for off."""
    value = str(value).strip().lower()
    if value in ("1", "true", "yes", "on", "files"):
        return "files"
    return "previews" if value == "previews" else False


READ_TEXT = text_choice(os.environ.get("FACE_READ_TEXT", ""))


def text_minutes(value):
    """The textMaxMinutes setting: Read text reads scenes and clips up to this many minutes long; 0 reads all."""
    try:
        return max(0, int(float(value)))
    except (TypeError, ValueError):
        return 0


TEXT_MAX_MINUTES = text_minutes(os.environ.get("FACE_TEXT_MAX_MINUTES", "0"))


def text_to_read(sources, stored):
    """What Read text works on of a page of Stash.text_source_pages ([(code, source)]; `stored`: {code: src} of
    their text read before): all of it, but with a longest length (textMaxMinutes) a longer scene or clip only when
    its text is already read, so that text is kept rather than dropped."""
    if not TEXT_MAX_MINUTES:
        return sources
    limit = TEXT_MAX_MINUTES * 60
    return [(code, source) for code, source in sources
            if not source[2] or source[2] <= limit or stored.get(code) == source[0]]
AUTO_DAILY = 24 * 3600  # with nothing edited, auto-update still runs this often (new performer indexes)
FACE_TASK = "Update performer gallery"
SEARCH_TASK = "Update search index"
TEXT_TASK = "Read text"  # auto-update queues it after SEARCH_TASK has ended, not beside it
TASKS = {"update_faces": FACE_TASK, "update_search": SEARCH_TASK, "update_text": TEXT_TASK}
AUTO_STALE = 20 * 60  # updates queued or last heard from this long ago are taken as dead (killed, cancelled)
AUTO_QUIET = 30  # an auto-update starts once no edit has come in for this long: a bulk edit ends first
AUTO_POLL = 5  # while it waits, it looks this often whether edits stopped or other Stash jobs are waiting
AUTO_MAX_WAIT = 3600  # edits that never stop: it runs anyway after this long
# A suggestion fetches all its clip frames at once: ffmpeg decodes on the CPU (16 cores here), Immich runs on the
# GPU, so 7 frames take one round instead of three (4K: 1.3 s -> 0.6 s).
# the frame on screen was picked by the user, so it counts this many times; the other frames come from the
# CLIP_WINDOW seconds around it when its time is known
CURRENT_WEIGHT = env("FACE_CURRENT_WEIGHT", "2", float)
TRACK_SIMILARITY = env("FACE_TRACK_SIMILARITY", "0.4", float)  # how alike a face in another frame must be to count as the same person
CLIP_WINDOW = env("FACE_CLIP_WINDOW", "12", float)
IDENTIFY_WORKERS = env("FACE_IDENTIFY_WORKERS", str(max(1, CLIP_FRAMES - 1)), int)
# Tagging already confirms who is in an item, so a face only has to resemble the tagged performer: different
# people score >= 0.25 against each other in under 0.1% of pairs (buffalo_l). It's still rejected when it
# resembles another tagged performer, or an untagged known performer clearly better (UNTAGGED_GUARD).
ACCEPT_SOLO = env("FACE_ACCEPT_SOLO", "0.25")
ACCEPT_MULTI = env("FACE_ACCEPT_MULTI", "0.30")
MULTI_MARGIN = 0.05
UNTAGGED_GUARD = 0.35
DUPLICATE = 0.92
BOOTSTRAP_FRAMES = 3
BOOTSTRAP_AGREE = 0.40
PROFILE_MIN_SCORE = 0.5
PROFILE_UPSCALE_BELOW = 480
# Bump when the learning rules change: items examined under older rules are examined again.
RULES = 2
LEARN_MIN_HEIGHT = env("FACE_LEARN_MIN_HEIGHT", "90")
LEARN_MIN_SCORE = env("FACE_LEARN_MIN_SCORE", "0.8")


def learnable(box):
    """Only sharp, reasonably large faces are learned; small or doubtful ones give noisy embeddings."""
    return box[3] - box[1] >= LEARN_MIN_HEIGHT and box[5] >= LEARN_MIN_SCORE


def log(level, msg):
    print(f"\x01{level}\x02{msg}", file=sys.stderr, flush=True)


def unit(v):
    n = float(np.linalg.norm(v))
    return v / n if n else v


# links from before databases were managed in Tools → StashNet, moved into databases.json once
LEGACY_DATABASE_URLS = [u for u in LIST_SPLIT.split(os.environ.get("FACE_DATABASE_URLS", "")) if u]
GENDERS = {"FEMALE", "MALE", "TRANSGENDER_FEMALE", "TRANSGENDER_MALE", "INTERSEX", "NON_BINARY"}


def parse_genders(value):
    """Stash genders from a list or a comma-separated text, any case, spaces or underscores; empty: everyone."""
    items = value if isinstance(value, list) else re.split(r"[,;]+", str(value or ""))
    chosen = {re.sub(r"[\s-]+", "_", str(g).strip()).upper() for g in items if str(g).strip()}
    unknown = chosen - GENDERS
    if unknown:
        raise ValueError(f"unknown gender {', '.join(sorted(unknown))}: use {', '.join(sorted(GENDERS))}")
    return chosen


SUGGEST_GENDERS = parse_genders(os.environ.get("FACE_SUGGEST_GENDERS", ""))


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
    if mode not in LEARNING_MODES:
        log("w", f"Performers: {mode!r} isn't one of {', '.join(LEARNING_MODES)}; using {current or 'none'}")
        return current
    return mode


def genders_setting(settings, current):
    if not setting_text(settings, "suggestGenders"):
        return current
    try:
        return parse_genders(settings["suggestGenders"])
    except ValueError as e:
        log("w", f"Suggest genders: {e}")
        return current


def configure(stash):
    """Plugin settings (chosen on Tools → StashNet) override the FACE_* environment variables."""
    global ML_URL, MATCH_THRESHOLD, MATCH_THRESHOLD_CLIP, WORKERS, LEGACY_DATABASE_URLS, \
        AUTO_UPDATE, SUGGEST_GENDERS, READ_TEXT, FACE_LEARNING, VISUAL_SEARCH, READ_TEXT_CHOSEN, LEARN_TAGS, \
        TEXT_MAX_MINUTES, SEARCH_TYPES
    try:
        settings = (stash.query(f'{{ configuration {{ plugins(include: ["{PLUGIN_ID}"]) }} }}')
                    ["configuration"]["plugins"] or {}).get(PLUGIN_ID) or {}
    except Exception as e:
        log("w", f"couldn't read plugin settings, using environment: {e}")
        return
    if setting_text(settings, "mlUrl"):
        ML_URL = setting_text(settings, "mlUrl").rstrip("/")
    if settings.get("matchThreshold"):
        MATCH_THRESHOLD = MATCH_THRESHOLD_CLIP = float(settings["matchThreshold"])
    if setting_text(settings, "workers"):
        WORKERS = worker_count(settings["workers"])
        search.THREADS = WORKERS
    AUTO_UPDATE = auto_update_setting(settings, AUTO_UPDATE)
    if settings.get("learnTags") is not None:
        LEARN_TAGS = settings["learnTags"] is not False and str(settings["learnTags"]).lower() != "false"
    FACE_LEARNING = face_learning_setting(settings, FACE_LEARNING)
    if settings.get("readText") is not None:
        READ_TEXT = text_choice(settings["readText"])
        READ_TEXT_CHOSEN = True
    if settings.get("textMaxMinutes") is not None:
        TEXT_MAX_MINUTES = text_minutes(settings["textMaxMinutes"])
    if settings.get("searchTypes") is not None:
        SEARCH_TYPES = search_types_setting(settings["searchTypes"])
    if settings.get("visualSearch") is not None:
        VISUAL_SEARCH = search_choice(settings["visualSearch"])
    if setting_text(settings, "databaseUrls"):
        LEGACY_DATABASE_URLS = LEGACY_DATABASE_URLS + [u for u in LIST_SPLIT.split(str(settings["databaseUrls"])) if u]
    SUGGEST_GENDERS = genders_setting(settings, SUGGEST_GENDERS)


def setting_text(settings, key):
    """A plugin setting as stripped text; "" when it isn't set."""
    value = settings.get(key)
    return "" if value is None else str(value).strip()


def data_dir(conn):
    """<stash config>/stashnet."""
    return os.path.join(conn.get("Dir") or ".", DATA_DIR)



TEXT_TYPES = ("scene", "image")
TEXT_FIELDS = {"scene": ("paths { preview } files { path duration size }", "files"),
               "image": ("paths { thumbnail } visual_files { ... on ImageFile { path size } ... on VideoFile { path "
                         "duration size } }", "visual_files")}


TAGGED_KINDS = ("scene", "image")
HAS_PERFORMERS = {"performer_count": {"value": 0, "modifier": "GREATER_THAN"}}


def delta_tagged_items(stash, previews, since, performers, retry):
    """What a delta Update performer gallery can pick from (a full one has picked from everything before): the
    scenes and images with performers changed since `since`, every item of the performers whose profile pictures
    changed (`performers`: their faces are learned again), and the items to retry (`retry`: keys). Each once."""
    seen = set()
    for kind in TAGGED_KINDS:
        sources = [stash.tagged_item_pages(kind, previews, where) for where in changed_since(kind, since)]
        if performers:
            sources.append(stash.tagged_item_pages(
                kind, previews, {"performers": {"value": sorted(performers), "modifier": "INCLUDES"}}))
        ids = [key.split(":", 1)[1] for key in retry if key.startswith(f"{kind}:")]
        if ids:
            sources.append(stash.tagged_item_pages(kind, previews, ids=ids))
        for page in (page for pages in sources for page in pages):
            for item in page:
                if item[0] not in seen:
                    seen.add(item[0])
                    yield item


def face_stamp(mode):
    """What decides what Update performer gallery reads: a change of any makes its next run full."""
    return f"{RULES}|{MODEL}|{mode}|{MINE_SCENES}|{MINE_IMAGES}|{MAX_PER_PERFORMER}|{LEARN_FROM_SCENES}"


def tagged_fields():
    """What Stash.tagged_items asks of scenes and images: {kind: (fields, file field, what a file needs, frames)}."""
    return {"scene": ("performers { id } paths { screenshot preview } scene_markers { screenshot } files { path "
                      "duration }", "files", "duration", scene_frames),
            "image": ("performers { id } paths { thumbnail preview } visual_files { ... on ImageFile { path } ... on "
                      "VideoFile { path duration } }", "visual_files", "path", image_frames)}


def text_source(kind, row, field, previews):
    """(src, path, duration or None) a scene or image's text is read from (see Stash.text_sources); None without a
    file to read."""
    f = (row.get(field) or [None])[0] or {}
    if not (f.get("path") and (kind == "image" or f.get("duration"))):
        return None
    src, path = f"{f['path']}#{f.get('size')}#{text.RULES}", f["path"]
    paths = row.get("paths") or {}
    if previews and kind == "scene" and paths.get("preview"):
        src, path = src + "#preview", (paths["preview"], "preview")
    elif previews and kind == "image" and not f.get("duration") and paths.get("thumbnail"):
        src, path = src + "#thumbnail", (paths["thumbnail"], "thumbnail")
    return src, path, f.get("duration") or None


EVERY = "per_page: -1"
PAGE_SIZE = 2000
# what Stash.pages() lists: (query field, rows field, filter argument, filter type); scenes and images can be
# filtered by id, so they are listed after the last id seen; markers can't, so by page number
STREAMS = {"scene": ("findScenes", "scenes", "scene_filter", "SceneFilterType"),
           "image": ("findImages", "images", "image_filter", "ImageFilterType"),
           "marker": ("findSceneMarkers", "scene_markers", "scene_marker_filter", "SceneMarkerFilterType")}
BY_ID = ("scene", "image")
DELTA_MARGIN = 120  # seconds a delta update looks back past the last listing, for edits saved as it started


def filter_time(when):
    """`when` (seconds) as Stash's filters compare it: RFC 3339 with the offset. Stash compares the stored text,
    so "2026-12-14 17:00:00" (a space, not a T) would count every item of that day as later."""
    return datetime.datetime.fromtimestamp(when, datetime.timezone.utc).isoformat(timespec="seconds")


def changed_since(kind, since):
    """Filters (of `kind`'s type) for the items edited after `since`, or whose file changed: one for scenes and
    images; two for markers, whose filter has no OR (their own edit, their scene's)."""
    after = {"value": filter_time(since), "modifier": "GREATER_THAN"}
    if kind == "marker":
        return [{"updated_at": after}, {"scene_updated_at": after}]
    return [{"updated_at": after, "OR": {"files_filter": {"updated_at": after}}}]


def prefetched(pages):
    """Yields what `pages` yields while a thread already asks for the next page, so reading never waits on Stash.
    Holds at most two pages."""
    ahead, end = queue.Queue(2), object()

    def fetch():
        try:
            for page in pages:
                ahead.put(page)
            ahead.put(end)
        except Exception as e:  # the reader re-raises it
            ahead.put(e)

    threading.Thread(target=fetch, daemon=True).start()
    while True:
        page = ahead.get()
        if page is end:
            return
        if isinstance(page, BaseException):
            raise page
        yield page


class Stash:
    def __init__(self, conn):
        self.base = f"{conn.get('Scheme', 'http')}://localhost:{conn.get('Port', 9999)}"
        cookie = conn.get("SessionCookie") or {}
        self.headers = {"Cookie": f"{cookie['Name']}={cookie['Value']}"} if cookie.get("Name") else {}
        if self.headers:  # the session cookie expires (Stash's default: 1 hour) while a long task still runs
            try:
                key = self.query("{ configuration { general { apiKey } } }")["configuration"]["general"]["apiKey"]
            except Exception:
                key = ""
            if key:
                self.headers = {"ApiKey": key}

    def get(self, url):
        with urllib.request.urlopen(urllib.request.Request(url, headers=self.headers), timeout=30) as resp:
            return resp.read()

    def query(self, query, variables=None):
        """Runs `query`. Every `per_page: -1` list in it is asked a page at a time (PAGE_SIZE rows, sorted by id),
        and the pages are joined, so a large library doesn't need one huge answer within the request timeout."""
        if EVERY not in query:
            return self.ask(query, variables)
        data, page = None, 1
        while True:
            part = self.ask(query.replace(EVERY, f'per_page: {PAGE_SIZE}, page: {page}, sort: "id", direction: ASC'),
                            variables)
            lists = [(root, key) for root, fields in part.items() if isinstance(fields, dict)
                     for key, rows in fields.items() if isinstance(rows, list)]
            if data is None:
                data = part
            else:
                for root, key in lists:
                    data[root][key].extend(part[root][key])
            if all(len(part[root][key]) < PAGE_SIZE for root, key in lists):
                return data
            page += 1

    def count(self, kind, where=None):
        """How many items of `kind` match `where` (a filter of its type)."""
        field, _, arg, filter_type = STREAMS[kind]
        query = f"query($f: {filter_type}) {{ {field}(filter: {{per_page: 0}}, {arg}: $f) {{ count }} }}"
        return int(self.ask(query, {"f": where or {}})[field]["count"])

    def pages(self, kind, fields, where=None):
        """Yields every `kind` matching `where` (a filter of its type) with `fields`, PAGE_SIZE rows at a time in id
        order. Scenes and images are listed after the last id seen, so items added or deleted during an update that
        reads for hours don't shift the pages; markers, which Stash can't filter by id, by page number."""
        field, key, arg, filter_type = STREAMS[kind]
        query = (f'query($f: {filter_type}, $p: Int) {{ {field}(filter: {{per_page: {PAGE_SIZE}, page: $p, sort: "id", '
                 f"direction: ASC}}, {arg}: $f) {{ {key} {{ id {fields} }} }} }}")
        last, page = 0, 1
        while True:
            if kind in BY_ID:
                after = {"id": {"value": last, "modifier": "GREATER_THAN"}, **({"AND": where} if where else {})}
                rows = self.ask(query, {"f": after, "p": 1})[field][key]
            else:
                rows = self.ask(query, {"f": where or {}, "p": page})[field][key]
            if rows:
                yield rows
            if len(rows) < PAGE_SIZE:
                return
            last, page = int(rows[-1]["id"]), page + 1

    def by_ids(self, kind, fields, ids):
        """Yields the `kind` items of `ids` with `fields`, PAGE_SIZE at a time."""
        field, key, _, _ = STREAMS[kind]
        query = f"query($ids: [ID!]) {{ {field}(ids: $ids, filter: {{per_page: -1}}) {{ {key} {{ id {fields} }} }} }}"
        for at in range(0, len(ids), PAGE_SIZE):
            rows = self.ask(query, {"ids": [str(i) for i in ids[at:at + PAGE_SIZE]]})[field][key]
            if rows:
                yield rows

    def ask(self, query, variables=None):
        req = urllib.request.Request(
            f"{self.base}/graphql",
            data=json.dumps({"query": query, "variables": variables or {}}).encode(),
            headers={**self.headers, "Content-Type": "application/json"},
        )
        with urllib.request.urlopen(req, timeout=300) as resp:
            body = json.load(resp)
        if body.get("errors"):
            raise RuntimeError(body["errors"][0].get("message", "graphql error"))
        return body["data"]

    def performers(self):
        return self.query("{ findPerformers(filter: {per_page: -1}) { performers { id name disambiguation "
                          "alias_list image_path gender stash_ids { endpoint stash_id } } } }")[
            "findPerformers"
        ]["performers"]

    def tagged_items(self, previews=True):
        """Yields every scene and image with at least one performer (tagged_item_pages), one at a time."""
        for kind in TAGGED_KINDS:
            for page in self.tagged_item_pages(kind, previews):
                yield from page

    def tagged_item_pages(self, kind, previews=True, where=None, ids=None):
        """Yields, a page at a time from Stash, the scenes or images (`kind`) with at least one performer: every one,
        those also matching `where`, or those of `ids`: [(item key, [performer ids], [(path, seconds|None)])].
        With `previews`, frames come from what Stash generated (scene_frames, image_frames), else the files."""
        fields, field, needs, frames = tagged_fields()[kind]
        if ids:
            rows = self.by_ids(kind, fields, ids)
        else:
            wanted = {**HAS_PERFORMERS, "AND": where} if where else {**HAS_PERFORMERS}
            rows = self.pages(kind, fields, wanted)
        for page in prefetched(rows):
            yield [(f"{kind}:{row['id']}", [p["id"] for p in row["performers"]], frames(row, f, previews))
                   for row in page for f in [(row.get(field) or [None])[0]]
                   if row.get("performers") and f and f.get(needs)]

    def item_tags(self):
        """({"marker:1" / "image:2" / "scene:3": {tag names}} of the tagged items, {tag name: [aliases]}), for the
        whole library at once."""
        aliases, pages = self.item_tag_pages()
        items = {}
        for page in pages:
            items.update(page)
        return items, aliases

    def item_tag_pages(self):
        """({tag name: [aliases]}, pages of {"marker:1" / "image:2" / "scene:3": {tag names}} of the tagged items).
        A marker's tags include its primary tag, and an item's tags their parents that are tags in use
        (learned.with_parents: Sloppy Blowjob counts as Blowjob, a category like Acts isn't a tag)."""
        parents, aliases, used = tag_tree(self)
        return aliases, item_tag_pages(self, parents, used)

    def duration(self, kind, item_id):
        """A scene's or clip's length in seconds; None for a still image or an item without a file."""
        if kind == "scene":
            scene = self.query("query($i: ID!) { findScene(id: $i) { files { duration } } }", {"i": item_id})["findScene"]
            files = (scene or {}).get("files") or []
        else:
            image = self.query("query($i: ID!) { findImage(id: $i) { visual_files { ... on VideoFile { duration } } } }",
                               {"i": item_id})["findImage"]
            files = (image or {}).get("visual_files") or []
        return (files[0] if files else {}).get("duration") or None

    def text_sources(self):
        """{code: (src, path, duration)} of every scene and image with a file (text_source_pages), at once."""
        return {code: source for kind in TEXT_TYPES for _, page in self.text_source_pages(kind) for code, source in page}

    def text_source_pages(self, kind, where=None, ids=None):
        """Yields (rows, [(code, (src, path, duration or None for a still))]) for each page of the scenes or images
        (`kind`) with a file: every one, those matching `where`, or those of `ids`. src changes when the file does,
        and with the Text reading choice. With "previews", a scene is read from its preview and a still from its
        thumbnail (path: (url, "preview" or "thumbnail"), read_item_text downloads it); a clip from its file, as its
        preview is only its first 30 s."""
        fields, field = TEXT_FIELDS[kind]
        rows = self.by_ids(kind, fields, ids) if ids else self.pages(kind, fields, where)
        previews = READ_TEXT == "previews"
        for page in prefetched(rows):
            yield len(page), [(f"{kind}:{row['id']}", source) for row in page
                              for source in [text_source(kind, row, field, previews)] if source]

    def studios(self):
        return self.query("{ findStudios(filter: {per_page: -1}) { studios { id name aliases urls "
                          "parent_studio { id } stash_ids { endpoint stash_id } scene_count image_count } } }"
                          )["findStudios"]["studios"]

    def item_studios(self):
        """{"scene:3" / "image:2": studio id or None} of every scene and image."""
        data = self.query("{ findScenes(filter: {per_page: -1}) { scenes { id studio { id } } } "
                          "findImages(filter: {per_page: -1}) { images { id studio { id } } } }")
        return {f"{kind}:{row['id']}": str(row["studio"]["id"]) if row.get("studio") else None
                for kind, rows in (("scene", data["findScenes"]["scenes"]), ("image", data["findImages"]["images"]))
                for row in rows}

    def performer_urls(self):
        return self.query("{ findPerformers(filter: {per_page: -1}) { performers { id name alias_list urls } } }")[
            "findPerformers"]["performers"]

    def performers_with(self, words):
        """The performers whose name, an alias or a link contains one of `words` (case ignored): one query."""
        where = None
        for word in words:
            for field in ("url", "aliases", "name"):
                where = {field: {"value": word, "modifier": "INCLUDES"}, **({"OR": where} if where else {})}
        return self.ask("query($f: PerformerFilterType) { findPerformers(filter: {per_page: -1}, performer_filter: $f) "
                        "{ performers { id name alias_list urls } } }", {"f": where})["findPerformers"]["performers"]

    def search_sources(self):
        """What the search index reads, per item: {"marker:1" / "image:2" / "scene:3": (src, how)} (search_source),
        for the whole library at once: for tests and small libraries; updates read it a page at a time."""
        return {key: source for kind in search.TYPES for _, page in self.search_source_pages(kind)
                for key, source in page}

    def search_source_pages(self, kind, where=None, ids=None):
        """Yields (rows, [(item, (src, how))]) for each page of the `kind` items (search_sources): every one, those
        matching `where`, or those of `ids`."""
        rows = self.by_ids(kind, SEARCH_FIELDS[kind], ids) if ids else self.pages(kind, SEARCH_FIELDS[kind], where)
        for page in prefetched(rows):
            yield len(page), search_sources(kind, page)


SEARCH_FIELDS = {
    "marker": "screenshot stream seconds end_seconds scene { files { path duration size } }",
    "image": "paths { thumbnail } visual_files { ... on ImageFile { path } ... on VideoFile { path duration size } }",
    "scene": "paths { sprite vtt } files { path duration size }"}


def search_sources(kind, rows):
    """[(item, (src, how))] of rows of `kind` with SEARCH_FIELDS that the search index can read. src changes when what
    the item shows does. how is ("url", url) for an image thumbnail (or the screenshot of a marker whose scene has no
    file), ("frame", path, None) for a still to decode, ("clip", screenshot url or None, marker preview url or None,
    path, file size, start, end) for frames spread over a marker or a clip, or for a scene ("sprite", sprite url, vtt
    url, path, duration, size): the tiles of Stash's scrubber sprite, or decoded frames when the scene has no
    sprite."""
    read = {"marker": marker_source, "image": image_source, "scene": scene_source}[kind]
    return [(f"{kind}:{row['id']}", source) for row in rows for source in [read(row)] if source]


def marker_source(m):
    shot = m.get("screenshot")
    f = ((m.get("scene") or {}).get("files") or [None])[0] or {}
    start = float(m.get("seconds") or 0)
    if f.get("path") and f.get("duration") and start < f["duration"]:
        end = marker_end(m, start, f["duration"])
        return (f"{shot}#{f['path']}#{f.get('size')}#{start}-{end}#{CLIP_RULES}",
                ("clip", shot, m.get("stream"), f["path"], f.get("size"), start, end))
    if shot and not (f.get("duration") and start >= f["duration"]):  # past the end: only a placeholder
        return shot, ("url", shot)
    return None


def image_source(i):
    thumb = (i.get("paths") or {}).get("thumbnail")
    f = (i.get("visual_files") or [None])[0] or {}
    if f.get("path") and f.get("duration"):
        return (f"{f['path']}#{f.get('size')}#{f['duration']}#{CLIP_RULES}{level_mark()}",
                ("clip", None, None, f["path"], f.get("size"), 0.0, f["duration"]))
    if thumb:
        return thumb, ("url", thumb)
    if f.get("path"):
        return f["path"], ("frame", f["path"], None)
    return None


def scene_source(s):
    f = (s.get("files") or [None])[0]
    if f and f.get("path") and f.get("duration"):
        paths = s.get("paths") or {}
        return (f"{f['path']}#{f.get('size')}#{SCENE_RULES}{level_mark()}",
                ("sprite", paths.get("sprite"), paths.get("vtt"), f["path"], f["duration"], f.get("size")))
    return None


def level_mark():
    """What a scene's or clip's src adds for the visual search level: nothing at all, so a change of level reads
    them again, and an index from before levels stays as it is."""
    return "" if SEARCH_LEVEL == "all" else f"#{SEARCH_LEVEL}"


def marker_end(m, start, duration):
    """Where a marker ends: at its end_seconds, or MARKER_LENGTH seconds after its start without one, within its
    scene's `duration`."""
    end = min(float(m.get("end_seconds") or 0) or start + MARKER_LENGTH, duration)
    return end if end > start else min(start + MARKER_LENGTH, duration)


def spread(values, count):
    """Up to `count` items evenly spread over `values`."""
    if len(values) <= count:
        return list(values)
    return [values[round(i * (len(values) - 1) / max(count - 1, 1))] for i in range(count)]


def scene_frames(scene, file, previews=True):
    """Frames to read from a scene, all from what Stash generated when it has: its full-size cover and marker
    screenshots, then frames of its preview video (12 short parts across the scene) for what's still missing to
    reach len(MINE_FRAMES); the video file only when Stash made no preview. Learning from the previews names the
    right performer as often as from the files (Accuracy), and doesn't read the files: on a NAS, over the network."""
    paths = scene.get("paths") or {}
    cover = paths.get("screenshot")
    markers = [m["screenshot"] for m in scene.get("scene_markers") or [] if m.get("screenshot")]
    stored = ([cover] if cover else []) + spread(markers, len(MINE_FRAMES))
    missing = spread(MINE_FRAMES, max(len(MINE_FRAMES) + 1 - len(stored), 0))
    if previews and paths.get("preview"):
        decoded = [(paths["preview"], PreviewAt(frac)) for frac in missing]
    else:
        decoded = [(file["path"], round(file["duration"] * frac, 1)) for frac in missing]
    return [(url, None) for url in stored] + decoded


def image_frames(image, file, previews=True):
    """Frames to read from an image: a clip's preview (else its file), a still image's thumbnail (else its file:
    a still image no bigger than the thumbnail has none, and Stash serves the file itself)."""
    paths = image.get("paths") if previews else {}
    paths = paths or {}
    if file.get("duration"):
        if paths.get("preview"):
            return [(paths["preview"], PreviewAt(frac)) for frac in MINE_FRAMES]
        return [(file["path"], round(file["duration"] * frac, 1)) for frac in MINE_FRAMES]
    return [(paths["thumbnail"], None)] if paths.get("thumbnail") else [(file["path"], None)]


class PreviewAt(float):
    """Where in a preview video a frame is, as a share of its length: known once the preview is downloaded."""


def preview_frame_files(stash, frames):
    """{preview url: its file} for the previews `frames` read from, downloaded once each; the caller removes them."""
    files = {}
    for url, at in frames:
        if isinstance(at, PreviewAt) and url not in files:
            f = tempfile.NamedTemporaryFile(suffix=".mp4", delete=False)
            with f:
                f.write(stash.get(url))
            files[url] = f.name
    return files


def zip_member(path):
    """(archive, name in it) when `path` names a file inside a ZIP the way Stash does (the archive's path, then the
    file's path in it), that is when a folder of it is a file; else None."""
    archive = path
    while os.path.dirname(archive) != archive:
        archive = os.path.dirname(archive)
        if os.path.isfile(archive):  # read as a ZIP: one that isn't (or is damaged) fails with the reason
            return archive, os.path.relpath(path, archive).replace(os.sep, "/")
    return None


def file_exists(path):
    """Whether `path` is on disk, or names a file in a ZIP that is (the ZIP isn't opened)."""
    return os.path.exists(path) or zip_member(path) is not None


# What Stash may have decoded a ZIP's file names with. Names not marked UTF-8 are bytes in some local character set
# (Shift-JIS, GBK, Big5 from Japanese and Chinese Windows); Stash guesses it from all the archive's names and names
# the files by what that gives, a wrong guess included. Python reads such a name as CP437, so its bytes are known.
ZIP_NAME_ENCODINGS = ("utf-8", "cp932", "shift_jis", "euc_jp", "iso2022_jp", "gb18030", "gbk", "big5", "cp950",
                      "big5hkscs", "euc_kr", "cp949", "cp1250", "cp1251", "cp1252", "cp1253", "cp1254", "cp1255",
                      "cp1256", "iso8859_2", "iso8859_5", "iso8859_7", "iso8859_8", "iso8859_9", "koi8_r")


def zip_entry(archive, name, path):
    """The member of `archive` that Stash calls `name`: the one with that name, else the one whose name's bytes
    decode to it in one of ZIP_NAME_ENCODINGS (as Stash's decoder does, unknown bytes as U+FFFD)."""
    try:
        return archive.getinfo(name)
    except KeyError:
        pass
    for info in archive.infolist():
        raw = info.filename.encode("utf-8" if info.flag_bits & 0x800 else "cp437")
        if any(raw.decode(encoding, errors="replace") == name for encoding in ZIP_NAME_ENCODINGS):
            return info
    raise Unreadable(f"File is missing: {path}"[:200])


@contextlib.contextmanager
def on_disk(path):
    """`path` as a file ffmpeg can open: itself, or a file inside a ZIP copied out to a temporary file."""
    member = None if os.path.exists(path) else zip_member(path)
    if member is None:
        yield path
        return
    # closed before ffmpeg opens it: Windows doesn't let another program open a temporary file that is still open
    f = tempfile.NamedTemporaryFile(suffix=os.path.splitext(path)[1], delete=False)
    try:
        with f:
            try:
                with zipfile.ZipFile(member[0]) as archive, archive.open(zip_entry(archive, member[1], path)) as src:
                    shutil.copyfileobj(src, f)
            except Unreadable:
                raise
            except (zipfile.BadZipFile, RuntimeError, OSError, EOFError, zlib.error) as e:  # NotImplementedError is a RuntimeError
                # a damaged archive, a compression method or encryption Python can't read: reported, not retried
                raise Unreadable(f"Can't read it from its ZIP ({e}): {path}"[:200]) from None
        yield f.name
    finally:
        os.unlink(f.name)


def video_length(path):
    with on_disk(path) as local:
        out = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", local],
                             capture_output=True, text=True, timeout=60)
    try:
        return float(out.stdout.strip())
    except ValueError:
        raise Unreadable(out.stderr.strip()[:200] or "not a video") from None


def vtt_cues(text):
    """Cues of Stash's scrubber .vtt: [(start s, end s, x, y, w, h)], each the place of a tile in the sprite."""
    def seconds(stamp):
        parts = [float(p) for p in stamp.strip().replace(",", ".").split(":")]
        return sum(p * 60 ** i for i, p in enumerate(reversed(parts)))
    cues = []
    for m in re.finditer(r"([\d:.,]+)\s*-->\s*([\d:.,]+)\s*\n[^\n#]*#xywh=(\d+),(\d+),(\d+),(\d+)", text):
        cues.append((seconds(m.group(1)), seconds(m.group(2)), *map(int, m.groups()[2:])))
    return cues


def sprite_tiles(sprite, cues):
    """The sprite cut into its tiles: [(seconds in the middle of the tile's cue, jpeg)], in time order. One ffmpeg
    run (untile) for all of them; tiles without a cue (the empty end of the grid) are skipped."""
    w, h = cues[0][4], cues[0][5]
    cols, rows = max(c[2] for c in cues) // w + 1, max(c[3] for c in cues) // h + 1
    at = {(c[2], c[3]): round((c[0] + c[1]) / 2, 1) for c in cues}
    with tempfile.TemporaryDirectory() as tmp:
        out = subprocess.run(["ffmpeg", "-v", "error", "-i", "-", "-vf", f"untile={cols}x{rows}", "-q:v", "2",
                              os.path.join(tmp, "%03d.jpg")], input=sprite, capture_output=True, timeout=60)
        if out.returncode != 0:
            raise RuntimeError(out.stderr.decode(errors="replace").strip()[:200] or "ffmpeg couldn't cut the sprite")
        tiles = []
        for k in range(cols * rows):
            place = ((k % cols) * w, (k // cols) * h)
            path = os.path.join(tmp, f"{k + 1:03d}.jpg")
            if place in at and os.path.exists(path):
                with open(path, "rb") as f:
                    tiles.append((at[place], f.read()))
    return sorted(tiles)


def search_pictures(stash, item, how, reuse=()):
    """The pictures of one item to index: [(key, picture, image bytes)]. A scene's, marker's or clip's keys carry
    the second of each frame. picture names what was read, when it can be told before reading: then a picture in
    `reuse` (an index's pictures()) isn't read again and its bytes are None. Otherwise picture is None."""
    kind = how[0]
    if kind == "url":
        return [(item, how[1], None if how[1] in reuse else stash.get(how[1]))]
    if kind == "frame":
        return [(item, None, extract_frame(how[1], how[2], SEARCH_SCALE))]
    if kind == "clip":
        return clip_pictures(stash, item, how, reuse)
    _, sprite, vtt, path, duration, *size = how
    step = SEARCH_LEVELS[SEARCH_LEVEL][0]
    # a moment of a scene is named by its file and second: what an index from before names it by (Index.pictures)
    name = f"{path}#{size[0] if size else None}#{SCENE_RULES}@"
    pictures = sprite_pictures(stash, item, sprite, vtt, name, step, reuse) if sprite and vtt else None
    if pictures:
        return pictures
    times = scene_search_times(duration)
    times = spread(times, -(-len(times) // step))
    return [(f"{item}@{at}", name + str(at), None if name + str(at) in reuse else extract_frame(path, at, SEARCH_SCALE))
            for at in times]


def sprite_pictures(stash, item, sprite, vtt, name, step, reuse):
    """A scene's pictures cut from its sprite (every `step`th tile), None when the sprite can't be used."""
    try:
        cues = vtt_cues(stash.get(vtt).decode(errors="replace"))
        if not cues:
            return None
        tiles = sprite_tiles(stash.get(sprite), cues)[step // 2::step]
        return [(f"{item}@{at}", name + str(at), None if name + str(at) in reuse else tile) for at, tile in tiles]
    except Exception as e:
        log("d", f"search index: {item}: no usable sprite ({e}), decoding frames instead")
        return None


def clip_pictures(stash, item, how, reuse=()):
    """A marker's or clip's pictures: its screenshot (no decoding) and frames spread from `start` to `end`, the
    first MARKER_LENGTH seconds of a marker from its preview (small, so cheap to decode) when Stash made one. Two
    times that land on the same frame give one picture."""
    _, shot, preview, path, size, start, end = how
    pictures = []
    if shot:
        pictures.append((f"{item}@{round(start, 1)}", shot, None if shot in reuse else stash.get(shot)))
    frames = clip_frames_over(stash, item, preview, path, start, end)
    keys, seen = {k for k, _, _ in pictures}, set()
    for at, jpeg in frames:
        key, picture = f"{item}@{at}", f"{path}#{size}@{at}"
        if key not in keys and jpeg not in seen:
            keys.add(key)
            seen.add(jpeg)
            pictures.append((key, picture, None if picture in reuse else jpeg))
    return pictures


def clip_frames_over(stash, item, preview, path, start, end):
    """[(second, jpeg)] spread from `start` to `end`: the first MARKER_LENGTH seconds from the marker's preview when
    there is a usable one, the rest from the video."""
    times = search_times(start, end, CLIP_FRAME_EVERY, CLIP_SEARCH_FRAMES)
    if not item.startswith("marker:"):  # picked from the full schedule: a change of level keeps what it still reads
        times = spread(times, SEARCH_LEVELS[SEARCH_LEVEL][1])
    frames, rest = [], start
    if preview:
        try:
            frames = preview_frames(stash, preview, [t for t in times if t < start + MARKER_LENGTH], start)
            rest = start + MARKER_LENGTH
        except Exception as e:
            log("d", f"search index: {item}: no usable marker preview ({e}), decoding the scene instead")
    later = [t for t in times if t >= rest]
    if later:
        kind = "scene" if item.startswith("marker:") else "clip"
        frames += video_frames(path, later, rest, end, ONE_RUN_UPTO[kind])
    return frames


def preview_frames(stash, url, times, start):
    """[(second, jpeg)] at `times` from a marker's preview mp4 (MARKER_LENGTH seconds from `start`): exact frames,
    one ffmpeg run."""
    if not times:
        return []
    with tempfile.NamedTemporaryFile(suffix=".mp4") as f:
        f.write(stash.get(url))
        f.flush()
        frames = extract_frames(f.name, [t - start for t in times], 0, MARKER_LENGTH, keyframes=False)
    if not frames:
        raise RuntimeError("no frames in the preview")
    return [(round(start + at, 1), jpeg) for at, jpeg in frames]


def video_frames(path, times, start, end, one_run_upto):
    """[(second, jpeg)] of the keyframes at or after each of `times`, within `start` to `end`. Every frame is
    decoded when that finds none (a short clip often has a single keyframe, at 0: ffmpeg then fails, as its JPEG
    encoder never gets a frame); a range longer than `one_run_upto` seconds seeks per frame."""
    if end - start > one_run_upto:
        return [(at, extract_frame(path, at, SEARCH_SCALE)) for at in times]
    try:
        frames = extract_frames(path, times, start, end)
    except Unreadable:
        frames = []
    return frames or extract_frames(path, times, start, end, keyframes=False)


def extract_frames(path, times, start, end, keyframes=True):
    """[(second, jpeg)]: one ffmpeg run over `start` to `end` keeping the first frame (keyframe when `keyframes`)
    at or after each of `times`, with the second it is at; a frame two times land on comes once."""
    rel = [round(t - start, 3) for t in sorted(times)]
    pick = "+".join(f"gte(t,{r})*lt(if(isnan(prev_selected_t),-1,prev_selected_t),{r})" for r in rel)
    with tempfile.TemporaryDirectory() as tmp, on_disk(path) as local:
        cmd = ["ffmpeg", "-hide_banner", "-nostats", "-v", "info", "-threads", "1",
               *(["-skip_frame", "nokey"] if keyframes else []), "-ss", str(start), "-to", str(end), "-i", local,
               "-vf", f"select='{pick}',showinfo,{SEARCH_SCALE}", "-fps_mode", "passthrough", "-q:v", "3",
               os.path.join(tmp, "%03d.jpg")]
        out = subprocess.run(cmd, capture_output=True, timeout=120)
        log_text = out.stderr.decode(errors="replace")
        if out.returncode != 0:
            raise Unreadable(log_text.strip().splitlines()[-1][:200] if log_text.strip() else "ffmpeg failed")
        ats = [float(a) for a in re.findall(r"Parsed_showinfo.*?pts_time:\s*(-?[\d.]+)", log_text)]
        names = sorted(os.listdir(tmp))
        if len(ats) != len(names):
            raise RuntimeError(f"ffmpeg wrote {len(names)} frames for {len(ats)} times")
        frames = []
        for at, name in zip(ats, names):
            with open(os.path.join(tmp, name), "rb") as f:
                frames.append((round(start + at, 1), f.read()))
    return frames


def search_times(start, end, every, counts):
    """Seconds of indexed frames from `start` to `end`: one per `every` seconds, within (fewest, most) `counts`,
    centred in equal parts (so never a scene's black first frame)."""
    count = min(max(round((end - start) / every), counts[0]), counts[1])
    return [round(start + (end - start) * (k + 0.5) / count, 1) for k in range(count)]


def scene_search_times(duration):
    return search_times(0, duration, SCENE_FRAME_EVERY, SCENE_FRAMES)


PIL_SIGNATURES = (b"\xff\xd8\xff", PNG_SIGNATURE, b"GIF87a", b"GIF89a", b"BM")


class Unreadable(RuntimeError):
    """A file or picture that can't be read as it is: reading it again won't help until it changes."""


def as_picture(data):
    """Bytes Immich ML can open: JPEG, PNG, GIF, WebP and BMP as they are; anything else ffmpeg can read (AVIF,
    HEIC, a video clip's first frame, ...) as a JPEG. Raises with the reason otherwise, so Immich ML never gets
    bytes it can't open (it answers those with a stack trace in its log)."""
    if not data:
        raise Unreadable("empty picture")
    if data.startswith(PIL_SIGNATURES) or (data[:4] == b"RIFF" and data[8:12] == b"WEBP"):
        return data
    try:
        with tempfile.NamedTemporaryFile() as f:  # a file, not stdin: ffmpeg can't probe some formats from a pipe
            f.write(data)
            f.flush()
            out = subprocess.run(["ffmpeg", "-v", "error", "-i", f.name, *ONE_FRAME, "-f", "image2pipe",
                                  "-c:v", "mjpeg", "-q:v", "2", "-"], capture_output=True, timeout=60)
        if out.returncode == 0 and out.stdout:
            return out.stdout
    except (OSError, subprocess.TimeoutExpired):
        pass
    head = data[:256].lstrip().lower()
    if head.startswith((b"<!doctype html", b"<html")):
        raise RuntimeError("got a web page instead of a picture (does Stash want a login? check the API key)")
    if head.startswith((b"<svg", b"<?xml")):
        raise Unreadable("SVG pictures can't be read")
    raise Unreadable(f"not a picture ffmpeg can read (starts with {data[:12]!r})")


def ml_predict(entries, image_bytes=None, text=None):
    """One Immich ML /predict call, with an image or a text; returns its JSON."""
    if image_bytes is not None:
        image_bytes = as_picture(image_bytes)
    boundary = uuid.uuid4().hex
    part = f'--{boundary}\r\nContent-Disposition: form-data; name='
    body = f'{part}"entries"\r\n\r\n{json.dumps(entries)}\r\n'.encode()
    if image_bytes is not None:
        body += (f'{part}"image"; filename="frame.jpg"\r\nContent-Type: application/octet-stream\r\n\r\n'.encode()
                 + image_bytes + b"\r\n")
    if text is not None:
        body += f'{part}"text"\r\n\r\n'.encode() + text.encode() + b"\r\n"
    body += f"--{boundary}--\r\n".encode()
    req = urllib.request.Request(
        f"{ML_URL}/predict", data=body, headers={"Content-Type": f"multipart/form-data; boundary={boundary}"}
    )
    with urllib.request.urlopen(req, timeout=120) as resp:
        return json.load(resp)


def as_vector(value):
    """Immich ML sends embeddings as a JSON string of floats (or a list); returns a unit numpy vector."""
    return unit(np.asarray(json.loads(value) if isinstance(value, str) else value, np.float32))


def ml_image_vector(image_bytes):
    return as_vector(ml_predict({"clip": {"visual": {"modelName": CLIP_MODEL}}}, image_bytes=image_bytes)["clip"])


def ml_text_vector(text):
    return as_vector(ml_predict({"clip": {"textual": {"modelName": CLIP_MODEL}}}, text=text)["clip"])


def ml_text(image_bytes):
    """The text OCR reads in a picture, in reading order: [str]."""
    found = ml_predict(OCR_ENTRIES, image_bytes=image_bytes).get("ocr") or {}
    return [t for t in found.get("text") or [] if str(t).strip()]


def ml_faces(image_bytes, min_score=MIN_FACE_SCORE):
    """Returns [(box, unit embedding)] from Immich ML, highest-confidence face first."""
    entries = {
        "facial-recognition": {
            "detection": {"modelName": MODEL, "options": {"minScore": min_score}},
            "recognition": {"modelName": MODEL},
        }
    }
    faces = ml_predict(entries, image_bytes=image_bytes).get("facial-recognition") or []
    out = []
    for face in sorted(faces, key=lambda f: f.get("score", 0), reverse=True):
        emb = as_vector(face["embedding"])
        b = face["boundingBox"]
        area = (b["x2"] - b["x1"]) * (b["y2"] - b["y1"])
        box = [round(b["x1"]), round(b["y1"]), round(b["x2"]), round(b["y2"]), area, face.get("score", 0)]
        out.append((box, emb))
    return out


JPEG = ("-c:v", "mjpeg", "-q:v", "3")
PPM = ("-c:v", "ppm", "-pix_fmt", "rgb24")  # raw RGB with a short header, to average frames (text_frames)


def extract_frame(path, seconds, scale=FACE_SCALE, encode=JPEG):
    """JPEG of one frame (or a still image, also one inside a ZIP), scaled by `scale` (by default 1280 px wide at
    most). Videos give the
    keyframe nearest to `seconds` (no decoding forward from it, ~5x less CPU than an exact seek), on one
    thread. `encode=PPM` gives raw RGB instead."""
    def grab(local, seek):
        cmd = ["ffmpeg", "-v", "error", "-threads", "1", *seek, "-i", local, *ONE_FRAME,
               "-vf", scale, "-f", "image2pipe", *encode, "-"]
        return subprocess.run(cmd, capture_output=True, timeout=60)
    with on_disk(path) as local:
        if seconds is None:
            out = grab(local, [])
        else:
            out = grab(local, ["-ss", str(seconds), "-skip_frame", "nokey"])
            if out.returncode != 0 or not out.stdout:
                # no keyframe after `seconds` (short clips often have one, at 0): ffmpeg gets no frame and the JPEG
                # encoder fails with a misleading "Non full-range YUV" error. Decode up to the exact time instead.
                out = grab(local, ["-ss", str(seconds)])
    if out.returncode != 0 or not out.stdout:
        if not file_exists(path):  # Stash still lists a file that was moved or deleted: a Scan or Clean fixes it
            raise Unreadable(f"File is missing: {path}"[:200])
        raise Unreadable(out.stderr.decode(errors="replace").strip()[:200] or "ffmpeg produced no frame")
    return out.stdout


def text_frames(path, duration, times=TEXT_FRAMES):
    """The keyframes at `times` (shares of `duration`) as RGB arrays [height, width, 3], scaled as extract_frame does;
    a frame of another size than the first (a file that changes resolution) is left out. Five single extractions
    take ~0.6 s where ffmpeg's mix filter over five inputs took ~1.5 s. A time that gives no frame is left out too, so a truncated file (a broken download) is read from
    the part that decodes; only a file with no readable frame at all fails."""
    frames, error = [], None
    for share in times:
        try:
            frames.append(ppm_array(extract_frame(path, round(duration * share, 1), encode=PPM)))
        except Unreadable as e:
            error = error or e
    if not frames:
        raise error
    return [f for f in frames if f.shape == frames[0].shape]


def ppm_array(data):
    """An RGB array from a binary PPM (P6, 8 bits) as ffmpeg writes it."""
    m = re.match(rb"P6\s+(\d+)\s+(\d+)\s+255\s", data)
    if not m:
        raise Unreadable("ffmpeg gave no picture")
    width, height = int(m.group(1)), int(m.group(2))
    return np.frombuffer(data, np.uint8, width * height * 3, m.end()).reshape(height, width, 3)


def mean_png(frames):
    """PNG of the average of `frames`: a watermark stays sharp while the picture blurs, so one OCR call reads it
    (#29: right in 39 of 60 scenes, vs 32 from the middle frame alone)."""
    total = np.zeros(frames[0].shape, np.uint16)  # integer sums: ~5x faster than a float mean
    for frame in frames:
        total += frame
    return png(((total + len(frames) // 2) // len(frames)).astype(np.uint8))


def png(frame):
    """PNG of an RGB array, lightly compressed: it goes to the ML server and no further."""
    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))

    height, width = frame.shape[:2]
    rows = np.concatenate([np.zeros((height, 1), np.uint8), frame.reshape(height, width * 3)], axis=1)
    return (PNG_SIGNATURE + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(rows.tobytes(), 1)) + chunk(b"IEND", b""))


def upscale_small(image_bytes):
    """Small pictures (thumbnails) enlarged so the detector finds their faces; others unchanged."""
    side = PROFILE_UPSCALE_BELOW
    cmd = ["ffmpeg", "-v", "error", "-i", "-", *ONE_FRAME,
           "-vf", f"scale='if(lt(max(iw,ih),{side}),iw*{side * 2}/max(iw,ih),iw)':-2:flags=lanczos",
           "-f", "image2pipe", "-c:v", "mjpeg", "-q:v", "2", "-"]
    out = subprocess.run(cmd, input=image_bytes, capture_output=True, timeout=60)
    return out.stdout if out.returncode == 0 and out.stdout else image_bytes


def profile_face(image_bytes):
    """The performer's face in a profile picture: the largest one, at a lower detection score than frames need
    (the picture is known to show the performer)."""
    faces = ml_faces(upscale_small(image_bytes), PROFILE_MIN_SCORE)
    return max(faces, key=lambda f: f[0][4])[1] if faces else None


def local_profile_pictures(performers):
    """Source: each performer's Stash profile picture. Yields (key, performer id, name, image url)."""
    for p in performers:
        path = p.get("image_path") or ""
        if path and "default=true" not in path:
            yield f"local:{p['id']}", p["id"], p["name"], path


FACES_DIR = "faces"
FOLDER_PREFIX = "folder:"
PHOTO_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp"}


def folder_pictures(root, performers):
    """Source: photos people drop in <data>/faces/<person>/. A folder named after one of your performers (name or
    alias) adds to their faces; any other name is a new person, id "folder:<name>". The url carries the file's
    size and mtime, so a changed photo is read again."""
    base = os.path.join(root, FACES_DIR)
    if not os.path.isdir(base):
        return
    person_of = folder_people(performers)
    for folder in sorted(os.listdir(base)):
        path = os.path.join(base, folder)
        if not os.path.isdir(path) or folder.startswith("."):
            continue
        person = person_of(folder)
        if person is None:
            continue
        pid, name = person
        for photo, file, st in folder_photos(path):
            yield f"{FOLDER_PREFIX}{folder}/{photo}", pid, name, f"file:{file}#{st.st_size}-{st.st_mtime_ns}"


def folder_people(performers):
    """folder name -> (performer id, name): the performer named so (name first, then alias), a new folder person
    when nobody is, or None (with a warning) when the name fits more than one performer."""
    by_name, exact = {}, {}
    for p in performers:
        exact.setdefault(people.norm_name(p["name"]), set()).add(p["id"])
        for name in {p["name"], *(p.get("alias_list") or [])}:
            by_name.setdefault(people.norm_name(name), set()).add(p["id"])
    names = {p["id"]: p["name"] for p in performers}

    def person_of(folder):
        key = people.norm_name(folder)
        ids = exact.get(key) or by_name.get(key) or set()
        if len(ids) > 1:
            log("w", f"faces/{folder}: matches {len(ids)} performers; rename the folder to tell them apart")
            return None
        if not ids:
            return FOLDER_PREFIX + folder, folder
        pid = next(iter(ids))
        return pid, names[pid]
    return person_of


def folder_photos(path):
    """(name, path, stat) of the photos in one drop folder, by name."""
    for photo in sorted(os.listdir(path)):
        file = os.path.join(path, photo)
        if os.path.splitext(photo)[1].lower() in PHOTO_EXTENSIONS and os.path.isfile(file):
            yield photo, file, os.stat(file)


def is_folder_person(pid):
    return str(pid).startswith(FOLDER_PREFIX)


class Gallery:
    """<data>/gallery/: your faces, in the performer index format (manifest.json, centroids.jsonl with one line
    per performer id, vectors.f16 grouped by performer), plus what an update needs to be incremental:
    entries.jsonl, one line per picture read ({key, id, name, url, source, face}, faces in vectors.f16 order), and
    mined.json ({performer id: [item keys already examined]})."""

    def __init__(self, conn):
        self.root = data_dir(conn)
        self.dir = os.path.join(self.root, "gallery")
        self.rows, self.vectors, self.mined, self.rules, self.updated_at = [], np.zeros((0, 0), np.float32), {}, 0, 0
        manifest = people.read_json(os.path.join(self.dir, MANIFEST), {})
        if manifest.get("format") == 1 and manifest.get("model") == MODEL:
            with open(os.path.join(self.dir, "entries.jsonl")) as f:
                self.rows = [json.loads(line) for line in f if line.strip()]
            faces, dim = manifest["faces"], manifest["dim"]
            self.vectors = np.fromfile(os.path.join(self.dir, "vectors.f16"), "<f2",
                                       count=faces * dim).reshape(faces, dim).astype(np.float32)
            self.rules, self.updated_at = manifest.get("rules", 1), manifest.get("updated_at", 0)
            if self.rules == RULES:
                self.mined = people.read_json(os.path.join(self.dir, "mined.json"), {})

    def embeddings(self):
        faces = iter(self.vectors)
        for row in self.rows:
            if row["face"]:
                yield row, next(faces)

    def save(self, rows, mined):
        """rows: [(row, embedding or None)]. Faces are stored grouped by performer, as the format needs."""
        rows = sorted(rows, key=lambda r: (r[1] is None, str(r[0]["id"])))
        with_face = [(row, emb) for row, emb in rows if emb is not None]
        vectors = np.asarray([emb for _, emb in with_face], np.float32) if with_face else np.zeros((0, 0), np.float32)
        performers = []
        for i, (row, _) in enumerate(with_face):
            if not performers or performers[-1]["id"] != row["id"]:
                performers.append({"id": row["id"], "name": row["name"], "offset": i, "count": 0})
            performers[-1]["count"] += 1
        entries = [{**row, "face": emb is not None} for row, emb in rows]
        files = (("vectors.f16", vectors.astype("<f2").tobytes()),
                 ("centroids.jsonl", "".join(json.dumps(p) + "\n" for p in performers).encode()),
                 ("entries.jsonl", "".join(json.dumps(e) + "\n" for e in entries).encode()),
                 ("mined.json", json.dumps(mined).encode()))
        digest = hashlib.blake2b(b"".join(hashlib.blake2b(data).digest() for _, data in files)).hexdigest()
        before = people.read_json(os.path.join(self.dir, MANIFEST), {})
        if before.get("digest") == digest and before.get("rules") == RULES and before.get("model") == MODEL:
            # unchanged: not written, so updated_at stays and the people database needn't be built again
            self.rows, self.vectors, self.mined = entries, vectors, mined
            return
        manifest = {"format": 1, "model": MODEL, "dim": int(vectors.shape[1]) if len(vectors) else 0,
                    "site": "local", "performers": len(performers), "faces": len(with_face),
                    "updated_at": time.time(), "rules": RULES, "digest": digest}
        os.makedirs(self.dir, exist_ok=True)
        for name, data in (*files, (MANIFEST, json.dumps(manifest).encode())):  # manifest last
            with open(os.path.join(self.dir, name + PART), "wb") as f:
                f.write(data)
            os.replace(os.path.join(self.dir, name + PART), os.path.join(self.dir, name))
        # keep this object in step with the files: the people database is built from them right after an update
        self.rows, self.vectors, self.mined = entries, vectors, mined
        self.rules, self.updated_at = RULES, manifest["updated_at"]


def refresh_profiles(stash, gallery, performers):
    """Phase 1: profile pictures and the faces/ drop folder. Returns (rows, failed, changed performer ids)."""
    known_emb = {row["key"]: emb for row, emb in gallery.embeddings()}
    known_url = {row["key"]: row["url"] for row in gallery.rows}
    wanted = [*local_profile_pictures(performers), *folder_pictures(gallery.root, performers)]
    rows, failed, changed = [], 0, set()
    for n, (key, pid, name, url) in enumerate(wanted):
        log("p", 0.2 * n / max(len(wanted), 1))
        emb = known_emb.get(key)
        if known_url.get(key) != url or (emb is None and gallery.rules != RULES):
            changed.add(pid)
            try:
                emb = read_profile(stash, key, url)
            except Exception as e:
                url = None
                failed += 1
                log("w", f"{key}: {e}")
        rows.append(({"key": key, "id": pid, "name": name, "url": url,
                      "source": "folder" if key.startswith(FOLDER_PREFIX) else "profile"}, emb))
    return rows, failed, changed


def read_profile(stash, key, url):
    """The face of one profile picture: a Stash URL, or a drop-folder file ("file:" URL)."""
    if not url.startswith("file:"):
        return profile_face(stash.get(url))
    with open(url[5:].rsplit("#", 1)[0], "rb") as f:
        emb = profile_face(f.read())
    if emb is None:
        log("w", f"{key}: no performer found")
    return emb


def stable_order(pid, key):
    return hashlib.sha1(f"{pid}:{key}".encode(), usedforsecurity=False).hexdigest()


def pick_items(items, refs, mined, names, mode="all"):
    """Per performer, the next items to examine (solo first), within the per-performer caps. `items` is read once, as
    it comes (Stash.tagged_items pages through the library): each performer keeps only their best candidates so far
    (Picker), so a library of millions takes the memory of performers × caps."""
    pickers = {}
    for item in items:
        for pid in item[1]:
            if pid not in names:
                continue
            if pid not in pickers:
                pickers[pid] = Picker(pid, refs, set(mined.get(pid, [])), mode)
            pickers[pid].add(item)
    picked = {}
    for pid, picker in pickers.items():
        for key, performer_ids, frames in picker.chosen():
            picked.setdefault(key, (performer_ids, frames, set()))[2].add(pid)
    return picked


def items_for(pid, candidates, refs, seen, mode="all"):
    """One performer's next items, solo first: not seen yet, within the scene and image caps. Someone without a
    profile picture starts from solo items only. Learning from one item: a scene first (4 frames), else an image."""
    picker = Picker(pid, refs, seen, mode)
    for candidate in candidates:
        picker.add(candidate)
    return picker.chosen()


class Picker:
    """items_for over items as they come: keeps one performer's best scene and image candidates (by `order`), as many
    as the caps let through, which are the ones sorting every candidate would pick."""

    def __init__(self, pid, refs, seen, mode):
        # an item read from what Stash generated counts as seen, except for "all", which reads the files
        self.seen = ({k for k in seen if not k.endswith(PREVIEW_MARK)} if mode == "all"
                     else {k.removesuffix(PREVIEW_MARK) for k in seen})
        self.pid, self.mode, self.profiled = pid, mode, bool(refs.get(pid))
        if len(refs.get(pid, [])) >= MAX_PER_PERFORMER or (mode == "one" and self.seen):
            self.caps = {SCENE_KEY: 0, IMAGE_KEY: 0}
        elif mode == "one":
            self.caps = {SCENE_KEY: 1, IMAGE_KEY: 1}
        else:
            self.caps = {SCENE_KEY: MINE_SCENES - sum(k.startswith(SCENE_KEY) for k in self.seen),
                         IMAGE_KEY: MINE_IMAGES - sum(k.startswith(IMAGE_KEY) for k in self.seen)}
        self.best = {SCENE_KEY: [], IMAGE_KEY: []}  # heaps of (-order, n, candidate): the worst kept on top
        self.n = 0

    def order(self, candidate):
        return (len(candidate[1]) != 1, self.mode == "one" and not candidate[0].startswith(SCENE_KEY),
                stable_order(self.pid, candidate[0]))

    def add(self, candidate):
        kind = next((k for k in (SCENE_KEY, IMAGE_KEY) if candidate[0].startswith(k)), None)
        if kind is None or self.caps[kind] <= 0 or candidate[0] in self.seen or not (self.profiled or len(candidate[1]) == 1):
            return
        heap, key = self.best[kind], tuple(Inverted(part) for part in self.order(candidate))
        self.n += 1
        if len(heap) < self.caps[kind]:
            heapq.heappush(heap, (key, self.n, candidate))
        elif key > heap[0][0]:
            heapq.heapreplace(heap, (key, self.n, candidate))

    def chosen(self):
        candidates = sorted((c for heap in self.best.values() for _, _, c in heap), key=self.order)
        if self.mode == "one":
            candidates = candidates[:1]
        return within_caps(candidates, max(self.caps[SCENE_KEY], 0), max(self.caps[IMAGE_KEY], 0))


@functools.total_ordering
class Inverted:
    """A value that sorts the other way round: Picker's heaps keep their worst candidate on top."""
    __slots__ = ("value",)

    def __init__(self, value):
        self.value = value

    def __eq__(self, other):
        return self.value == other.value

    def __lt__(self, other):
        return other.value < self.value


def within_caps(candidates, scenes_left, images_left):
    """The candidates, in order, up to `scenes_left` scenes and `images_left` images."""
    chosen = []
    for candidate in candidates:
        if candidate[0].startswith(SCENE_KEY) and scenes_left > 0:
            scenes_left -= 1
        elif candidate[0].startswith(IMAGE_KEY) and images_left > 0:
            images_left -= 1
        else:
            continue
        chosen.append(candidate)
    return chosen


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
                if isinstance(seconds, PreviewAt):
                    if path not in previews:
                        continue
                    local = previews[path]
                    lengths[local] = lengths.get(local) or video_length(local)
                    image = extract_frame(local, round(lengths[local] * seconds, 2))
                elif path.startswith(("http://", "https://")):
                    image = stash.get(path)
                else:
                    image = extract_frame(path, seconds)
                faces = ml_faces(image)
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
        self.refs = {pid: np.asarray(embs, np.float32) for pid, embs in refs.items() if len(embs)}
        self.ids = list(self.refs)
        self.centroids = np.asarray([unit(e.mean(axis=0)) for e in self.refs.values()], np.float32)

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
    picked = pick_items(items, refs, mined, names, mode)
    read, failed = read_picked(stash, picked, mined, errors, "" if mode == "all" else PREVIEW_MARK, reading)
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


def write_errors(path, errors):
    """{item: error} of what the last update failed to read and will try again, for health's checks."""
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path + PART, "w") as f:
        json.dump(errors, f)
    os.replace(path + PART, path)


READING = "reading"  # <data>/gallery/reading.jsonl and .f32: faces read by an update that hasn't finished yet


class Reading:
    """The faces an update has read so far, appended every SAVE_SECONDS: a stopped or failed update leaves them, and
    the next one takes an item from here instead of reading it again, when the frames it would read are the same.
    Each save appends only what was read since the last (reading.f32: the embeddings; reading.jsonl: a header, then
    one line per item, written after its embeddings so a cut-off save loses only its own items). Removed once the
    gallery is saved. The learning that follows reads everything as before, so the faces learned don't change."""

    def __init__(self, folder, mark):
        self.base, self.header = os.path.join(folder, READING), {"rules": RULES, "model": MODEL, "mark": mark}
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
        vectors, out = np.fromfile(self.vectors, "<f4"), {}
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
        return [[path, None if at is None else float(at), isinstance(at, PreviewAt)] for path, at in frames]

    def get(self, key, frames):
        saved = self.saved.get(key)
        return saved[1] if saved and saved[0] == self.spec(frames) else None

    def add(self, key, frames, faces):
        self.pending.append((key, self.spec(frames), faces))
        if time.time() - self.at >= SAVE_SECONDS:
            self.flush()

    def flush(self):
        self.at = time.time()
        if not self.pending:
            return
        os.makedirs(os.path.dirname(self.base), exist_ok=True)
        new = not os.path.exists(self.lines)
        embs = [np.asarray(emb, "<f4") for _, _, faces in self.pending for frame in faces for _, emb in frame]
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
    with ThreadPoolExecutor(WORKERS) as pool:
        futures = [saved_or_read(pool, work, entry, reading) for entry in picked.items()]
        try:
            for n, future in enumerate(futures):
                log("p", 0.2 + 0.8 * n / max(len(futures), 1))
                try:
                    key, tagged, wanted, faces = future if isinstance(future, tuple) else future.result()
                except Exception as e:
                    failed += 1
                    errors[keys[n]] = str(e)[:200]
                    log("w", f"{keys[n]}: {e}")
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
        for _, emb, (key, index) in add_diverse(self.faces.setdefault(pid, []), faces, MAX_PER_PERFORMER):
            self.faces[pid].append(emb)
            self.rows.append(({"key": f"{key}#{index}:{pid}", "id": pid, "name": self.names[pid], "url": key,
                               "source": "mined"}, emb))


WrongModel, SiteTaken = stashnet_index.WrongModel, stashnet_index.SiteTaken


def install_index(root, data, fallback_name, allowed=None):
    """Unpacks a premade index (a .zip of one external/ folder, stashnet_index) into external/<site>/; returns
    (site, manifest). Raises ValueError (stashnet_index.NotAnIndex) when the zip doesn't hold exactly one manifest,
    WrongModel when it was made with another model, and SiteTaken when `allowed` (site -> bool) says another database
    already holds that site."""
    return stashnet_index.unpack_zip(data, os.path.join(root, "external"), fallback_name, MODEL, allowed)


def database_name(url):
    return re.sub(r"[^A-Za-z0-9._-]+", "-", url.split("://", 1)[-1]).strip("-")[:80]


def download_state_path(root, url):
    return os.path.join(root, "external", f".{database_name(url)}.download.json")


def download_index(root, url, force=False):
    """Fetches one premade index (a .zip of one external/ folder) into external/<site>/, unless the server says
    it hasn't changed (ETag / Last-Modified; `force` asks anyway). Returns (problem, site, manifest): manifest is None
    when nothing new was installed."""
    state_path = download_state_path(root, url)
    state = {} if force else read_json_file(state_path, {})
    request = urllib.request.Request(url, headers={k: v for k, v in (("If-None-Match", state.get("etag")),
                                                                      ("If-Modified-Since", state.get("modified")))
                                                   if v})
    try:
        with urllib.request.urlopen(request, timeout=120) as r:
            data, etag, modified = r.read(), r.headers.get("ETag"), r.headers.get("Last-Modified")
    except urllib.error.HTTPError as e:
        if e.code == 304:
            return None, state.get("site"), None
        log("w", f"catalog {url}: {e}")
        return "index_unreachable", None, None
    except Exception as e:
        log("w", f"catalog {url}: {e}")
        return "index_unreachable", None, None
    try:
        site, manifest = install_index(root, data, database_name(url))
    except WrongModel as e:
        log("w", f"catalog {url}: {e}")
        return "wrong_model", None, None
    except Exception as e:
        log("w", f"catalog {url}: {e}")
        return "not_an_index", None, None
    write_json_file(state_path, {"url": url, "site": site, "etag": etag, "modified": modified})
    log("i", f"index {site}: {manifest.get('performers', '?')} people from {url}")
    return None, site, manifest


def download_databases(root, urls):
    """Fetches each premade index that changed. Returns how many were updated."""
    return sum(1 for url in urls if download_index(root, url)[2] is not None)


def read_json_file(path, default):
    try:
        with open(path) as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


def write_json_file(path, value):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path + ".tmp", "w") as f:
        json.dump(value, f)
    os.replace(path + ".tmp", path)


def linked_path(root):
    return os.path.join(root, "external", "databases.json")


def linked_indexes(root):
    """The premade indexes added by link in Tools → StashNet: [{url, site}]. The first time, the links of the old
    Premade indexes setting (and FACE_DATABASE_URLS) are moved in; after that only this list counts."""
    path = linked_path(root)
    entries = read_json_file(path, None)
    if entries is None:
        entries = [{"url": url, "site": read_json_file(download_state_path(root, url), {}).get("site")}
                   for url in dict.fromkeys(LEGACY_DATABASE_URLS)]
        write_json_file(path, entries)
    return entries


def add_index(conn, args):
    """Adds an index from a catalog ({source, catalog}) or a premade index by link ({url}) and downloads it now, so a problem
    is reported at once."""
    if args.get("source") and args.get("catalog"):
        return add_from_catalog(conn, str(args["catalog"]), str(args["source"]))
    if args.get("source"):
        raise ValueError("add_index needs a catalog with a source, or a url")
    url = str(args.get("url") or "").strip()
    if not re.match(r"https?://", url):
        raise ValueError("add_index needs a source, or a url (http or https)")
    root = data_dir(conn)
    problem, site, manifest = download_index(root, url, force=True)
    if problem == "not_an_index":  # perhaps a catalog of indexes instead
        added = add_catalog(root, url)
        if added:
            return {"problem": None, "site": None, "performers": 0, "catalog": added}
    if problem:
        return {"problem": problem, "site": None, "performers": 0, "catalog": None}
    entries = [e for e in linked_indexes(root) if e["url"] != url] + [{"url": url, "site": site}]
    write_json_file(linked_path(root), entries)
    return {"problem": None, "site": site, "performers": manifest.get("performers", 0), "catalog": None}


def index_source(root, site):
    """Where an external/ folder came from: "catalog" (from a catalog), "link" (added by link) or "folder" (put there
    by hand or another tool; StashNet leaves it alone)."""
    if os.path.exists(os.path.join(root, "external", site, "state.json")):
        return "folder"
    if any(e.get("site") == site for e in from_catalogs(root)):
        return "catalog"
    if any(e.get("site") == site for e in linked_indexes(root)):
        return "link"
    return "folder"


def external_entry(root, db):
    """One database for health: where it came from, and its version and date when known."""
    source = index_source(root, db["folder"])
    name, version = db["site"], None
    if source == "catalog":
        sub = next(e for e in from_catalogs(root) if e.get("site") == db["folder"])
        name, version = sub.get("name") or name, sub.get("version")
    return {"site": db["site"], "name": name, "performers": db["performers"], "source": source,
            "version": version, "updated_at": db.get("updated_at")}


def remove_index(conn, args):
    """Removes a database added by link, or from an index, with its files; or ({index}) an index
    with its databases."""
    root = data_dir(conn)
    if args.get("catalog"):
        return remove_catalog(root, str(args["catalog"]))
    folders = {db["site"]: db["folder"] for db in people.summary(root, MODEL)}
    if args.get("site") not in folders:
        raise ValueError("remove_index needs the site of an index, as health lists it in faces.external")
    site = folders[args["site"]]
    source = index_source(root, site)
    if source == "folder":
        return {"problem": "not_removable"}
    entries = linked_indexes(root)
    for e in entries:
        if e.get("site") == site:
            try:
                os.remove(download_state_path(root, e["url"]))
            except OSError:
                pass
    write_json_file(linked_path(root), [e for e in entries if e.get("site") != site])
    write_json_file(from_catalogs_path(root), [e for e in from_catalogs(root) if e.get("site") != site])
    shutil.rmtree(os.path.join(root, "external", site), ignore_errors=True)
    log("i", f"index {site}: removed")
    return {"problem": None}


# Catalogs: anyone can publish performer indexes, the way Stash plugin sources publish plugins. A catalog is a JSON file
# (StashNet 0.18 and older read the list as "databases"):
#   {"format": 1, "name": "...", "indexes": {"<id>": {"name", "file", "sha256", "bytes", "model", "performers",
#    "genders", "version", "updated_at"}}}
# `file` is relative to the catalog (or a full link). Each update reads the catalog and downloads an index again only
# when its sha256 changed, and checks the download against it.

def catalogs_path(root):
    return os.path.join(root, "external", "indexes.json")


def from_catalogs_path(root):
    return os.path.join(root, "external", "indexed.json")


def catalog_links(root):
    """The index links added in Tools → StashNet: [{url, name}]."""
    return read_json_file(catalogs_path(root), [])


def from_catalogs(root):
    """The databases added from an index: [{index, id, site, name, sha256, version}]."""
    return read_json_file(from_catalogs_path(root), [])


def fetch_catalog(url):
    """The databases an index lists ({id: entry}, each with a full `url`) and its name. Raises when it can't be read
    or isn't an index."""
    req = urllib.request.Request(url, headers={"User-Agent": f"StashNet/{VERSION}"})
    with urllib.request.urlopen(req, timeout=60) as r:
        data = json.loads(r.read())
    listed = (data.get("indexes") or data.get("databases")) if isinstance(data, dict) else None
    if not isinstance(listed, dict):
        raise ValueError("not a catalog")
    entries = {}
    for key, entry in listed.items():
        if isinstance(entry, dict) and (entry.get("file") or entry.get("url")) and entry.get("sha256"):
            entries[str(key)] = {**entry, "url": urllib.parse.urljoin(url, entry.get("url") or entry["file"])}
    return entries, str(data.get("name") or urllib.parse.urlparse(url).hostname or url)


def add_catalog(root, url):
    """Adds a catalog link; returns {url, name, indexes}, or None when the link isn't a catalog."""
    try:
        entries, name = fetch_catalog(url)
    except Exception as e:
        log("w", f"catalog {url}: {e}")
        return None
    write_json_file(catalogs_path(root), [i for i in catalog_links(root) if i["url"] != url]
                    + [{"url": url, "name": name}])
    log("i", f"catalog {name}: {len(entries)} indexes, from {url}")
    return {"url": url, "name": name, "indexes": len(entries)}


def remove_catalog(root, url):
    """Removes an index link and the databases added from it."""
    if url not in [i["url"] for i in catalog_links(root)]:
        raise ValueError("remove_index needs the url of a catalog, as sources lists it in catalogs")
    for sub in from_catalogs(root):
        if sub["index"] == url and sub.get("site"):
            shutil.rmtree(os.path.join(root, "external", sub["site"]), ignore_errors=True)
    write_json_file(from_catalogs_path(root), [e for e in from_catalogs(root) if e["index"] != url])
    write_json_file(catalogs_path(root), [i for i in catalog_links(root) if i["url"] != url])
    log("i", f"catalog {url}: removed, with its indexes")
    return {"problem": None}


def catalog_listing(root):
    """For sources: each index ({url, name, problem}) and the databases it lists."""
    added = {(e["index"], e["id"]) for e in from_catalogs(root)}
    indexes, listed = [], []
    for index in catalog_links(root):
        try:
            entries, _ = fetch_catalog(index["url"])
        except Exception as e:
            log("w", f"catalog {index['url']}: {e}")
            indexes.append({**index, "problem": "catalog_unreachable"})
            continue
        indexes.append({**index, "problem": None})
        listed += [{"site": key, "name": str(entry.get("name") or key), "performers": entry.get("performers", 0),
                    "bytes": entry.get("bytes", 0), "genders": entry.get("genders") or [],
                    "added": (index["url"], key) in added, "connected": True, "catalog": index["url"],
                    "version": entry.get("version"), "updated_at": entry.get("updated_at")}
                   for key, entry in sorted(entries.items())]
    return indexes, listed


def install_from_catalog(root, sub, entry):
    """Downloads one database from an index, checks it against its sha256 and installs it. Returns a problem or
    None; on success `sub` gets the site, sha256, name and version."""
    if entry.get("model") and entry["model"] != MODEL:
        return "wrong_model"
    try:
        req = urllib.request.Request(entry["url"], headers={"User-Agent": f"StashNet/{VERSION}"})
        with urllib.request.urlopen(req, timeout=300) as r:
            data = r.read()
    except Exception as e:
        log("w", f"catalog index {sub['id']}: {e}")
        return "index_unreachable"
    if hashlib.sha256(data).hexdigest() != entry["sha256"]:
        log("w", f"catalog index {sub['id']}: download is damaged (checksum mismatch)")
        return "index_damaged"
    owners = {e["site"] for e in from_catalogs(root) if e.get("site") and (e["index"], e["id"]) != (sub["index"], sub["id"])}
    owners |= {e.get("site") for e in linked_indexes(root)}
    def allowed(site):
        folder = os.path.join(root, "external", site)
        return site == sub.get("site") or (site not in owners and not os.path.exists(folder))
    try:
        site, manifest = install_index(root, data, sub["id"], allowed)
    except SiteTaken as e:
        log("w", f"catalog index {sub['id']}: {e}")
        return "site_taken"
    except WrongModel as e:
        log("w", f"catalog index {sub['id']}: {e}")
        return "wrong_model"
    except Exception as e:
        log("w", f"catalog index {sub['id']}: {e}")
        return "not_an_index"
    if sub.get("site") and sub["site"] != site:  # the new version names another site: drop the old folder
        shutil.rmtree(os.path.join(root, "external", sub["site"]), ignore_errors=True)
    sub.update(site=site, sha256=entry["sha256"], name=str(entry.get("name") or site), version=entry.get("version"))
    log("i", f"catalog index {site}: {manifest.get('performers', '?')} people, version {entry.get('version') or '-'}")
    return None


def add_from_catalog(conn, url, key):
    """Adds one database from an index and downloads it now."""
    root = data_dir(conn)
    if url not in [i["url"] for i in catalog_links(root)]:
        raise ValueError("add_index needs a catalog that sources lists")
    try:
        entries, _ = fetch_catalog(url)
    except Exception as e:
        log("w", f"catalog {url}: {e}")
        return {"problem": "catalog_unreachable", "site": None, "performers": 0, "catalog": None}
    if key not in entries:
        raise ValueError(f"the catalog doesn't list {key}")
    subs = from_catalogs(root)
    sub = next((e for e in subs if (e["index"], e["id"]) == (url, key)), {"index": url, "id": key})
    problem = install_from_catalog(root, sub, entries[key])
    if problem:
        return {"problem": problem, "site": None, "performers": 0, "catalog": None}
    write_json_file(from_catalogs_path(root), [e for e in subs if (e["index"], e["id"]) != (url, key)] + [sub])
    manifest = read_json_file(os.path.join(root, "external", sub["site"], MANIFEST), {})
    return {"problem": None, "site": sub["site"], "performers": manifest.get("performers", 0), "catalog": None}


def update_from_catalogs(root):
    """Downloads each database added from an index whose sha256 changed. An index that can't be read, or no longer
    lists a database, keeps the copy you have. Returns how many were updated."""
    subs, updated = from_catalogs(root), 0
    for url in dict.fromkeys(e["index"] for e in subs):
        try:
            entries, _ = fetch_catalog(url)
        except Exception as e:
            log("w", f"catalog {url}: {e}; keeping the indexes you have")
            continue
        for sub in (e for e in subs if e["index"] == url):
            entry = entries.get(sub["id"])
            if not entry:
                log("w", f"catalog index {sub['id']}: no longer listed; keeping the copy you have")
            elif entry["sha256"] != sub.get("sha256") or not os.path.exists(
                    os.path.join(root, "external", sub.get("site") or "-", MANIFEST)):
                updated += install_from_catalog(root, sub, entry) is None
    write_json_file(from_catalogs_path(root), subs)
    return updated


def list_sources(conn):
    """The performer indexes that can be added: those of each catalog added."""
    indexes, listed = catalog_listing(data_dir(conn))
    return {"problem": None, "sources": listed, "catalogs": indexes}


def refresh(conn, auto=False):
    with auto_state(conn) as state:
        state["started_at"] = time.time()
    try:
        return update_gallery(conn, auto)
    finally:
        with auto_state(conn) as state:
            state["finished_at"] = time.time()


class auto_state:
    """<data>/auto_update.json, read and written under a lock: hooks of a bulk edit run at the same time.
    started_at, finished_at: the last performer gallery update; round: {at, left: [tasks]} the updates auto-update queued
    and that haven't ended; again: edits came in while they ran."""
    def __init__(self, conn):
        self.path = os.path.join(data_dir(conn), "auto_update.json")

    def __enter__(self):
        os.makedirs(os.path.dirname(self.path), exist_ok=True)
        self.file = open(self.path, "a+")
        filelock.lock(self.file)
        self.file.seek(0)
        try:
            self.state = json.loads(self.file.read() or "{}")
        except ValueError:
            self.state = {}
        self.before = json.loads(json.dumps(self.state))  # deep: round is changed in place
        return self.state

    def __exit__(self, *exc):
        if self.state != self.before:
            self.file.seek(0)
            self.file.truncate()
            json.dump(self.state, self.file)
            self.file.flush()
        self.file.close()


def in_flight(state, now):
    """Whether updates auto-update queued are waiting or running: taken as dead AUTO_STALE after they were queued
    or a running one was last heard from (it beats at its start and at each save), as a killed task never ends."""
    round_ = state.get("round") or {}
    return bool(round_.get("left")) and now - max(round_.get("at") or 0, state.get("beat") or 0) < AUTO_STALE


def beat(conn):
    """A running update is alive: auto-update doesn't take its round as dead."""
    with auto_state(conn) as state:
        state["beat"] = time.time()


def update_due(state, now):
    """Auto-update is on, nothing it queued is running, and the last update is a day old."""
    if not AUTO_UPDATE or in_flight(state, now):
        return False
    last = max(state.get("started_at") or 0, state.get("finished_at") or 0, (state.get("round") or {}).get("at") or 0)
    return now - last >= AUTO_DAILY


def ever_run(conn):
    """The updates that have been run before (each has to be run by hand once): what an auto-update may queue.
    Read from the files they leave, without numpy, as a bulk edit runs one hook per item. Learning no faces, the
    face update reads nothing and takes seconds: a performer index added is enough to keep it up to date."""
    root = data_dir(conn)
    external = os.path.join(root, "external")
    faces = learning(root) != "off" and (os.path.exists(os.path.join(root, "gallery", MANIFEST)) or (
        reads_nothing(root) and os.path.isdir(external)
        and any(os.path.isdir(os.path.join(external, name)) for name in os.listdir(external))))
    searching = search_feature(root) is not False and os.path.exists(os.path.join(root, "search", MANIFEST))
    # Read text leaves text.json, as Update search index did before 0.19.0 with Text reading on: either counts
    reading = bool(text_feature(root)) and any(os.path.exists(os.path.join(root, "search", name))
                                               for name in (TEXT_FILE, textdb.DB))
    return [task for task, done in ((FACE_TASK, faces), (SEARCH_TASK, searching), (TEXT_TASK, reading)) if done]


def queue_task(conn, task):
    """Queues a StashNet task in Stash, marked as auto-update's (`auto`: it waits for edits and other jobs, see
    settle()); returns whether it was."""
    try:
        Stash(conn).query("mutation($p: ID!, $t: String!, $a: Map) { runPluginTask(plugin_id: $p, task_name: $t, "
                          "args_map: $a) }", {"p": PLUGIN_ID, "t": task, "a": {"auto": True}})
    except Exception as e:
        log("w", f"auto-update couldn't start {task}: {e}")
        return False
    log("i", f"auto-update: queued {task}")
    return True


def queue_updates(conn, state, now):
    """Queues the updates that have been run before; under auto_state. Returns whether any was queued. Read text
    waits for Update search index to end (`then`), as both read the library and use the ML server."""
    tasks = ever_run(conn)
    if not tasks:
        return False
    later = [TEXT_TASK] if TEXT_TASK in tasks and SEARCH_TASK in tasks else []
    queued = [task for task in tasks if task not in later and queue_task(conn, task)]
    if SEARCH_TASK not in queued:  # the search update couldn't be queued: Read text needn't wait for it
        queued += [task for task in later if queue_task(conn, task)]
        later = []
    state["round"] = {"at": now, "left": queued + later, "then": later} if queued else None
    state["again"] = False
    return bool(queued)


def start_update(conn, edited):
    """An edit (edited) or a health call: queues the updates when auto-update is on. An edit while they wait or run
    queues them once more when they end, so a bulk edit runs them twice at most; with no edit, they run once a day.
    Returns whether it queued them."""
    if not AUTO_UPDATE:
        return False
    now = time.time()
    with auto_state(conn) as state:
        if edited:
            state["edited_at"] = now
        if in_flight(state, now) or (state.get("round") or {}).get("left") and queued_in_stash(conn):
            if edited:
                state["again"] = True
            return False
        if not edited and not update_due(state, now):
            return False
        return queue_updates(conn, state, now)


def stash_jobs(conn):
    """Stash's job queue: [(description, status)], or None when it can't be read."""
    try:
        jobs = Stash(conn).query("{ jobQueue { description status } }")["jobQueue"] or []
    except Exception as e:
        log("w", f"auto-update couldn't read Stash's job queue: {e}")
        return None
    return [(str(job.get("description") or ""), job.get("status")) for job in jobs]


def is_ours(description):
    return description.removeprefix("Running plugin task: ") in TASKS.values()


def queued_in_stash(conn):
    """Whether one of StashNet's updates is still in Stash's job queue: a round waiting behind a long Scan sends no
    beat, but isn't dead."""
    return any(is_ours(description) for description, _ in stash_jobs(conn) or [])


def settle(conn, mode):
    """Before an update auto-update queued: waits until no edit has come in for AUTO_QUIET, so a bulk add ends first.
    Stash runs its jobs one at a time, so a job of Stash's own waiting (a Generate, an Identify) goes first: the update
    queues itself again behind it and returns False, and its items have their previews and sprites by the time it
    runs. Other plugins' tasks don't count, so two plugins that both make way can't pass each other forever."""
    started, told = time.time(), False
    while True:
        beat(conn)
        jobs = stash_jobs(conn)
        if jobs and any(status == "READY" and not description.startswith("Running plugin task: ")
                        for description, status in jobs):
            log("i", f"auto-update: {TASKS[mode]} waits for the Stash jobs queued after it")
            return not queue_task(conn, TASKS[mode])
        with auto_state(conn) as state:
            quiet = time.time() - (state.get("edited_at") or 0)
        if quiet >= AUTO_QUIET or time.time() - started >= AUTO_MAX_WAIT:
            return True
        if not told:  # Stash shows the job at 0% meanwhile: the log says why
            log("i", f"auto-update: {TASKS[mode]} starts once no edit has come in for {AUTO_QUIET} s")
            told = True
        time.sleep(min(AUTO_POLL, AUTO_QUIET - quiet))


def start_update_if_due(conn):
    """health: queues the updates when auto-update is on and they haven't run for a day."""
    return start_update(conn, edited=False)


def update_ended(conn, task):
    """A task ended: when it was the last of the updates auto-update queued and edits came in meanwhile, queues
    them again."""
    now = time.time()
    with auto_state(conn) as state:
        round_ = state.get("round") or {}
        if task not in (round_.get("left") or []):
            return
        round_["left"] = [t for t in round_["left"] if t != task]
        if task == SEARCH_TASK and round_.get("then"):  # Read text, waiting for the search update to end
            round_["left"] = [t for t in round_["left"] if t not in round_["then"] or queue_task(conn, t)]
            round_["then"] = []
        state["round"] = round_
        if not round_["left"] and state.get("again") and AUTO_UPDATE:
            queue_updates(conn, state, now)


def hook(conn, context=None):
    """A Stash hook: any add, edit or delete starts the auto-update. A deleted scene, image or marker is noted
    (record_deletion), as the update that follows only asks Stash for what changed."""
    record_deletion(conn, context or {})
    return {"queued": start_update(conn, edited=True)}


def lower_priority():
    """A background update runs at a lower priority, and ffmpeg children inherit it. Windows has no os.nice."""
    if hasattr(os, "nice"):
        os.nice(10)


def update_gallery(conn, auto=False):
    """Task "Update performer gallery". Run by auto-update, it picks only from the scenes and images Stash changed
    since its last listing (delta_tagged_items); by hand, daily, or after a change of what it reads, from all."""
    lower_priority()
    mode = learning(data_dir(conn))
    if mode == "off":
        log("i", "Performers is off (Tools → StashNet): nothing to update")
        return {"performers": 0, "learned": 0, "new": 0, "failed": 0}
    if mode not in (None, "databases") and not ml_reachable():
        raise RuntimeError(f"The ML server (Immich ML or stashnet-ml) isn't reachable at {ML_URL}")
    stash, gallery = Stash(conn), Gallery(conn)
    os.makedirs(os.path.join(gallery.root, "external"), exist_ok=True)
    download_databases(gallery.root, [e["url"] for e in linked_indexes(gallery.root)])
    update_from_catalogs(gallery.root)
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
    listing, since = update_mode(conn, FACE_TASK, auto, stamp)
    items = None if listing == "full" else delta_tagged_items(
        stash, mode != "all", since, changed, people.read_json(os.path.join(gallery.root, "gallery", RETRY_FILE), {}))
    log("i", f"performer gallery: {'picking from every scene and image' if items is None else 'picking from what changed'}")
    reading = Reading(gallery.dir, "" if mode == "all" else PREVIEW_MARK)
    new_rows, mine_failed = (mine(stash, profile_rows, kept_rows, mined, names, errors, mode, reading, items)
                             if LEARN_FROM_SCENES else ([], 0))
    write_errors(os.path.join(gallery.root, "gallery", RETRY_FILE), errors)
    rows = profile_rows + kept_rows + new_rows
    gallery.save(rows, mined)
    reading.remove()  # the gallery has it all now
    built = build_index(gallery, performers, reuse=True)
    log("i", f"people database: {built['people']} people ({built['local']} of them yours)")
    performers_with_face = len({r["id"] for r, e in rows if e is not None})
    faces = sum(1 for _, e in rows if e is not None)
    failed += mine_failed
    retry = f", {failed} failed and will be retried next update" if failed else ""
    log("i", f"performer gallery: {performers_with_face} performers · {faces} pictures "
             f"({len(new_rows)} new from scenes/images{retry})")
    listing_done(conn, FACE_TASK, listing, started, stamp)
    return {"mode": listing, "performers": performers_with_face, "learned": faces, "new": len(new_rows), "failed": failed}


def update_without_learning(gallery, performers):
    """Performers: databases, or not chosen yet. Nothing of your library is read: faces learned before are kept as they are, and the
    people database is built again from them and the performer indexes."""
    faces = iter(gallery.vectors)
    gallery.save([(row, next(faces) if row["face"] else None) for row in gallery.rows], gallery.mined)
    built = build_index(gallery, performers, reuse=True)
    log("i", f"people database: {built['people']} people ({built['local']} of them yours); "
             "faces aren't learned from your library (Performers: performer indexes only, or not chosen yet)")
    learned = [row for row in gallery.rows if row["face"]]
    return {"performers": len({row["id"] for row in learned}), "learned": len(learned), "new": 0, "failed": 0}


def parse_item(item):
    """The item as {type, id, ...}. Also takes a Stash link such as ".../scenes/123?t=312" or ".../images/45"
    (t becomes `at`)."""
    if isinstance(item, dict):
        return item
    m = re.search(r"/(scene|image)s/(\d+)", str(item or ""))
    if not m:
        return {}
    t = re.search(r"[?&]t=(\d+(?:\.\d+)?)", str(item))
    return {"type": m.group(1), "id": m.group(2), **({"at": float(t.group(1))} if t else {})}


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
            image = extract_frame(*frame)
            return ml_faces(image), image
        except Exception as e:
            log("w", f"identify: skipping frame {frame[1]}s: {e}")
            return None
    with ThreadPoolExecutor(max(1, min(IDENTIFY_WORKERS, len(frames)))) as pool:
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
    cmd = ["ffmpeg", "-v", "error", "-i", "-", *ONE_FRAME, "-vf", crop, "-f", "image2pipe", *JPEG, "-"]
    try:
        out = subprocess.run(cmd, input=image, capture_output=True, timeout=30)
    except (OSError, subprocess.SubprocessError) as e:
        log("w", f"identify: no face picture: {e}")
        return None
    if out.returncode != 0 or not out.stdout:
        log("w", f"identify: no face picture: {out.stderr.decode(errors='replace').strip()[:200]}")
        return None
    return base64.b64encode(out.stdout).decode()


def build_index(gallery, performers, reuse=False, if_stale=False):
    """Builds the people database; with `reuse`, not when it was built from the same gallery, performers and
    performer indexes (6 of the 9 s of a face update with nothing new, on 59k people); with `if_stale`, not when
    it is up to date. One process builds at a time: requests that find the index stale together would otherwise
    write over each other's files, and one waiting for another's build uses it. Returns its manifest."""
    sites = [(os.path.basename(path), manifest) for path, manifest in people.site_dirs(gallery.root, MODEL)]
    mine = sorted(([p["id"], p["name"], p.get("disambiguation"), p.get("gender"), sorted(p.get("alias_list") or []),
                    sorted((s["endpoint"], s["stash_id"]) for s in p.get("stash_ids") or [])] for p in performers),
                  key=lambda p: str(p[0]))
    stamp = hashlib.blake2b(json.dumps([people.FORMAT, MODEL, MATCH_THRESHOLD, gallery.updated_at, sites, mine],
                                       sort_keys=True, default=str).encode(), digest_size=16).hexdigest()
    os.makedirs(gallery.root, exist_ok=True)
    with open(os.path.join(gallery.root, "index.lock"), "a+") as lock:
        filelock.lock(lock)
        if reuse or if_stale:
            manifest, stale = people.index_state(gallery.root, MODEL, gallery.updated_at)
            if manifest and not stale and (if_stale or manifest.get("stamp") == stamp):
                return manifest
        return people.build(np, gallery.root, MODEL, MATCH_THRESHOLD, performers, stamp=stamp)


def load_index(stash, gallery):
    """The people index, rebuilt first when it's missing or stale; None when it holds nobody."""
    for attempt in range(2):
        manifest, stale = people.index_state(gallery.root, MODEL, gallery.updated_at)
        if stale:
            manifest = build_index(gallery, stash.performers(), if_stale=True)
        if not manifest or not manifest.get("people"):
            return None
        try:
            return people.Index(np, gallery.root, manifest)
        except FileNotFoundError:  # a build replaced it after its manifest was read: read the new one
            if attempt:
                raise
    return None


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
        log("w", f"couldn't look up suggested people in Stash: {e}")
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
    gallery = Gallery(conn)
    exclude = {str(i) for i in args.get("exclude_ids") or []}
    limit = int(args.get("limit") or 3)
    genders = parse_genders(args["genders"]) if args.get("genders") else SUGGEST_GENDERS
    stash = Stash(conn)
    item = parse_item(args.get("item"))
    if not args.get("image") and not item:
        raise ValueError("identify needs an image, or an item (a scene or image id, or its Stash link)")

    def answer(problem, faces=(), frames=0):
        return {"problem": problem, "faces": list(faces), "frames": frames}

    index = load_index(stash, gallery)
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
    if not item or item.get("type") not in STUDIO_TYPES or not READ_TEXT:
        return {}
    root, code = data_dir(conn), f"{item['type']}:{item['id']}"
    with read_text_file(os.path.join(root, "search")) as read:
        texts = read_words(read, code)
    found = text.handles(texts, text.handle_hosts(text.host_set())) if texts else []
    out = {}
    for h in handle_entries(stash, root, {code: found})[0][code] if found else []:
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
        current = ml_faces(base64.b64decode(args["image"]))
        read = clip_faces(clip_frames(stash, item))
        frames = [current] + [faces for faces, _ in read]
        return current, frames, [CURRENT_WEIGHT] + [1.0] * (len(frames) - 1), [None] + [image for _, image in read]
    targets = item_frames(stash, item)
    if not targets:
        return [], None, [], []  # no such item, or no file to read
    if not ml_reachable():
        return None
    read = clip_faces(targets)
    if not read:
        return [], None, [], []
    return [], [faces for faces, _ in read], [1.0] * len(read), [image for _, image in read]


def suggest_for_track(stash, index, track, weights, exclude, limit, genders=None):
    """The best matches for one face followed through the frames; a longer track gets the clip threshold."""
    threshold = MATCH_THRESHOLD_CLIP if sum(1 for faces in track if faces) >= 3 else MATCH_THRESHOLD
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
            sims = [float(np.dot(face[1], emb)) for _, emb in faces]
            best = max(range(len(sims)), key=sims.__getitem__) if sims else None
            track.append([faces[best]] if best is not None and sims[best] >= TRACK_SIMILARITY else [])
        tracks.append((face[0][:4], track))
    return tracks


def build_search(conn, auto=False):
    """Task "Update search index", incremental: reads only what is new or changed since the last update, and drops
    what is gone, then prepares the duplicates mode (prepare_duplicates()). A failed item is left out and tried again next time, except one that can't be read as it is
    (Unreadable): it waits in failed.json until it changes or StashNet's version does. One update at a time."""
    lower_priority()
    if search_feature(data_dir(conn)) is False:
        log("i", "Visual search is off (Tools → StashNet): nothing to update")
        return {"off": True}
    if not ml_reachable():
        raise RuntimeError(f"The ML server (Immich ML or stashnet-ml) isn't reachable at {ML_URL}")
    with search.update_lock(data_dir(conn)):
        return update_search(conn, auto)


def has_new_sprite(stash, how, count):
    """Whether a scene read from decoded frames (`count` pictures) has a sprite now with more tiles at the visual
    search level. Decoding gives at most SCENE_FRAMES[1] pictures, so only a scene with that few is asked about."""
    if count > SCENE_FRAMES[1] or how[0] != "sprite":
        return False
    _, sprite, vtt, *_ = how
    try:
        step = SEARCH_LEVELS[SEARCH_LEVEL][0]  # the tiles the level reads, not the sprite's all
        return bool(sprite and vtt and len(vtt_cues(stash.get(vtt).decode(errors="replace"))[step // 2::step]) > count)
    except Exception:
        return False  # no sprite yet


DELETED_FILE = "deleted.jsonl"  # scenes, images and markers deleted in Stash, noted by the hook for delta updates
DELETED_DAYS = 7  # notes kept this long: every update lists everything at least once a day
HOOK_KINDS = {"Scene": "scene", "Image": "image", "SceneMarker": "marker"}


def record_deletion(conn, context):
    """The hook's part for a deleted scene, image or marker: notes it, so the next delta update forgets it."""
    hook_type = str(context.get("type") or "")
    kind = HOOK_KINDS.get(hook_type.split(".")[0])
    if kind is None or not hook_type.endswith(".Destroy.Post") or context.get("id") is None:
        return
    path = os.path.join(data_dir(conn), DELETED_FILE)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "a") as f:
        filelock.lock(f)
        f.write(json.dumps({"item": f"{kind}:{context['id']}", "at": time.time()}) + "\n")


def deletions_since(conn, since):
    """The items the hook noted as deleted after `since`. Notes older than DELETED_DAYS are dropped."""
    path = os.path.join(data_dir(conn), DELETED_FILE)
    if not os.path.exists(path):
        return []
    with open(path, "r+") as f:
        filelock.lock(f)
        notes = []
        for line in f:
            with contextlib.suppress(ValueError):
                notes.append(json.loads(line))
        kept = [n for n in notes if n.get("at", 0) >= time.time() - DELETED_DAYS * 86400]
        if len(kept) < len(notes):
            f.seek(0)
            f.truncate()
            f.write("".join(json.dumps(n) + "\n" for n in kept))
    return sorted({n["item"] for n in kept if n.get("at", 0) >= since})


def update_mode(conn, task, auto, stamp):
    """("full", None) or ("delta", since) for an update of `task`. It lists the whole library when run by hand, the
    first time, a day after the last full listing, or when what decides the reading (`stamp`) changed; otherwise only
    what Stash says changed since the last listing started (less DELTA_MARGIN)."""
    with auto_state(conn) as state:
        done = (state.get("listed") or {}).get(task) or {}
    if not auto or done.get("stamp") != stamp or not done.get("listed_at") \
            or time.time() - (done.get("full_at") or 0) >= AUTO_DAILY:
        return "full", None
    return "delta", done["listed_at"] - DELTA_MARGIN


def listing_done(conn, task, mode, started, stamp):
    """An update of `task` listed all it set out to (`mode`, from `started`): the next delta starts from there."""
    with auto_state(conn) as state:
        done = state.setdefault("listed", {}).setdefault(task, {})
        done["listed_at"] = started
        if mode == "full":
            done["full_at"], done["stamp"] = started, stamp


def search_stamp():
    """What decides the reading: a change lists the whole library again. Choosing fewer types is in it, so the full
    listing that follows drops what's no longer chosen; with all of them it's as before they could be chosen."""
    chosen = "" if SEARCH_TYPES == tuple(search.TYPES) else "|" + ",".join(SEARCH_TYPES)
    return f"{CLIP_MODEL}|{SEARCH_LEVEL}|{SCENE_RULES}|{CLIP_RULES}{chosen}"


def update_search(conn, auto=False):
    """Update search index, a page of the library at a time (update_search_from)."""
    return update_search_from(conn, auto)


def listing_groups(stash, kinds, source_pages, mode, since, retry):
    """What an update lists: [(kind, items, pages)], pages from `source_pages` (Stash.search_source_pages or
    text_source_pages). A full update lists every item of `kinds`; a delta those changed since `since`, and by id
    those that failed for a reason that can pass (`retry`, items)."""
    if mode == "full":
        return [(kind, stash.count(kind), source_pages(kind)) for kind in kinds]
    groups = []
    for kind in kinds:
        for where in changed_since(kind, since):
            groups.append((kind, stash.count(kind, where), source_pages(kind, where)))
        ids = [item.split(":", 1)[1] for item in retry if item.startswith(f"{kind}:")]
        if ids:
            groups.append((kind, len(ids), source_pages(kind, ids=ids)))
    return groups


class Progress:
    """An update's progress over the items it lists: Stash's progress bar, and a log line now and then."""

    def __init__(self, name, total):
        self.name, self.total, self.checked, self.logged = name, max(total, 1), 0, time.time()

    def add(self, rows, read):
        self.checked += rows
        log("p", min(self.checked / self.total, 1.0))
        if time.time() - self.logged >= PROGRESS_LOG_SECONDS:
            self.logged = time.time()
            log("i", f"{self.name}: {self.checked:,} of {self.total:,} items checked, {read:,} read")


PROGRESS_LOG_SECONDS = 60


class SearchLister:
    """Update search index's view of each page of the library: what to read of it, against what the index has."""

    def __init__(self, stash, index, unreadable, full):
        self.stash, self.index, self.unreadable, self.full = stash, index, unreadable, full
        self.waiting = {}  # unreadable items as they were: they stay in failed.json
        self.seen = []  # a full update: the codes of every item it can read, to forget the rest at the end
        self.drop = []  # stored items that changed and are unreadable now: forgotten at once
        self.done = set()  # a delta: items already looked at (a marker can come up for its own edit and its scene's)

    def page(self, kind, sources):
        """[(item, src, how, replacing)] of a page's `sources` ([(item, (src, how))]) to read."""
        if not self.full:
            sources = [(item, source) for item, source in sources if item not in self.done]
            self.done.update(item for item, _ in sources)
        else:
            self.seen.append(np.array([search.item_code(item) for item, _ in sources], np.int64))
        todo = []
        for (item, (src, how)), known in zip(sources, self.index.lookup([item for item, _ in sources])):
            same = known is not None and known[0] == search.src_hash(src)
            if same and not (kind == "scene" and has_new_sprite(self.stash, how, known[1])):
                continue
            entry = self.unreadable.get(item)
            if entry and entry.get("src") == src and entry.get("version") == VERSION:
                self.waiting[item] = entry
                if known is not None and not same:
                    self.drop.append(item)
                continue
            todo.append((item, src, how, known is not None))
        return todo

    def gone(self):
        """After a full update listed everything: the stored items Stash no longer has (or can't be read now)."""
        codes = self.index.codes()
        listed = np.concatenate(self.seen) if self.seen else np.zeros(0, np.int64)
        return ["%s:%s" % search.item_of(code) for code in codes[~np.isin(codes, listed)]]


def search_batches(conn, index, groups, lister, progress, reader):
    """The pages of `groups` as IndexReader.run's batches: each page's items to read, with the stored pictures of
    those that changed, so what they still show keeps its vector."""
    for kind, _, pages in groups:
        for rows, sources in pages:
            todo = lister.page(kind, sources)
            replacing = [item for item, _, _, stored in todo if stored]
            progress.add(rows, reader.done)
            beat(conn)
            yield todo, index.pictures(replacing) if replacing else {}


def save_search_failures(index, reader, lister, unreadable, before, deleted, full):
    """Writes failed.json (the items that can't be read as they are) and retry.json (those to try again); returns
    (failed: [(item, src, error, lasting)], unreadable: {item: {src, version, error}})."""
    failed = [(item, src, *timed_out(error, before.get(item))) if not lasting else (item, src, error, lasting)
              for item, src, error, lasting in reader.failed]
    kept = lister.waiting if full else {  # a delta looked at only some: the rest still wait
        **{item: entry for item, entry in unreadable.items() if item not in lister.done and item not in deleted},
        **lister.waiting}
    unreadable = {**kept, **{item: {"src": src, "version": VERSION, "error": error}
                             for item, src, error, lasting in failed if lasting}}
    os.makedirs(index.dir, exist_ok=True)
    with open(os.path.join(index.dir, FAILED_FILE + PART), "w") as f:
        json.dump(unreadable, f)
    os.replace(os.path.join(index.dir, FAILED_FILE + PART), os.path.join(index.dir, FAILED_FILE))
    write_errors(os.path.join(index.dir, RETRY_FILE), {item: error for item, _, error, lasting in failed if not lasting})
    return failed, unreadable


def update_search_from(conn, auto=False):
    stash = Stash(conn)
    index = search.Index(np, data_dir(conn), CLIP_MODEL)
    stamp = search_stamp()
    mode, since = update_mode(conn, SEARCH_TASK, auto, stamp)
    started = time.time()
    unreadable = people.read_json(os.path.join(index.dir, FAILED_FILE), {})
    before = people.read_json(os.path.join(index.dir, RETRY_FILE), {})
    deleted = [] if mode == "full" else [item for item in deletions_since(conn, since) if index.has(item)]
    if deleted:
        index.update([], drop=deleted)
    lister = SearchLister(stash, index, unreadable, mode == "full")
    groups = listing_groups(stash, SEARCH_TYPES, stash.search_source_pages, mode, since, before)
    progress = Progress("search index", sum(total for _, total, _ in groups))
    log("i", f"search index: {'listing everything' if mode == 'full' else 'reading what changed'} "
             f"({progress.total:,} items)")
    reader = IndexReader(stash, index, on_save=lambda: beat(conn))
    reader.run(search_batches(conn, index, groups, lister, progress, reader))
    gone = lister.gone() if mode == "full" and not reader.stopped else []
    if gone or lister.drop:
        index.update([], drop=gone + lister.drop)
    failed, unreadable = save_search_failures(index, reader, lister, unreadable, before, deleted, mode == "full")
    retry = sum(1 for *_, lasting in failed if not lasting)
    if reader.stopped:
        raise RuntimeError(f"Update search index stopped: {reader.stopped}. What it read is kept; check that the ML "
                           "server and Stash are up, then run it again")
    listing_done(conn, SEARCH_TASK, mode, started, stamp)
    log("i", f"search index: {len(index)} pictures ({reader.added} new from {reader.done - len(failed)} items in "
             f"{time.time() - started:.0f} s, {len(gone) + len(deleted)} gone; {retry} items failed and will be "
             f"retried next update, {len(unreadable)} unreadable until they change)")
    changed = bool(reader.done or gone or deleted or lister.drop)
    with auto_state(conn) as state:
        groups = state.get("duplicate_groups")
    if changed or groups is None:  # with nothing new or gone, the groups are as last time (65 s saved here)
        groups = prepare_duplicates(conn)
        with auto_state(conn) as state:
            state["duplicate_groups"] = groups
    # a delta in which Stash changed nothing (not even a tag) leaves the learned tags as they were, unread
    tags = learn_tags(stash, index) if mode == "full" or changed or lister.done else known_tags(index)
    return {"mode": mode, "pictures": len(index), "new": reader.added, "failed": retry, "unreadable": len(unreadable),
            **index.counts(), "duplicate_groups": groups, "learned_tags": tags}


def known_tags(index):
    """The number of tags learned before; 0 with Learn your tags off."""
    return len(learned.Learned(np, index.dir, CLIP_MODEL)) if LEARN_TAGS else 0


TAG_FIELDS = {"marker": "primary_tag { name } tags { name }", "image": "tags { name }", "scene": "tags { name }"}
TAGGED = {"marker": None, "image": {"tag_count": {"value": 0, "modifier": "GREATER_THAN"}},
          "scene": {"tag_count": {"value": 0, "modifier": "GREATER_THAN"}}}


def tag_tree(stash):
    """({tag: [parents]}, {tag: [aliases]}, {tags on a scene, image or marker}) of every tag in Stash."""
    tags = stash.query("{ findTags(filter: {per_page: -1}) { tags { name aliases parents { name } scene_count "
                       "image_count scene_marker_count } } }")["findTags"]["tags"]
    return ({t["name"]: [p["name"] for p in t.get("parents") or []] for t in tags},
            {t["name"]: t.get("aliases") or [] for t in tags},
            {t["name"] for t in tags if t.get("scene_count") or t.get("image_count") or t.get("scene_marker_count")})


def item_tag_pages(stash, parents, used):
    """Stash.item_tag_pages' pages."""
    for kind in SEARCH_TYPES:
        for rows in prefetched(stash.pages(kind, TAG_FIELDS[kind], TAGGED[kind])):
            items = {}
            for row in rows:
                names = {t["name"] for t in row.get("tags") or []} | (
                    {row["primary_tag"]["name"]} if row.get("primary_tag") else set())
                if names:
                    items[f"{kind}:{row['id']}"] = names
            yield learned.with_parents(items, parents, used)


def learn_tags(stash, index):
    """Learns a search query for each tag on enough indexed items (learned.py), so searching for a tag's name or
    alias finds what your tagged items look like. Part of Update search index; a failure doesn't fail the update,
    as search then uses the queries learned before. Returns the number of tags, None after a failure; 0 with Learn
    your tags off, keeping what was learned for when it's turned on again. The library's tags are read a page at a
    time: what is learned from is a sample of at most learned.MAX_TRAIN tagged items, and only their vectors are
    read, so a library of millions takes no more memory than one of 50,000."""
    if not LEARN_TAGS:
        return 0
    started = time.time()
    try:
        aliases, pages = stash.item_tag_pages()
        digest = hashlib.sha256(json.dumps([index.stamp(), sorted((k, sorted(v)) for k, v in aliases.items())]).encode())
        sample, codes = learned.Sample(), index.codes()
        for items in pages:
            keys = sorted(items)
            digest.update(json.dumps([(k, sorted(items[k])) for k in keys]).encode())
            stored = np.isin(np.array([search.item_code(k) for k in keys], np.int64), codes)
            for key, indexed in zip(keys, stored):
                if indexed:
                    sample.add(key, items[key])
        stamp = digest.hexdigest()
        before = learned.Learned(np, index.dir, CLIP_MODEL)
        if before.stamp == stamp:  # neither the tags nor the indexed items changed
            return len(before)
        labels = dict(sample.items)
        found, X = index.item_vectors(items=[tuple(key.split(":", 1)) for key in labels])
        names, Q, bias, counts = learned.fit(np, X, [labels["%s:%s" % f] for f in found],
                                             counts=sample.counts, total=sample.seen)
        learned.save(np, index.dir, CLIP_MODEL, names, Q, bias, counts, aliases, stamp)
    except Exception as e:
        log("w", f"learned tags: not updated ({e}); search uses the ones learned before")
        return None
    log("i", f"learned tags: {len(names)} tags on {learned.MIN_ITEMS}+ of {sample.seen} tagged items "
             f"({len(labels)} learned from), in {time.time() - started:.0f} s")
    return len(names)


def build_text(conn, auto=False):
    """Task "Read text": reads the text in new and changed scenes and images (read_text). It needs Text reading on,
    not Visual search; the text still goes in <data>/search (created if there's no search index). One at a time. Run
    by auto-update, it reads only what Stash changed since the last listing (update_mode)."""
    lower_priority()
    if not READ_TEXT:
        log("i", "Text reading is off (Tools → StashNet): nothing to read")
        return {"off": True}
    folder = os.path.join(data_dir(conn), "search")
    with text_lock(folder):
        stamp = f"{text.RULES}|{READ_TEXT}|{TEXT_MAX_MINUTES}"
        mode, since = update_mode(conn, TEXT_TASK, auto, stamp)
        started = time.time()
        deleted = deletions_since(conn, since) if mode == "delta" else []
        out = read_text(Stash(conn), folder, on_save=lambda: beat(conn), mode=mode, since=since, deleted=deleted)
        listing_done(conn, TEXT_TASK, mode, started, stamp)
        return out


@contextlib.contextmanager
def text_lock(folder):
    """Held while Read text runs: a second one at the same time would read everything twice. Raises RuntimeError
    when another holds it."""
    os.makedirs(folder, exist_ok=True)
    with open(os.path.join(folder, "text.lock"), "a+") as f:
        try:
            filelock.lock(f, blocking=False)
        except OSError:
            raise RuntimeError("Read text is already running") from None
        yield  # closing the file releases the lock


def read_text(stash, folder, on_save=None, mode="full", since=None, deleted=()):
    """Reads the text in new and changed scenes and images (OCR) into <folder>/text.db (textdb.py): a video from one
    picture averaged over TEXT_FRAMES, and only if that names no studio from each of those frames; a still as it is.
    Only the text is kept; the studio mode matches it (stashnet_text.py). Lists the library a page at a time and reads each
    page's new and changed items as it goes (`mode` "full"), or only what Stash changed since `since` ("delta", with
    the items the hook noted as `deleted`). Saves every SAVE_SECONDS (on_save after each), so a stopped run keeps
    what it read; stops when SEARCH_FAILS_IN_A_ROW fail in a row (the ML server or Stash is down).
    Returns {read: items whose text is stored, new: read now, failed: to retry, unreadable: waiting until they change}."""
    started = time.time()
    with textdb.TextStore(folder, create=True) as store:
        if deleted:
            store.delete(deleted)
        reader = TextReader(stash, store, folder, on_save, mode == "full")
        retry = people.read_json(os.path.join(folder, TEXT_RETRY_FILE), {})
        groups = listing_groups(stash, TEXT_TYPES, stash.text_source_pages, mode, since, retry)
        progress = Progress("text", sum(total for _, total, _ in groups))
        reader.run(groups, progress)
        gone = store.drop_unseen(reader.run_id) if mode == "full" and not reader.stopped else 0
        unreadable, retry = reader.finish(set(deleted))
        if reader.stopped:
            raise RuntimeError(f"Read text stopped: {reader.stopped}. What it read is kept; check that the ML server "
                               "and Stash are up, then run it again")
        log("i", f"text: read {reader.done} items in {time.time() - started:.0f} s, {gone + len(deleted)} gone; "
                 f"{retry} failed and will be retried next time, {unreadable} unreadable until they change")
        return {"read": len(store), "new": reader.done, "failed": retry, "unreadable": unreadable}


class TextReader:
    """read_text's work: which items of each page to read, reading them several at once, and saving what was read."""

    def __init__(self, stash, store, folder, on_save, full):
        self.stash, self.store, self.folder, self.on_save, self.full = stash, store, folder, on_save, full
        self.run_id = time.time_ns()
        self.lasting = people.read_json(os.path.join(folder, TEXT_FAILED_FILE), {})
        self.waiting, self.failed, self.read_codes, self.pending = {}, {}, set(), {}
        self.batch, self.saved, self.done, self.in_a_row, self.stopped, self.checked = [], time.time(), 0, 0, None, False

    def page(self, sources):
        """The codes and sources of a page ([(code, source)]) to read."""
        stored = self.store.src_of(code for code, _ in sources)
        sources = text_to_read(sources, stored)
        if self.full:
            self.store.mark_seen((code for code, _ in sources), self.run_id)
        todo = []
        for code, source in sources:
            if stored.get(code) == source[0]:
                continue
            entry = self.lasting.get(code)
            if entry and entry.get("src") == source[0] and entry.get("version") == VERSION:
                self.waiting[code] = entry
                continue
            todo.append((code, source))
        return todo

    def run(self, groups, progress):
        with ThreadPoolExecutor(WORKERS) as pool:
            try:
                for _, _, pages in groups:
                    for rows, sources in pages:
                        self.submit(pool, self.page(sources))
                        progress.add(rows, self.done)
                        if self.stopped:
                            return
                while self.pending and not self.stopped:
                    self.wait()
            finally:
                pool.shutdown(wait=False, cancel_futures=True)  # stopped: don't read the rest first
                self.save()

    def ready(self):
        """Before the first item is read: the ML server runs the OCR model."""
        if not ml_reachable():
            raise RuntimeError(f"The ML server (Immich ML or stashnet-ml) isn't reachable at {ML_URL}")
        try:
            ml_text(blank_picture())
        except Exception as e:
            raise RuntimeError(f"The ML server can't run the OCR model: {e}") from None
        self.checked = True

    def submit(self, pool, todo):
        for code, source in todo:
            if self.stopped:
                return
            if not self.checked:
                self.ready()
            self.pending[pool.submit(read_item_text, source, self.stash)] = (code, source[0])
            while len(self.pending) >= WORKERS * 4 and not self.stopped:
                self.wait()

    def wait(self):
        finished, _ = wait(self.pending, timeout=60, return_when=FIRST_COMPLETED)
        for future in sorted(finished, key=lambda f: self.pending[f][0]):
            code, src = self.pending.pop(future)
            self.read_codes.add(code)
            try:
                self.batch.append((code, {"src": src, **future.result()}))
                self.done, self.in_a_row = self.done + 1, 0
            except Exception as e:
                self.failed[code] = text_failure(code, src, e)
                self.in_a_row = 0 if self.failed[code]["lasting"] else self.in_a_row + 1
                if self.in_a_row >= SEARCH_FAILS_IN_A_ROW:
                    self.stopped = f"{self.in_a_row} items in a row failed, the last with: {str(e)[:200]}"
        if len(self.batch) >= 500 or (self.batch and time.time() - self.saved >= SAVE_SECONDS):
            self.save()

    def save(self):
        if self.batch:
            self.store.put(self.batch, self.run_id)
            if self.on_save:
                self.on_save()
        self.batch, self.saved = [], time.time()

    def finish(self, deleted):
        """Writes text-failed.json ({code: {src, version, error}}) and text-retry.json ({code: error}); returns
        (unreadable, to retry). An item whose changed file can't be read loses the text of its old one."""
        lasting = {code: {k: v for k, v in e.items() if k != "lasting"} for code, e in self.failed.items() if e["lasting"]}
        self.store.delete(lasting)
        kept = self.waiting if self.full else {code: e for code, e in self.lasting.items()
                                               if code not in self.read_codes and code not in deleted}
        unreadable = {**kept, **lasting}
        retry = {code: e["error"] for code, e in self.failed.items() if not e["lasting"]}
        write_json_file(os.path.join(self.folder, TEXT_FAILED_FILE), unreadable)
        write_errors(os.path.join(self.folder, TEXT_RETRY_FILE), retry)
        return len(unreadable), len(retry)


def text_failure(code, src, e):
    """read_texts' record of an item it couldn't read; lasting: the item itself can't be read (not worth retrying)."""
    log("w", f"text: {code}: {e}")
    return {"src": src, "version": VERSION, "error": str(e)[:200], "lasting": isinstance(e, Unreadable)}


def read_item_text(source, stash=None):
    """{text, frames} of one scene or image: frames is "mean" (the frames averaged into one picture) or "image". A
    preview or thumbnail (path: (url, kind)) is downloaded from Stash first. Frames aren't read one by one as well:
    on 91 items with a studio, that found it in one more, for 2.4 OCR calls an item instead of 1 (88% of a library
    named no studio in the average). Text read before ("single") stays."""
    _, path, duration = source
    if isinstance(path, tuple):
        url, kind = path
        data = stash.get(url)
        if not data:
            raise Unreadable(f"Stash has no {kind}")
        if kind == "thumbnail":
            with ML_SEARCH_SLOTS:
                return {"text": ml_text(data), "frames": "image"}
        f = tempfile.NamedTemporaryFile(suffix=".mp4", delete=False)
        try:
            with f:
                f.write(data)
            return read_item_text((None, f.name, video_length(f.name)))
        finally:
            os.unlink(f.name)
    if not duration:
        picture = extract_frame(path, None)
        with ML_SEARCH_SLOTS:
            return {"text": ml_text(picture), "frames": "image"}
    frames = text_frames(path, duration)
    with ML_SEARCH_SLOTS:
        return {"text": ml_text(mean_png(frames)), "frames": "mean"}


def read_text_file(folder):
    """The text read so far ({item code: {src, text, frames}}, a textdb.TextStore); empty when the reading rules
    changed since."""
    return textdb.TextStore(folder)


def prepare_duplicates(conn):
    """Reads what the duplicates mode needs from new and changed clips (their openings, and the middles of pairs that
    open alike), so the call itself only compares saved hashes and answers in seconds: for clips against clips, and
    for each other combination a caller has asked for (duplicates.json). Part of Update search index,
    which reads every new clip anyway; a failure here doesn't fail the update, as the call then reads what's missing
    itself. Returns the number of groups, None after a failure."""
    global _RUN
    started = time.time()
    _RUN = {"items": {}}  # read once for every combination
    try:
        asked = [(of, against) for of, against in asked_duplicates(conn)
                 if set(of) <= set(SEARCH_TYPES) and set(against) <= set(SEARCH_TYPES)]
        images = "image" in SEARCH_TYPES
        _RUN["types"] = {*(("image",) if images else ()), *(t for of, against in asked for t in (*of, *against))}
        try:
            duplicate_items(Stash(conn), _RUN["types"])
            groups = typed_duplicates(conn, ("image",), ("image",)) if images else []
        except Exception as e:
            log("w", f"duplicates: not prepared ({e}); the duplicates call will read what it needs")
            return None
        for of, against in asked:
            try:
                typed_duplicates(conn, of, against)
            except Exception as e:
                log("w", f"duplicates {of} against {against}: not prepared ({e})")
    finally:
        _RUN = None
    log("i", f"duplicates: {len(groups)} groups of clips, prepared in {time.time() - started:.0f} s")
    return len(groups)


_RUN = None  # while prepare_duplicates runs: {"items": {kind: items}, index?,
#              cache_keys?: {item: clip_cache_key}, cuts?: {(seq, seq, after): cut_start}, types: the types prepared,
#              pairs?: their look-alike pairs, ordered?: {pair: ordered_pairs entry}, frames?: frames.json,
#              table?: PairTable of the pairs, frames_changed?: frames.json changed since the table read it}


def run_index(conn):
    """The search index, opened once per prepare_duplicates."""
    if _RUN is None:
        return search.Index(np, data_dir(conn), CLIP_MODEL)
    if "index" not in _RUN:
        _RUN["index"] = search.Index(np, data_dir(conn), CLIP_MODEL)
    return _RUN["index"]


def timed_out(error, last):
    """(error, lasting) of an item that failed to read again: an ffmpeg timeout counts the updates in a row it timed
    out in (from `last`, its error the update before), and after SEARCH_TIMEOUTS it waits until the item changes,
    so a file that hangs ffmpeg doesn't cost minutes of every update."""
    if not error.startswith("ffmpeg timed out"):
        return error, False
    m = re.search(r"\((\d+) updates in a row\)$", last or "")
    if m:
        times = int(m.group(1)) + 1
    else:
        times = 2 if (last or "").startswith("ffmpeg timed out") else 1
    return f"{error} ({times} updates in a row)", times >= SEARCH_TIMEOUTS


def read_into_index(stash, index, todo, reuse=None, on_save=None, drop=()):
    """Reads each item of `todo` ([(item, src, how)]) into the index, storing them now and then; returns (pictures
    added, [(item, src, error, lasting)] of the items that failed: lasting when the item can't be read as it is,
    stopped: why it stopped early or None). A picture in `reuse` ({picture: vector}) keeps its vector. An item in
    `drop` (stored before, changed since) keeps its old entry until its new one is stored, or it fails to read for
    good."""
    reader = IndexReader(stash, index, on_save)
    drop = set(drop)
    reader.run([([(item, src, how, item in drop) for item, src, how in todo], reuse or {})])
    return reader.added, reader.failed, reader.stopped


class IndexReader:
    """Reads items into the index in worker threads, keeping what finished until it's saved."""

    def __init__(self, stash, index, on_save=None):
        self.stash, self.index, self.on_save = stash, index, on_save
        self.todo, self.pending, self.next = {}, {}, 0  # item number: (item, src, how, reuse, replacing); future: number
        self.started = {}  # item number: when a worker started reading it
        self.failed, self.added, self.batch, self.gone, self.saved = [], 0, [], [], time.time()
        self.done, self.named, self.in_a_row, self.stopped = 0, set(), 0, None

    def run(self, batches):
        """Reads the items of each batch ([(item, src, how, replacing)], reuse pictures) as the batches come. At most
        WORKERS × 4 items wait at a time, so the next batch is only asked for once reading has caught up. Items are
        stored as they finish, not in order: one slow item mustn't hold back the saves and progress of the
        thousands the other workers read meanwhile."""
        with ThreadPoolExecutor(WORKERS) as pool:
            try:
                for todo, reuse in batches:
                    for entry in todo:
                        if self.stopped:
                            break
                        self.todo[self.next] = (*entry[:3], reuse, entry[3])
                        self.pending[pool.submit(self.read, self.next)] = self.next
                        self.next += 1
                        while len(self.pending) >= WORKERS * 4 and not self.stopped:
                            self.wait()
                    if self.stopped:
                        break
                while self.pending and not self.stopped:
                    self.wait()
            finally:
                # leaving early (stopped, or a save failed) mustn't wait for the whole library to be read first
                pool.shutdown(wait=False, cancel_futures=True)
        self.save()  # also turns a format-1 index into segments

    def wait(self):
        finished, _ = wait(self.pending, timeout=60, return_when=FIRST_COMPLETED)
        for future in finished:
            self.finished(self.pending.pop(future), future)
        self.name_slow()
        self.save_now_and_then()

    def read(self, n):
        item, _, how, reuse, _ = self.todo[n]
        self.started[n] = time.time()
        out = []
        try:
            for key, picture, image in search_pictures(self.stash, item, how, reuse):
                if image is None:
                    vector = reuse[picture]
                else:
                    with ML_SEARCH_SLOTS:
                        vector = ml_image_vector(image)
                out.append((key, vector, picture))
        except subprocess.TimeoutExpired as e:
            raise TimeoutError(f"ffmpeg timed out after {e.timeout:.0f} s") from None
        return out

    def finished(self, n, future):
        item, src, _, _, replacing = self.todo.pop(n)
        self.started.pop(n, None)
        try:
            new = future.result()
            self.batch.append((item, src, new))
            if replacing:
                self.gone.append(item)
            self.added += len(new)
            self.in_a_row = 0
        except Exception as e:
            self.failed_one(item, src, replacing, e)
        self.done += 1

    def failed_one(self, item, src, replacing, e):
        lasting = isinstance(e, Unreadable)
        self.failed.append((item, src, str(e)[:200], lasting))
        log("w", f"search index: {item}: {e}")
        if lasting and replacing:
            self.gone.append(item)
        self.in_a_row = 0 if lasting else self.in_a_row + 1
        if self.in_a_row >= SEARCH_FAILS_IN_A_ROW:  # the ML server or Stash is down: don't read on
            self.stopped = f"{self.in_a_row} items in a row failed, the last with: {str(e)[:200]}"

    def name_slow(self):
        """Logs each item that has been read for SEARCH_SLOW_SECONDS, once."""
        for n, at in list(self.started.items()):  # a copy: workers add to `started` meanwhile
            entry = self.todo.get(n)
            if entry and n not in self.named and time.time() - at >= SEARCH_SLOW_SECONDS:
                self.named.add(n)
                log("w", f"search index: {entry[0]} has been read for {(time.time() - at) / 60:.0f} minutes")

    def save_now_and_then(self):
        # a long first update keeps what it has if it is stopped: on a CPU 500 scenes take hours
        if len(self.batch) >= 500 or (self.batch and time.time() - self.saved >= SAVE_SECONDS):
            self.save()

    def save(self):
        self.index.update(self.batch, drop=self.gone)
        if self.on_save:
            self.on_save()
        self.batch, self.gone, self.saved = [], [], time.time()


DUPLICATE_LOOK = 0.92  # CLIP likeness above which two clips are compared frame by frame
DUPLICATE_BITS = 10  # most differing bits (of 64) for two frames to count as the same
DUPLICATE_LENGTH = 0.1  # clips within this much of each other's length count as equally long when picking the keeper
DUPLICATE_RATE = 4  # frames per second read from a clip
DUPLICATE_WINDOW = 10  # seconds read from the start of each clip: a cut must start within this much of the longer
DUPLICATE_CUT_SECONDS = 3  # the opening a shorter clip must share with the longer one; shorter clips never count
DUPLICATE_SHARE = 0.8  # share of those opening frames that must match
DUPLICATE_MIDDLE = (0.35, 0.75)  # where in the shorter clip a cut is checked again against the longer one
DUPLICATE_MIDDLE_SECONDS = 2  # read at each of those points, with 1 s of slack either side in the longer clip
DUPLICATE_MIDDLE_BITS = 9  # most differing bits there, on average, for the cut to hold
DUPLICATE_BARS = 0.8  # a clip whose picture fills less of its width or height than this has black bars
DUPLICATE_CHECK = 3  # version of middle_matches(): saved verdicts of another version are checked again
DUPLICATE_FLAT = 8  # a frame hash with fewer bits set (or more than 64 minus this) is a flat picture: black, a fade
DUPLICATE_COMMON = 10  # an item that opens like more items than this has an intro (a studio's), so look past it
DUPLICATE_SAVE = 500  # checks further in between saves of frames.json, so a stopped run keeps most of its work


def _dhash_rows(raw):
    """64-bit difference hashes of the 9x8 grey frames in `raw`: the same clip at another resolution or bitrate
    hashes alike."""
    px = np.frombuffer(raw, np.uint8)
    px = px[:px.size // 72 * 72].reshape(-1, 8, 9).astype(int)
    return [int("".join("1" if d else "0" for d in (f[:, 1:] > f[:, :-1]).ravel()), 2) for f in px]


# a frame's hash mirrored left to right, a byte at a time: each byte is a row of the 9x8 frame, and mirroring a row
# reverses its bits and turns every "brighter than the pixel on its left" around
_MIRROR = None


def _mirror(hashes):
    """The hashes of the same frames mirrored left to right, worked out from the hashes: nothing is read again."""
    global _MIRROR
    if _MIRROR is None:
        _MIRROR = np.array([~int(f"{v:08b}"[::-1], 2) & 0xFF for v in range(256)], np.uint8)
    return _MIRROR[np.asarray(hashes, np.uint64).astype(">u8").view(np.uint8)].view(">u8").astype(np.uint64)


def hashes_at(path, at, seconds):
    """Hashes of `seconds` of the clip from `at` seconds in, DUPLICATE_RATE a second. Frames no other frame refers to
    aren't decoded: 1.46x faster on 12 clips, with hashes within 7 bits of every frame decoded (0.4 on average), so
    hashes saved either way still compare."""
    with on_disk(path) as local:
        r = subprocess.run(["ffmpeg", "-v", "quiet", "-threads", "1", "-skip_loop_filter", "all", "-skip_frame",
                            "noref", *(["-ss", f"{at:.2f}"] if at > 0 else []), "-i", local, "-t", str(seconds),
                            "-vf", f"fps={DUPLICATE_RATE},scale=9:8,format=gray", "-f", "rawvideo", "-"],
                           capture_output=True, timeout=120)
    return np.array(_dhash_rows(r.stdout), np.uint64)


def frame_hashes(path):
    """{"seq": hex hashes of the clip's first DUPLICATE_WINDOW seconds, 16 digits each}."""
    return {"seq": _seq_text(hashes_at(path, 0, DUPLICATE_WINDOW))}


def _seq_text(hashes):
    return "".join(f"{int(h):016x}" for h in hashes)


@functools.lru_cache(maxsize=None)
def _parse_seq(text):
    """The hashes in a saved "seq": parsed once per clip, as a duplicates call compares each clip in many pairs."""
    return np.frombuffer(bytes.fromhex(text), ">u8").astype(np.uint64)


def _seq(h):
    return _parse_seq(h["seq"])


def _distances(short, long):
    """Differing bits of each of `short`'s frames against `long` shifted by each possible offset:
    [offset, frame]."""
    n = len(short)
    if len(long) < n:
        return np.zeros((0, n), np.int64)
    diff = np.lib.stride_tricks.sliding_window_view(long, n) ^ short  # [offset, frame]
    if hasattr(np, "bitwise_count"):  # numpy 2
        return np.bitwise_count(diff).astype(np.int64)
    return np.unpackbits(diff.view(np.uint8), axis=-1).reshape(diff.shape + (64,)).sum(-1)


def cut_start(short, long, after=0):
    """Seconds into the longer clip where the shorter one's opening DUPLICATE_CUT_SECONDS turn up (within its first
    DUPLICATE_WINDOW seconds, DUPLICATE_SHARE of the frames matching), None if they don't. Cheap, from cached
    hashes, but clips that only share an opening pass too: middle_matches() tells them apart. The shorter clip's
    opening is looked for from `after` frames in (see _opening()); None when it has no picture there."""
    opening, skipped = _opening(short["seq"], after)
    long = _seq(long)
    n = DUPLICATE_CUT_SECONDS * DUPLICATE_RATE
    if len(opening) < n or len(long) < n:
        return None
    d = _distances(opening, long)
    if not ((d <= DUPLICATE_BITS).mean(1) >= DUPLICATE_SHARE).any():  # a copy mirrored left to right
        d = _distances(_mirror(opening), long)
    ok = (d <= DUPLICATE_BITS).mean(1) >= DUPLICATE_SHARE
    if not ok.any():
        return None
    start = int(np.where(ok, d.mean(1), np.inf).argmin()) - skipped
    return max(start, 0) / DUPLICATE_RATE if start > -DUPLICATE_RATE else None


@functools.lru_cache(maxsize=None)
def _opening(text, after=0):
    """(hashes, frames skipped) of the shorter item's opening that cut_start() looks for: the first
    DUPLICATE_CUT_SECONDS of its saved seconds, from `after` frames in, where the picture isn't flat and changes.
    Many scenes open with their studio's logo or a fade from black, the same in every scene of that studio; looking
    past it, scenes that only share the intro don't open alike. Without such a stretch, the first one that isn't
    flat; none (no hashes) when it's all flat, as a black opening is no clue."""
    seq = _parse_seq(text)
    n = DUPLICATE_CUT_SECONDS * DUPLICATE_RATE
    if len(seq) < n:
        return seq, 0
    bits = _bit_counts(seq)
    flat = (bits < DUPLICATE_FLAT) | (bits > 64 - DUPLICATE_FLAT)
    starts = np.arange(after, len(seq) - n + 1)
    if not len(starts):
        return seq[:0], 0
    plain = np.convolve(flat, np.ones(n, np.int64), "valid")[starts] * 4 <= n
    # changed[a, b]: frame b differs from frame a; summed from a over the window by a running total
    changed = (_bit_counts((seq[:, None] ^ seq[None, :]).ravel()).reshape(len(seq), len(seq)) > DUPLICATE_BITS)
    total = np.concatenate([np.zeros((len(seq), 1), np.int64), np.cumsum(changed, axis=1)], axis=1)
    lively = plain & ((total[starts, starts + n] - total[starts, starts]) * 4 >= n)
    if not plain.any():
        return seq[:0], 0
    s = int(starts[np.argmax(lively)] if lively.any() else starts[np.argmax(plain)])
    return seq[s:s + n], s


def _bit_counts(x):
    """Bits set in each of the uint64 hashes `x`."""
    if hasattr(np, "bitwise_count"):  # numpy 2
        return np.bitwise_count(x).astype(np.int64)
    return np.unpackbits(x.view(np.uint8)).reshape(len(x), 64).sum(-1)


def unboxed_hashes_at(path, at, seconds):
    """(hashes, has bars) like hashes_at(), but of the picture inside the black bars around it, if any: in a clip
    that's mostly bars, the 9x8 hash of the whole frame is mostly the bars, so different clips hash alike."""
    with on_disk(path) as local:
        r = subprocess.run(["ffmpeg", "-v", "quiet", "-threads", "1", "-skip_loop_filter", "all", "-skip_frame",
                            "noref", *(["-ss", f"{at:.2f}"] if at > 0 else []), "-i", local, "-t", str(seconds),
                            "-vf", f"fps={DUPLICATE_RATE},scale=64:48,format=gray", "-f", "rawvideo", "-"],
                           capture_output=True, timeout=120)
    px = np.frombuffer(r.stdout, np.uint8)
    px = px[:px.size // 3072 * 3072].reshape(-1, 48, 64).astype(float)
    if not len(px):
        return np.zeros(0, np.uint64), False
    lit = px.max(0) > 24
    rows, cols = np.flatnonzero(lit.any(1)), np.flatnonzero(lit.any(0))
    bars = len(rows) >= 8 and len(cols) >= 9 and (rows[-1] - rows[0] + 1 < DUPLICATE_BARS * 48
                                                  or cols[-1] - cols[0] + 1 < DUPLICATE_BARS * 64)
    if bars:
        px = px[:, rows[0]:rows[-1] + 1, cols[0]:cols[-1] + 1]
    grid = np.stack([np.stack([c.mean((1, 2)) for c in np.array_split(band, 9, axis=2)], -1)
                     for band in np.array_split(px, 8, axis=1)], 1)  # each frame shrunk to 9x8
    bits = (grid[:, :, 1:] > grid[:, :, :-1]).reshape(len(px), 64)
    return np.packbits(bits, axis=1).view(">u8").ravel().astype(np.uint64), bars


def _close(a, b):
    """Two seconds `a` turn up in `b`, as they are or mirrored, allowing the slack `b` has: DUPLICATE_MIDDLE_BITS on
    average at the best offset."""
    return len(a) >= DUPLICATE_RATE and len(b) >= len(a) and min(
        _distances(a, b).mean(1).min(), _distances(_mirror(a), b).mean(1).min()) <= DUPLICATE_MIDDLE_BITS


def middle_matches(short, long, start):
    """The shorter item still matches the longer one, `start` seconds into it, at DUPLICATE_MIDDLE of its length:
    rules out clips that share only an opening, like a compilation or another cut from the same shoot. A point
    that matches is checked again inside the black bars when either item has them: different clips with the same
    bars (and an ad spliced in) otherwise match. Clips without bars need no second read. An item's `offset` is
    where it starts in its file (a marker's start in its scene)."""
    for frac in DUPLICATE_MIDDLE:
        at = max(0.0, min(frac * short["duration"], short["duration"] - DUPLICATE_MIDDLE_SECONDS))
        spans = ((short["path"], short.get("offset", 0) + at, DUPLICATE_MIDDLE_SECONDS),
                 (long["path"], long.get("offset", 0) + start + at - 1, DUPLICATE_MIDDLE_SECONDS + 2))
        if not _close(*(hashes_at(*span) for span in spans)):
            return False
        (a, bars_a), (b, bars_b) = (unboxed_hashes_at(*span) for span in spans)
        if (bars_a or bars_b) and not _close(a, b):
            return False
    return True


def mirrored_match(cache, keys, short, long):
    """True when the shorter item's opening turns up in the longer one only mirrored left to right: from the hashes
    frames.json keeps, nothing is read. False when it turns up as it is, or can't be told (no saved hashes)."""
    a, b = cache.get(keys.get(short)) or {}, cache.get(keys.get(long)) or {}
    if "seq" not in a or "seq" not in b:
        return False
    opening, long_seq = _opening(a["seq"])[0], _seq(b)
    n = DUPLICATE_CUT_SECONDS * DUPLICATE_RATE
    if len(opening) < n or len(long_seq) < n:
        return False
    found = lambda o: bool(((_distances(o, long_seq) <= DUPLICATE_BITS).mean(1) >= DUPLICATE_SHARE).any())
    return not found(opening) and found(_mirror(opening))


def mirror_flags(conn, items):
    """mirrored(short, long) -> {"mirrored": True} or {}, from the search index's frames.json."""
    cache = frame_cache(os.path.join(run_index(conn).dir, "frames.json"))
    keys = item_cache_keys(items)
    return lambda short, long: {"mirrored": True} if mirrored_match(cache, keys, short, long) else {}


DUPLICATE_TYPES = ("image", "scene", "marker")
DUPLICATE_RANK = {"image": 0, "scene": 1}  # which file is kept when two are otherwise equal
VIDEO_FIELDS = "path duration width height bit_rate size mod_time"


def typed_duplicates(conn, of, against):
    """[{keep, copies, cuts: [{type, id, at}], markers}] of the items of the types `of` that are also in the library
    as items of the types `against`. A copy is within DUPLICATE_LENGTH of the length of `keep`, a cut is shorter and
    starts `at` seconds into it; markers are never kept, copies or cuts, and a group of only markers has no keep."""
    items, groups = duplicate_groups(conn, of, against)
    mirrored = mirror_flags(conn, items) if groups else None
    out = []
    for files, markers, pos in groups:
        keep = files[0] if files else None
        long_enough = (1 - DUPLICATE_LENGTH) * items[keep]["duration"] if keep else 0
        out.append({"keep": _ref(items, keep) if keep else None,
                    "copies": [{**_ref(items, c), **mirrored(c, keep)} for c in files[1:]
                               if items[c]["duration"] >= long_enough],
                    "cuts": [{**_ref(items, c), "at": round(pos.get(c, 0.0), 1), **mirrored(c, keep)} for c in files[1:]
                             if items[c]["duration"] < long_enough],
                    "markers": [_ref(items, c) for c in markers]})
    return sorted(out, key=lambda g: _order(*(g["keep"] or g["markers"][0]).values()))


def duplicate_groups(conn, of, against):
    """(items, [(files best first, markers, {member: seconds into the first where it starts})]) of the items of the
    types `of` that are in the library more than once, as items of the types `against`. Candidates are items that
    look alike in the search index. One counts as the other, or a cut of it, when its opening turns up early in the
    other and the two still match further in (same-length copies are cuts that start at 0). The first file is the
    longest (within 10 %), then the best copy (resolution, bitrate, size, length, a scene before an image, lowest
    id). Frame hashes and pair verdicts are kept between runs."""
    stash = Stash(conn)
    types = set(of) | set(against)
    items = duplicate_items(stash, types)
    index = run_index(conn)
    saved = os.path.join(index.dir, "lookalikes", f"{'+'.join(sorted(of))}-{'+'.join(sorted(against))}.json")
    found = same_items(stash, index, items, {k for k, v in items.items() if v["type"] in of},
                       {k for k, v in items.items() if v["type"] in against}, types, saved)
    found = found + marker_scenes(items, found)
    groups = []
    for members in same_clip_groups([(s, l) for s, l, _ in found]):
        files = keeper_order(items, members)
        markers = sorted((c for c in members if items[c]["type"] == "marker"), key=lambda c: _order(*c.split(":")))
        groups.append((files, markers, positions(found, files[0] if files else markers[0])))
    return items, groups


STILL_BITS = 6  # most differing bits (of 64) between two still images' picture hashes for them to be copies
STILL_SHAPE = 0.03  # most two copies' width:height may differ: a resize keeps it, a crop or a border doesn't
STILL_HASHES = "stills.json"  # in the search index's folder: {image key: [what was read, hash in hex]}
STILL_FIELDS = "paths { thumbnail } visual_files { ... on ImageFile { path width height size mod_time } }"


def still_items(stash):
    """{"image:12": item} of the still images (not videos): their file's fields plus type, id and thumbnail."""
    items = {}
    for rows in stash.pages("image", STILL_FIELDS):
        for i in rows:
            f = (i.get("visual_files") or [None])[0] or {}
            if f.get("path") and f.get("width") and f.get("height"):
                items[f"image:{i['id']}"] = {**f, "type": "image", "id": str(i["id"]),
                                             "thumbnail": (i.get("paths") or {}).get("thumbnail")}
    return items


def still_duplicates(conn, keys=None):
    """[{keep, copies, cuts: [], markers: []}] of the still images that are in the library more than once: they
    look alike in the search index, have the same shape and their pictures hash alike, as they are or mirrored left to
    right (a resized, re-saved or mirrored copy; a cropped one isn't found). The one with the most pixels is kept,
    then the biggest file. With `keys`, only the groups those images are in."""
    stash = Stash(conn)
    items = still_items(stash)
    index = run_index(conn)
    wanted = set(items) if keys is None else {k for k in keys if k in items}
    if len(items) < 2 or not wanted:
        return []
    saved = os.path.join(index.dir, "lookalikes", "stills.json")
    pairs = lookalike_pairs_of(index, items, wanted, set(items), saved if keys is None else None)
    hashes = still_hashes(stash, index.dir, items, {c for pair in pairs for c in pair})
    return still_groups(items, pairs, hashes)


def still_groups(items, pairs, hashes):
    """The groups of still_duplicates(), from the look-alike `pairs` and the pictures' `hashes` ({key: int})."""
    same = [(a, b) for a, b in pairs if a in hashes and b in hashes and same_still(items[a], items[b], hashes[a], hashes[b])]
    out = []
    for members in same_clip_groups(same):
        files = sorted(members, key=lambda c: (-items[c]["width"] * items[c]["height"], -(items[c].get("size") or 0),
                                               int(items[c]["id"])))
        out.append({"keep": _ref(items, files[0]), "cuts": [], "markers": [],
                    "copies": [{**_ref(items, c), **({"mirrored": True} if still_mirrored(hashes[c], hashes[files[0]]) else {})}
                               for c in files[1:]]})
    return sorted(out, key=lambda g: _order(*g["keep"].values()))


def same_still(a, b, hash_a, hash_b):
    """Two still images are copies: the same shape (STILL_SHAPE) and hashes within STILL_BITS, or mirrored."""
    shape_a, shape_b = a["width"] / a["height"], b["width"] / b["height"]
    if abs(shape_a - shape_b) > STILL_SHAPE * max(shape_a, shape_b):
        return False
    mirrored = int(_mirror([hash_a])[0])
    return min(bin(hash_a ^ hash_b).count("1"), bin(mirrored ^ hash_b).count("1")) <= STILL_BITS


def still_mirrored(hash_a, hash_b):
    """Two copies' pictures hash alike only mirrored left to right."""
    return bin(hash_a ^ hash_b).count("1") > STILL_BITS >= bin(int(_mirror([hash_a])[0]) ^ hash_b).count("1")


def still_hashes(stash, folder, items, keys):
    """{key: 64-bit difference hash of the still's picture} of `keys`, from its thumbnail (else its file). Each is
    read once and kept in STILL_HASHES until the file changes; one that can't be read is left out."""
    path = os.path.join(folder, STILL_HASHES)
    saved = people.read_json(path, {})
    out, changed = {}, False
    for key in sorted(keys):
        item = items[key]
        stamp = f"{item['path']}|{item.get('size')}|{item.get('mod_time')}"
        known = saved.get(key)
        if isinstance(known, list) and len(known) == 2 and known[0] == stamp:
            out[key] = int(known[1], 16)
            continue
        try:
            value = picture_hash(stash, item)
        except Exception as e:  # a missing or broken file: the image just isn't compared
            log("w", f"duplicates: can't read {key} ({e})")
            continue
        if value is not None:
            out[key], saved[key], changed = value, [stamp, f"{value:016x}"], True
    if changed:
        write_json_file(path, saved)
    return out


def picture_hash(stash, item):
    """The difference hash of a still's thumbnail (Stash's, else the file itself), None if ffmpeg reads nothing."""
    args = ["ffmpeg", "-v", "quiet", "-threads", "1"]
    vf = ["-vf", "scale=9:8,format=gray", "-frames:v", "1", "-f", "rawvideo", "-"]
    if item.get("thumbnail"):
        r = subprocess.run([*args, "-i", "-", *vf], input=stash.get(item["thumbnail"]), capture_output=True, timeout=60)
    else:
        with on_disk(item["path"]) as local:
            r = subprocess.run([*args, "-i", local, *vf], capture_output=True, timeout=60)
    rows = _dhash_rows(r.stdout)
    return rows[0] if rows else None


def marker_scenes(items, found):
    """[(marker, its scene, where it starts in it)] for the markers in `found` whose scene is in `items`: a clip cut
    from late in a scene matches a marker there, but not the scene itself (a cut is looked for in the first seconds of
    the longer item), so the marker links the clip to the scene, and the clip starts that much further in."""
    markers = {c for pair in found for c in pair[:2] if items[c]["type"] == "marker"}
    out = []
    for m in sorted(markers):
        scene = f"scene:{items[m].get('scene')}"
        if scene in items and items[scene]["duration"] > items[m]["duration"]:
            out.append((m, scene, items[m]["offset"]))
    return out


def duplicates_of(conn, item, against):
    """How the items of the types `against` relate to one item: {copies, cut_of, cuts, markers}. cut_of lists what
    it is a cut of, `at` seconds in; cuts what is a cut of it; markers the markers showing the same."""
    item = parse_item(item)
    kind, item_id = item.get("type"), str(item.get("id") or "")
    if kind not in DUPLICATE_TYPES or not item_id.isdigit():
        raise ValueError("duplicates needs an item: {type: image|scene|marker, id}")
    out = {"problem": None, "copies": [], "cut_of": [], "cuts": [], "markers": []}
    against = [t for t in against if t in SEARCH_TYPES]
    if kind not in SEARCH_TYPES or not against:
        return {**out, "problem": "type_not_indexed"}
    remember_duplicates(conn, [kind], against)
    stash = Stash(conn)
    types = {kind} | set(against)
    items = duplicate_items(stash, types)
    key = f"{kind}:{item_id}"
    if key not in items:
        if kind == "image" and "image" in against:  # a still image: its copies among the stills
            for group in still_duplicates(conn, [key]):
                members = [group["keep"], *group["copies"]]
                # mirrored as seen from this picture: flipped against the keep, or the keep flipped against it
                mine = next((bool(m.get("mirrored")) for m in members if (m["type"], m["id"]) == ("image", item_id)), False)
                out["copies"] = [{"type": m["type"], "id": m["id"], **({"mirrored": True} if bool(m.get("mirrored")) != mine else {})}
                                 for m in members if (m["type"], m["id"]) != ("image", item_id)]
            if out["copies"] or key in still_items(stash):
                return out
        return {**out, "problem": "not_video"}
    index = search.Index(np, data_dir(conn), CLIP_MODEL)
    if not index.item_vectors(kind, [(kind, item_id)])[0]:
        return {**out, "problem": "not_indexed" if len(index) else "index_empty"}
    found = same_items(stash, index, items, {key}, {k for k, v in items.items() if v["type"] in against}, types)
    mirrored = mirror_flags(conn, items) if found else None
    for short, long, at in found:
        file_duplicate(out, items, key, short, long, at, mirrored(short, long))
    # what it is a cut of through a marker: the marker's scene, from the marker's start on (marker_scenes)
    if items[key]["type"] != "marker":
        listed = {(r["type"], r["id"]) for r in out["cut_of"] + out["copies"]}
        for marker, scene, offset in marker_scenes(items, found):
            ref = _ref(items, scene)
            if (ref["type"], ref["id"]) in listed or scene == key or items[key]["duration"] >= items[scene]["duration"]:
                continue
            # the pair says where the shorter one starts in the longer: the clip in the marker, or the marker in it
            at = next(offset + a if short == key else offset - a for short, long, a in found if marker in (short, long))
            out["cut_of"].append({**ref, "at": round(at, 1)})
            listed.add((ref["type"], ref["id"]))
    for refs in list(out.values())[1:]:
        refs.sort(key=lambda r: _order(r["type"], r["id"]))
    return out


def _ref(items, c):
    return {"type": items[c]["type"], "id": items[c]["id"]}


def _order(kind, item_id):
    return kind, int(item_id)


@functools.lru_cache(maxsize=None)
def _key_order(key):
    """_order of an item key ("image:12"): sorting look-alike pairs asks for it a million times."""
    return _order(*key.split(":"))


def keeper_order(items, members):
    """The members that are files (not markers), the one to keep first."""
    files = [c for c in members if items[c]["type"] != "marker"]
    if not files:
        return []
    longest = max(items[c]["duration"] for c in files)

    def rank(c):
        quality = clip_quality(items[c]["id"], items[c])
        return (items[c]["duration"] >= (1 - DUPLICATE_LENGTH) * longest, quality[:-1],
                DUPLICATE_RANK[items[c]["type"]], quality[-1])
    return sorted(files, key=rank, reverse=True)


def positions(found, root):
    """{item: seconds into `root` where it starts}, following the pairs (shorter, longer, at) found to be the
    same."""
    steps = {}
    for short, long, at in found:
        steps.setdefault(short, []).append((long, -at))
        steps.setdefault(long, []).append((short, at))
    pos, todo = {root: 0.0}, [root]
    while todo:
        c = todo.pop()
        for other, step in steps.get(c, []):
            if other not in pos:
                pos[other] = pos[c] + step
                todo.append(other)
    return pos


def same_items(stash, index, items, of, against, types, saved=None):
    """[(shorter, longer, seconds into the longer where it starts)] of the look-alike pairs between the keys `of`
    and `against` that are the same clip; saved: where to keep the look-alike pairs between runs."""
    if _RUN is not None and saved:  # prepare_duplicates: an unchanged combination answers from its saved answer
        table = run_pair_table(index)
        chosen = table.select(of, against)
        if table.ready(chosen):
            before = people.read_json(answer_file(saved), {})
            if before.get("inputs") == table.digest(chosen):
                return [tuple(p) for p in before.get("same") or []]
        pairs = table.pairs_of(chosen)
    else:
        pairs = lookalike_pairs(index, items, of, against, saved)
    return same_clip_pairs(stash, index.dir, items, pairs, types, saved) if pairs else []


def answer_file(saved):
    """Where same_clip_pairs keeps a combination's answer: next to its look-alike pairs (`saved`)."""
    return os.path.splitext(saved)[0] + ".same.json"


def run_pair_table(index):
    """The PairTable of every look-alike pair prepare_duplicates goes through, built once; its saved verdicts and
    openings are read again after a combination added some."""
    if "table" not in _RUN:
        lookalike_pairs(index, {}, set(), set(), "union")  # fills _RUN["pairs"]
        every = {k: v for kind in _RUN["types"] for k, v in (_RUN["items"].get(kind) or {}).items()}
        _RUN["table"] = PairTable(every, _RUN["pairs"], item_cache_keys(every))
        _RUN["frames_changed"] = True
    if _RUN.pop("frames_changed", False):
        _RUN["table"].refresh(frame_cache(os.path.join(index.dir, "frames.json")))
    return _RUN["table"]


class PairTable:
    """Look-alike pairs as arrays, so each combination of types picks its own and fingerprints them (same_inputs())
    without going through 100,000s of pairs in Python."""

    def __init__(self, items, pairs, key):
        self.items, self.pairs, self.key = items, pairs, key
        self.names = list(dict.fromkeys(c for pair in pairs for c in pair))
        place = {c: n for n, c in enumerate(self.names)}
        self.a = np.array([place[a] for a, _ in pairs], np.int64)
        self.b = np.array([place[b] for _, b in pairs], np.int64)
        self.code = np.array([search.item_code(c) for c in self.names], np.int64)
        self.hash = np.array([key_hash(key[c]) for c in self.names], np.int64)
        self.checked = np.zeros(len(pairs), bool)
        self.read = np.zeros(len(self.names), bool)

    def refresh(self, cache):
        """Which pairs have a saved verdict and which items a saved opening, in frames.json (`cache`)."""
        self.checked = np.array([has_verdict(cache.get(pair_key)) for *_, pair_key
                                 in ordered_pairs(self.items, self.pairs, self.key)], bool)
        self.read = np.array(["seq" in (cache.get(self.key[c]) or []) for c in self.names], bool)

    def select(self, of, against):
        """Mask of the pairs with one item in `of` and the other in `against`."""
        in_of = np.array([c in of for c in self.names], bool)
        in_against = np.array([c in against for c in self.names], bool)
        return (in_of[self.a] & in_against[self.b]) | (in_against[self.a] & in_of[self.b])

    def ready(self, chosen):
        """Every item of the chosen pairs has its opening saved (else same_clip_pairs reads it)."""
        return bool(self.read[self.a[chosen]].all() and self.read[self.b[chosen]].all())

    def digest(self, chosen):
        return inputs_digest(np.stack([self.code[self.a[chosen]], self.code[self.b[chosen]]], axis=1),
                             np.stack([self.hash[self.a[chosen]], self.hash[self.b[chosen]]], axis=1),
                             self.checked[chosen])

    def pairs_of(self, chosen):
        return [self.pairs[n] for n in np.flatnonzero(chosen)]


def duplicates(conn, args):
    """The duplicates mode: {item, against?}, or {of?, against?} with clips against clips when neither is given."""
    of, against = _duplicate_types(args.get("of"), "of"), _duplicate_types(args.get("against"), "against")
    if args.get("item") is not None:
        item = parse_item(args["item"])
        return duplicates_of(conn, item, against or [item.get("type")])
    default = [t for t in DUPLICATE_TYPES if t in SEARCH_TYPES][:1]  # images when they're indexed
    of, against = of or against or default, against or of or default
    if not set(of) <= set(SEARCH_TYPES) or not set(against) <= set(SEARCH_TYPES):
        return {"problem": "type_not_indexed", "groups": []}
    if not len(search.Index(np, data_dir(conn), CLIP_MODEL)):
        return {"problem": "index_empty", "groups": []}
    remember_duplicates(conn, of, against)
    groups = typed_duplicates(conn, of, against)
    if "image" in of and "image" in against:  # still images are copies only of other still images
        groups = groups + still_duplicates(conn)
    return {"problem": None, "groups": groups}


def _duplicate_types(value, name):
    if value is None:
        return None
    given = value if isinstance(value, list) else [value]
    types = [t for t in DUPLICATE_TYPES if t in given]
    if not types or any(t not in DUPLICATE_TYPES for t in given):
        raise ValueError(f"duplicates: {name} takes image, scene and marker")
    return types


def find_duplicates(conn, args):
    """The find_duplicates mode, started as a plugin job (runPluginTask without a task name; it isn't in Stash's task
    list, since it is for plugins such as DeDuplicatorrr): compares what a duplicates call for `of` and `against` would, as a Stash task, so a
    caller can show its progress in Stash's task list, and saves the verdicts, so the duplicates call that follows
    answers in seconds. It changes nothing in the library."""
    answer = duplicates(conn, {k: args[k] for k in ("of", "against") if args.get(k) is not None})
    if answer["problem"]:
        raise RuntimeError(f"Find duplicates: {answer['problem']}")
    log("i", f"duplicates: {len(answer['groups'])} groups found")
    return {"groups": len(answer["groups"])}


def remember_duplicates(conn, of, against):
    """Keeps the types a caller asked to compare in duplicates.json, so Update search index prepares them too."""
    path = os.path.join(data_dir(conn), "search", "duplicates.json")
    asked = asked_duplicates(conn)
    pair = [sorted(of), sorted(against)]
    if pair in asked or pair == [["image"], ["image"]]:
        return
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path + ".tmp", "w") as f:
        json.dump({"asked": asked + [pair]}, f)
    os.replace(path + ".tmp", path)


def asked_duplicates(conn):
    """[[of, against]] that callers asked to compare, besides clips against clips."""
    asked = people.read_json(os.path.join(data_dir(conn), "search", "duplicates.json"), {}).get("asked")
    return [p for p in asked or [] if isinstance(p, list) and len(p) == 2]


def video_clips(stash):
    """{image id: video file} of every image that is a video clip."""
    clips = {}
    for rows in stash.pages("image", f"visual_files {{ ... on VideoFile {{ {VIDEO_FIELDS} }} }}", VIDEO_IMAGES):
        for i in rows:
            f = (i.get("visual_files") or [None])[0] or {}
            if f.get("duration") and f.get("path"):
                clips[i["id"]] = f
    return clips


VIDEO_IMAGES = {"files_filter": {"video_file_filter": {"duration": {"value": 0, "modifier": "GREATER_THAN"}}}}


def file_duplicate(out, items, key, short, long, at, flags=None):
    """Put the other item of a same-clip pair into out's markers, copies, cut_of or cuts, as seen from `key`;
    `flags`: {"mirrored": True} when it matched mirrored."""
    other, flags = long if short == key else short, flags or {}
    if items[other]["type"] == "marker":
        out["markers"].append(_ref(items, other))
    elif items[short]["duration"] >= (1 - DUPLICATE_LENGTH) * items[long]["duration"]:
        out["copies"].append({**_ref(items, other), **flags})
    else:
        out["cut_of" if short == key else "cuts"].append({**_ref(items, other), "at": round(at, 1), **flags})


def duplicate_items(stash, types):
    """{"image:12" / "scene:5" / "marker:7": item} of the videos of `types`: clips, scenes with a file and markers
    in one. An item is its file's fields plus type, id and offset (where it starts in the file); a marker also has
    its scene's id and preview (the url of the mp4 Stash makes of it), its length running to its end or for
    MARKER_LENGTH seconds."""
    kinds = [(kind, read) for kind, read in (("image", duplicate_clips), ("scene", duplicate_scenes),
                                             ("marker", duplicate_markers)) if kind in types]
    known = {} if _RUN is None else _RUN["items"]
    with ThreadPoolExecutor(3) as pool:  # Stash answers them side by side
        reading = {kind: pool.submit(read, stash) for kind, read in kinds if kind not in known}
        found = {kind: known[kind] if kind in known else reading[kind].result() for kind, _ in kinds}
    if _RUN is not None:
        _RUN["items"].update(found)
    return {k: v for kind, _ in kinds for k, v in found[kind].items()}


def duplicate_clips(stash):
    return {f"image:{i}": {**f, "type": "image", "id": str(i), "offset": 0} for i, f in video_clips(stash).items()}


def duplicate_scenes(stash):
    items = {}
    for s in (s for rows in stash.pages("scene", f"files {{ {VIDEO_FIELDS} }}") for s in rows):
        f = (s.get("files") or [None])[0] or {}
        if f.get("duration") and f.get("path"):
            items[f"scene:{s['id']}"] = {**f, "type": "scene", "id": str(s["id"]), "offset": 0}
    return items


def duplicate_markers(stash):
    items = {}
    for m in (m for rows in stash.pages("marker", f"seconds end_seconds stream scene {{ id files {{ {VIDEO_FIELDS} }} }}")
              for m in rows):
        scene = m.get("scene") or {}
        f = (scene.get("files") or [None])[0] or {}
        start = float(m.get("seconds") or 0)
        if f.get("path") and f.get("duration") and start < f["duration"]:
            items[f"marker:{m['id']}"] = {**f, "type": "marker", "id": str(m["id"]), "offset": start,
                                          "duration": marker_end(m, start, f["duration"]) - start,
                                          "scene": str(scene.get("id")), "preview": m.get("stream")}
    return items


def same_video(a, b):
    """A marker and its own scene, or two markers of one scene: they look alike but aren't copies."""
    if "marker" not in (a["type"], b["type"]):
        return False
    scene_a, scene_b = (x["id"] if x["type"] == "scene" else x.get("scene") for x in (a, b))
    return scene_a is not None and scene_a == scene_b


def lookalike_pairs(index, items, of, against, saved=None):
    """lookalike_pairs_of(), except while prepare_duplicates runs: then the pairs between every item of the types
    it prepares are found once (and kept in lookalikes/<types>.json), and each combination takes its own from
    them; it sees the same pairs, in the same order."""
    if _RUN is None or not saved:
        return lookalike_pairs_of(index, items, of, against, saved)
    if "pairs" not in _RUN:
        every = {k: v for kind in sorted(_RUN["types"]) for k, v in (_RUN["items"].get(kind) or {}).items()}
        path = os.path.join(index.dir, "lookalikes", f"{'+'.join(sorted(_RUN['types']))}.json")
        _RUN["pairs"] = lookalike_pairs_of(index, every, set(every), set(every), path)
    if saved == "union":
        return _RUN["pairs"]
    return [(a, b) for a, b in _RUN["pairs"] if (a in of and b in against) or (a in against and b in of)]


def lookalike_pairs_of(index, items, of, against, saved=None):
    """Pairs of items (keys of `items`), one in `of` and the other in `against`, whose search-index pictures
    (averaged over each item's frames) look alike (DUPLICATE_LOOK), each pair once, shorter first by key; [] when
    none of them is in the index. With `saved` (a file), the pairs are kept there with what the index read of each
    item, and the next run compares only new and changed items with the rest: a minute less per update on 16,000
    items, as comparing everything with everything is most of the work."""
    keys, vectors = indexed_vectors(index, items, of | against)
    rows_of = np.array([n for n, k in enumerate(keys) if k in of], np.int64)
    rows_against = np.array([n for n, k in enumerate(keys) if k in against], np.int64)
    if not len(rows_of) or not len(rows_against):
        return []
    look = Lookalikes(np.concatenate(vectors), keys, items)
    stamps = {k: known and known[0] for k, known in zip(keys, index.lookup(keys))} if saved else {}
    before = people.read_json(saved, {}) if saved else {}
    if before.get("look") == DUPLICATE_LOOK and isinstance(before.get("stamps"), dict):
        same = {k for k in keys if k in before["stamps"] and before["stamps"][k] == stamps[k]}
        new = np.array([n for n, k in enumerate(keys) if k not in same], np.int64)
        pairs = {(a, b) for a, b in before.get("pairs") or [] if a in same and b in same
                 and ((a in of and b in against) or (a in against and b in of))}
        pairs |= look.between(np.intersect1d(rows_of, new), rows_against)
        pairs |= look.between(rows_of, np.intersect1d(rows_against, new))
    else:
        pairs = look.between(rows_of, rows_against)
    place = {k: n for n, k in enumerate(look.by_rank)}  # key order as an int: sorting 100,000s of pairs
    pairs = sorted(pairs, key=lambda p: place[p[0]] * len(place) + place[p[1]])
    if saved:
        save_lookalikes(saved, before, stamps, pairs)
    return [tuple(p) for p in pairs]


def indexed_vectors(index, items, codes):
    """(keys, [vectors per type]) of the `items` that are in the search index, for the types in `codes`."""
    keys, vectors = [], []
    for kind in sorted({k.split(":")[0] for k in codes}):
        found, vecs = index.item_vectors(kind, [tuple(k.split(":", 1)) for k in items if k.startswith(f"{kind}:")])
        keys += [f"{t}:{i}" for t, i in found]
        vectors.append(vecs)
    return keys, vectors


def save_lookalikes(saved, before, stamps, pairs):
    """Saves lookalike_pairs' pairs and stamps, when they changed."""
    if (before.get("stamps") == stamps and before.get("pairs") == [list(p) for p in pairs]
            and before.get("look") == DUPLICATE_LOOK):
        return
    os.makedirs(os.path.dirname(saved), exist_ok=True)
    with open(saved + ".tmp", "w") as f:
        json.dump({"look": DUPLICATE_LOOK, "stamps": stamps, "pairs": pairs}, f)
    os.replace(saved + ".tmp", saved)


class Lookalikes:
    """Search-index vectors of items (`keys`), compared to find the pairs that look alike."""

    def __init__(self, vectors, keys, items):
        self.vectors, self.items = vectors, items
        order = sorted(range(len(keys)), key=lambda n: _key_order(keys[n]))
        self.rank = np.argsort(np.array(order))  # rank[row]: the row's place in key order
        self.by_rank = [keys[n] for n in order]
        self.marker = np.array([items[k]["type"] == "marker" for k in self.by_rank])

    def between(self, rows_a, rows_b):
        """{(key, key)} of rows in `rows_a` and `rows_b` that look alike, lower key first; a marker and the scene
        (or marker) of the same video don't count."""
        out = set()
        if not len(rows_a) or not len(rows_b):
            return out
        others = self.vectors[rows_b].T
        for start in range(0, len(rows_a), 2000):
            chunk = rows_a[start:start + 2000]
            a, b = np.nonzero(self.vectors[chunk] @ others > DUPLICATE_LOOK)
            ra, rb = self.rank[chunk[a]], self.rank[rows_b[b]]
            lo, hi = np.minimum(ra, rb), np.maximum(ra, rb)
            keep = lo != hi
            out.update(self.pairs(lo[keep].tolist(), hi[keep].tolist()))
        return out

    def pairs(self, lows, highs):
        for x, y in zip(lows, highs):
            first, second = self.by_rank[x], self.by_rank[y]
            if not ((self.marker[x] or self.marker[y]) and same_video(self.items[first], self.items[second])):
                yield first, second


def clip_cache_key(f):
    """The key of an item's hashes in frames.json: its file, for a scene and a marker with its type, for a marker
    with its span too, so a moved marker is read again (a clip's key is the one it always had)."""
    key = f"{f['path']}#{f.get('size')}#{f.get('mod_time')}"
    kind = f.get("type", "image")
    if kind == "marker":
        return f"marker:{key}#{f['offset']:g}-{f['offset'] + f['duration']:g}"
    return key if kind == "image" else f"{kind}:{key}"


def item_cache_keys(items):
    """{item: clip_cache_key} of `items`, worked out once per prepare_duplicates for each set of items."""
    if _RUN is None:
        return {c: clip_cache_key(f) for c, f in items.items()}
    memo = _RUN.setdefault("cache_keys", {})
    return {c: memo[c] if c in memo else memo.setdefault(c, clip_cache_key(f)) for c, f in items.items()}


def _cache_key_type(part):
    head = part.split(":", 1)[0]
    return head if head in ("scene", "marker") else "image"


def same_clip_pairs(stash, folder, items, pairs, types, saved=None):
    """[(shorter, longer, seconds into the longer where it starts)] of the look-alike pairs that are the same clip.
    Each item's opening is read once (cut_start()); only pairs whose openings match have their middles read
    (middle_matches()). Both are kept in frames.json between runs, for items that still exist (of `types`; those of
    other types are kept as they are); an item that can't be read is tried again next run. With `saved` (the
    look-alike pairs' file), the answer is kept next to it with a digest of what it came from, so a run where
    those are as before (all openings read, the same pairs, files and saved verdicts) answers without comparing."""
    cache_path = os.path.join(folder, "frames.json")
    cache = frame_cache(cache_path)
    keys = item_cache_keys(items)
    key = {c: keys[c] for pair in pairs for c in pair}
    todo = sorted({c for c in key if "seq" not in (cache.get(key[c]) or [])}, key=_key_order)
    live = set(keys.values())

    def save():
        alive = {k: v for k, v in cache.items()
                 if all(part in live or _cache_key_type(part) not in types for part in k.split("\n"))}
        with open(cache_path + ".tmp", "w") as f:
            json.dump(alive, f)
        os.replace(cache_path + ".tmp", cache_path)
        if len(alive) < len(cache):  # the next combination sees what it would read from the file
            for gone in cache.keys() - alive.keys():
                del cache[gone]
    log("i", f"duplicates: {len(pairs)} look-alike pairs, {len(todo)} items to read")
    answer_path = answer_file(saved) if saved else None
    found, starts = checked_pairs(items, pairs, key, cache)
    if answer_path and not todo and _RUN is None:  # under prepare_duplicates, same_items has looked already
        before = people.read_json(answer_path, {})
        if before.get("inputs") == same_inputs(items, pairs, key, cache):
            return [tuple(p) for p in before.get("same") or []]
    with ThreadPoolExecutor(max(WORKERS, 8)) as pool:
        read_openings(pool, stash, items, todo, key, cache)
        if todo:
            save()
        openings = {c: cache.get(key[c], {"seq": ""}) for pair in starts for c in pair}
        unlike_path = os.path.join(folder, "lookalikes", f"unlike-{'+'.join(sorted(types))}.npy")
        digest = {pair: pair_digest(key[pair[0]] + "\n" + key[pair[1]]) for pair in starts}
        known, unlike = unlike_digests(unlike_path), set()
        starts = opening_starts(starts, openings, {pair for pair, d in digest.items() if d in known}, unlike)
        save_unlike(unlike_path, known, {digest[pair] for pair in unlike}, len(digest))
        pending = {pool.submit(middle_matches, items[short], items[long], start):
                   (short, long, key[short] + "\n" + key[long], start)
                   for (short, long), start in starts.items() if start is not None}
        log("i", f"duplicates: {len(pending)} new pairs open alike, checking further in")
        failed = False
        for n, (future, (short, long, pair_key, start)) in enumerate(pending.items()):
            if n % DUPLICATE_SAVE == DUPLICATE_SAVE - 1:
                log("p", n / len(pending))
                save()
            try:
                cache[pair_key] = {"same": future.result(), "check": DUPLICATE_CHECK, "at": start}
                found.append((short, long, pair_key))
            except Exception as e:
                log("w", f"duplicates: {pair_key!r}: {e}")
                failed = True
    if todo or pending:  # unchanged otherwise: 8 MB not written again
        save()
        if _RUN is not None:
            _RUN["frames_changed"] = True
    out = same_pairs(found, key, cache)
    if answer_path and not failed and all("seq" in (cache.get(key[c]) or []) for c in key):  # else: retried next run
        write_json_file(answer_path, {"inputs": same_inputs(items, pairs, key, cache), "same": out})
    return out


_FRAMES = {}  # {path: (mtime, frames.json)}: read once per call while the file is unchanged


def frame_cache(path):
    """frames.json's hashes and verdicts, read once per prepare_duplicates (8 MB on 17,000 items), and once per call
    otherwise (a duplicates answer's mirrored flags read it after same_clip_pairs did)."""
    if _RUN is None:
        try:
            stamp = os.stat(path).st_mtime_ns
        except OSError:
            stamp = None
        if path not in _FRAMES or _FRAMES[path][0] != stamp:
            _FRAMES[path] = (stamp, people.read_json(path, {}))
        return _FRAMES[path][1]
    if "frames" not in _RUN:
        _RUN["frames"] = people.read_json(path, {})
    return _RUN["frames"]


def same_inputs(items, pairs, key, cache):
    """A digest of what same_clip_pairs' answer comes from: the pairs, their items' files and which pairs have a
    saved verdict (another combination of types may have checked one this one didn't). PairTable.digest() gives
    the same from its arrays."""
    checked = [has_verdict(cache.get(pair_key)) for *_, pair_key in ordered_pairs(items, pairs, key)]
    return inputs_digest(np.array([(search.item_code(a), search.item_code(b)) for a, b in pairs], np.int64),
                         np.array([(key_hash(key[a]), key_hash(key[b])) for a, b in pairs], np.int64),
                         np.array(checked, bool))


def inputs_digest(codes, hashes, checked):
    """same_inputs() of the pairs' item codes and file key hashes ([pair, 2]) and verdict flags."""
    h = hashlib.blake2b(f"{DUPLICATE_CHECK}\n".encode(), digest_size=16)
    for part in (np.ascontiguousarray(codes, "<i8"), np.ascontiguousarray(hashes, "<i8"),
                 np.ascontiguousarray(checked, np.uint8)):
        h.update(part.reshape(-1).tobytes())
    return h.hexdigest()


@functools.lru_cache(maxsize=None)
def key_hash(file_key):
    """An int64 standing for an item's key in frames.json."""
    return int.from_bytes(hashlib.blake2b(file_key.encode(), digest_size=8).digest(), "little", signed=True)


def has_verdict(saved):
    """A frames.json entry is a pair's verdict of this DUPLICATE_CHECK."""
    return isinstance(saved, dict) and saved.get("check") == DUPLICATE_CHECK


@functools.lru_cache(maxsize=None)
def pair_digest(pair_key):
    """8 bytes standing for a pair's files (their keys in frames.json), as an int."""
    return int.from_bytes(hashlib.blake2b(pair_key.encode(), digest_size=8).digest(), "little", signed=True)


def unlike_digests(path):
    """The pairs known not to open alike (lookalikes/unlike-<types>.npy, for this DUPLICATE_CHECK), as a set of
    digests."""
    try:
        saved = np.load(path)
    except (OSError, ValueError):
        return set()
    return set(saved[1:].tolist()) if len(saved) and int(saved[0]) == DUPLICATE_CHECK else set()


def save_unlike(path, known, found, pairs):
    """Saves the unlike pairs: those known before and those found now. Only those found now once they've grown to 4
    times the pairs there are, as pairs of files that are gone or changed pile up (a digest can't tell whose it is),
    and every combination of types adds its own."""
    if found <= known:
        return
    digests = known | found if len(known | found) <= 4 * max(pairs, 1000) else found
    os.makedirs(os.path.dirname(path), exist_ok=True)
    np.save(path + ".tmp.npy", np.array([DUPLICATE_CHECK, *sorted(digests)], np.int64))
    os.replace(path + ".tmp.npy", path)


def ordered_pairs(items, pairs, key):
    """[(shorter, longer, pair key in frames.json)] of `pairs`; worked out once per prepare_duplicates, whose
    combinations of types share most pairs."""
    memo = {} if _RUN is None else _RUN.setdefault("ordered", {})
    out = []
    for pair in pairs:
        got = memo.get(pair)
        if got is None:
            a, b = pair
            short, long = (a, b) if (items[a]["duration"], _key_order(a)) <= (items[b]["duration"], _key_order(b)) \
                else (b, a)
            got = memo[pair] = (short, long, key[short] + "\n" + key[long])
        out.append(got)
    return out


def checked_pairs(items, pairs, key, cache):
    """([(short, long, pair key)] already checked with this DUPLICATE_CHECK, {(short, long): None} still to check)."""
    found, todo = [], {}
    for short, long, pair_key in ordered_pairs(items, pairs, key):
        if has_verdict(cache.get(pair_key)):
            found.append((short, long, pair_key))
        else:
            todo[short, long] = None
    return found, todo


def same_pairs(found, key, cache):
    """[(short, long, seconds in)] of the checked pairs whose verdict is the same clip."""
    out = []
    for short, long, pair_key in found:
        verdict = cache[pair_key]
        if verdict["same"]:
            at = verdict.get("at")  # verdicts saved before `at` was
            if at is None:
                at = cut_start(cache[key[short]], cache[key[long]])
            out.append((short, long, at or 0.0))
    return out


def opening_starts(pairs, openings, unlike=frozenset(), found_unlike=None):
    """{(shorter, longer): seconds into the longer where the shorter starts, or None} of `pairs`, from the saved
    `openings`. An item that opens like more than DUPLICATE_COMMON others opens with an intro (a studio's animated
    logo): where it's the shorter one, it's looked for again further in, until its saved seconds run out. Pairs in
    `unlike` are known not to open alike from their start (an earlier run), so their openings aren't compared
    again; found_unlike, a set, gets every pair that doesn't."""
    after = {}
    starts = {pair: None if pair in unlike else _cut_start(openings[pair[0]], openings[pair[1]]) for pair in pairs}
    if found_unlike is not None:
        found_unlike.update(pair for pair, start in starts.items() if start is None)
    for _ in range(DUPLICATE_WINDOW // DUPLICATE_CUT_SECONDS):
        common = collections.Counter(c for pair, start in starts.items() if start is not None for c in pair)
        again = {c for c, n in common.items() if n > DUPLICATE_COMMON}
        if not again:
            break
        for c in again:
            opening, skipped = _opening(openings[c]["seq"], after.get(c, 0))
            after[c] = skipped + len(opening)
        for (short, long) in starts:
            if short in again:
                starts[short, long] = _cut_start(openings[short], openings[long], after[short])
    return starts


def _cut_start(short, long, after=0):
    """cut_start(), once per pair of openings per prepare_duplicates: its combinations of types share most pairs."""
    if _RUN is None:
        return cut_start(short, long, after)
    memo = _RUN.setdefault("cuts", {})
    k = (short["seq"], long["seq"], after)
    if k not in memo:
        memo[k] = cut_start(short, long, after)
    return memo[k]


def opening_hashes(stash, item):
    """{"seq": ...} of the item's opening, as frame_hashes(). A marker's is read from its start for DUPLICATE_WINDOW
    seconds (at most its length): from its preview when Stash made one (small, so cheap to decode), else from the
    scene's file."""
    if item["type"] != "marker":
        return frame_hashes(item["path"])
    seconds = min(DUPLICATE_WINDOW, item["duration"])
    hashes = []
    if item.get("preview"):
        try:
            with tempfile.NamedTemporaryFile(suffix=".mp4") as f:
                f.write(stash.get(item["preview"]))
                f.flush()
                hashes = hashes_at(f.name, 0, seconds)
        except Exception as e:
            log("d", f"duplicates: marker {item['id']}: no usable preview ({e}), reading the scene instead")
    if len(hashes) < DUPLICATE_RATE:
        hashes = hashes_at(item["path"], item["offset"], seconds)
    return {"seq": _seq_text(hashes)}


def read_openings(pool, stash, items, todo, key, cache):
    """Reads the opening hashes of the items in `todo` into cache[key[item]]; one that can't be read is left out."""
    futures = {pool.submit(opening_hashes, stash, items[c]): c for c in todo}
    for n, future in enumerate(futures):
        if n % 100 == 0:
            log("p", n / max(len(todo), 1))
        try:
            cache[key[futures[future]]] = future.result()
        except Exception as e:
            log("w", f"duplicates: {futures[future]}: {e}")


def same_clip_groups(pairs):
    """Groups of clips joined by `pairs`, transitively."""
    parent = {}

    def root(x):
        while parent.setdefault(x, x) != x:
            x = parent[x]
        return x
    for a, b in pairs:
        parent[root(a)] = root(b)
    groups = {}
    for c in parent:
        groups.setdefault(root(c), []).append(c)
    return list(groups.values())


def clip_quality(clip_id, f):
    """Which copy to keep: resolution, then bitrate, size, length, lowest id."""
    return ((f.get("width") or 0) * (f.get("height") or 0), f.get("bit_rate") or 0, f.get("size") or 0,
            f.get("duration") or 0, -int(clip_id))


def search_types(args):
    types = args.get("types") or SEARCH_TYPES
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
    index = search.Index(np, data_dir(conn), CLIP_MODEL)
    if not len(index):
        return {"problem": "index_empty", "tag": None, "results": [], "total": 0}
    types, (offset, limit) = search_types(args), page_arg(args, 500)
    use = LEARN_TAGS and args.get("learned", True) is not False
    tag = learned.Learned(np, index.dir, CLIP_MODEL).find(text) if use else None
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
    return extract_frame(file["path"], round(at, 1), SEARCH_SCALE)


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


STUDIO_TYPES = ("scene", "image")
STUDIO_WHICH = ("missing", "differs", "all")


def code_order(code):
    """Sorts item codes ("scene:12") by type, then by id as a number."""
    kind, _, item_id = code.partition(":")
    return kind, int(item_id) if item_id.isdigit() else 0


def studio(conn, args):
    """{item?, which?, types?, hosts?, limit?, offset?} -> {problem, read, items: [{type, id, studio, guess, watermark,
    look, handles, text}], total}: the studio of scenes and images, from the text read in them (a watermark) and from the studios
    of the items that look most alike (the look). With Text reading off, or before an item's text is read, the look
    alone answers; with Visual search off (the look needs its index), the watermarks alone. See stashnet_text.py; changes
    nothing in Stash."""
    item, which, types, (offset, limit) = studio_args(args)
    root = data_dir(conn)
    with read_text_file(os.path.join(root, "search")) if READ_TEXT else contextlib.nullcontext({}) as read:
        return studio_read(conn, args, (item, which, types, offset, limit), root, read)


def studio_read(conn, args, asked, root, read):
    """studio() with the text read so far (`read`) open."""
    item, which, types, offset, limit = asked
    index = search.Index(np, root, CLIP_MODEL) if search_feature(root) is not False else None
    indexed = {"%s:%s" % search.item_of(c) for c in index.codes()} if index is not None and len(index) else set()
    code = f"{item['type']}:{item['id']}" if item else None
    problem = studio_problem(conn, read, index, indexed, code)
    if problem:
        return {"problem": problem, "read": len(read), "items": [], "total": 0}
    universe = [code] if code else sorted(
        (c for c in indexed | set(read) if c.split(":")[0] in types),
        key=code_order)
    stash = Stash(conn)
    studios = {str(s["id"]): s for s in stash.studios()}
    hosts = text.host_set(args.get("hosts"))
    keys, host_ids = text.studio_keys(studios.values(), hosts)
    sizes = {sid: (s.get("scene_count") or 0) + (s.get("image_count") or 0) for sid, s in studios.items()}
    stored = stash.item_studios()
    found = {c: text.watermarks(read_words(read, c), keys, sizes) for c in universe}
    listed, unlisted = studios_not_in_stash(studios, hosts)
    new_keys = text.name_keys(unlisted.values(), text.listed_names, hosts)
    new = {}
    handle_hosts = text.handle_hosts(hosts)
    for c in universe:
        new[c], found[c] = text.listed_watermark(read_words(read, c), new_keys, found[c], handle_hosts)
    chosen = [code] if code else studio_chosen(which, found, new, stored, studios, host_ids)
    report = StudioReport(stash, studios, host_ids, stored, read, found)
    report.new, report.listed = new, listed
    report.cam = {c for c in chosen if text.is_cam(read_words(read, c))}
    report.platforms = text.platform_ids(studios.values())
    report.seen = item_looks(index, chosen, stored, host_ids, (report.cam, report.platforms)) if indexed else {}
    report.read_handles(chosen, handle_hosts, root)
    out = [entry for entry in map(report.entry, chosen)
           if entry["guess"] is not None or entry["new_studio"] or code or which != "missing"]
    out.sort(key=guess_order)
    return {"problem": None, "read": len(read), "items": page(out, offset, limit), "total": len(out)}


def studio_problem(conn, read, index, indexed, code):
    """Why studio() can't answer, or None: nothing read and no look (Visual search off or its index empty), or the
    item asked about is in neither."""
    if index is None and not read:
        return "nothing_read" if READ_TEXT else "ocr_off"
    if index is not None and not len(index) and not read:
        return "index_empty"
    if code and code not in indexed and code not in read:
        return "not_indexed" if index is not None else unread_problem(Stash(conn), code)
    return None


def read_words(read, code):
    """The text read in an item, from read_text_file()'s {code: {text}}; None before it's read."""
    return (read.get(code) or {}).get("text")


def studio_args(args):
    """studio()'s arguments, checked: (item or None, which, types, (offset, limit or None))."""
    item = item_arg(args, "studio")
    which = args.get("which") or "missing"
    if which not in STUDIO_WHICH:
        raise ValueError(f"which takes missing, differs or all, not {which!r}")
    types = list_arg(args, "types", STUDIO_TYPES, STUDIO_TYPES, "studio's types are scene and image")
    return item, which, types, page_arg(args)


def item_arg(args, mode):
    """A scene or image given as `item`, or None."""
    item = parse_item(args.get("item")) if args.get("item") is not None else None
    if item is not None and (item.get("type") not in STUDIO_TYPES or not str(item.get("id") or "").isdigit()):
        raise ValueError(f"{mode}'s item is a scene or an image: {{type: scene|image, id}} or its Stash link")
    return item


def list_arg(args, key, allowed, default, message):
    """A list argument (one value counts as a list of it), each value one of `allowed`."""
    values = args.get(key) or default
    values = values if isinstance(values, (list, tuple)) else [values]
    wrong = [v for v in values if v not in allowed]
    if wrong:
        raise ValueError(f"{message}, not {wrong[0]!r}")
    return values


def page_arg(args, default=None):
    """(offset, limit) for a mode that pages: limit defaults to `default`, None being all of them."""
    offset = int(args.get("offset") or 0)
    if offset < 0:
        raise ValueError(f"offset can't be negative, not {offset}")
    return offset, int(args["limit"]) if args.get("limit") else default


def page(items, offset, limit):
    """The page of `items` page_arg() asked for."""
    return items[offset:offset + limit] if limit else items[offset:]


STUDIO_LIST = os.path.join(os.path.dirname(os.path.abspath(__file__)), "studios.json.gz")


@functools.lru_cache(maxsize=1)
def studio_list():
    """{id: studio} of the studio list that ships with StashNet: the studios of stash-boxes, so a watermark can name a
    studio that isn't in Stash yet. Each studio: {id, name, endpoint, aliases?, sites?, parent?}."""
    try:
        with gzip.open(STUDIO_LIST, "rt", encoding="utf-8") as f:
            doc = json.load(f)
    except (OSError, ValueError):
        return {}
    return {s["id"]: {**s, "endpoint": part["endpoint"]} for part in doc.get("lists") or [] for s in part["studios"]}


def studios_not_in_stash(studios, hosts=()):
    """(every listed studio, the listed studios not in Stash): not linked to one of Stash's studios by stash ID, and
    not named like one (by name or alias). A host (`hosts`, normalised names) is never one: a network named after a
    host is the host."""
    listed = studio_list()
    linked = {(x.get("endpoint"), x["stash_id"]) for s in studios.values() for x in s.get("stash_ids") or []}
    names = {n for s in studios.values() for n in text.studio_names(s)} | set(hosts)
    return listed, {i: s for i, s in listed.items() if (s["endpoint"], i) not in linked
                    and not names & set(map(text.normalise, [s.get("name"), *(s.get("aliases") or [])]))
                    and not set(hosts) & {text.domain_label(site) for site in s.get("sites") or []}}


def studio_chosen(which, found, new, stored, studios, host_ids):
    """The items of `found` ({code: watermarks}) that studio() answers for: with no studio in Stash (or a host),
    with a watermark of another studio than Stash's (`new`: {code: a listed studio not in Stash, or None}), or all."""
    if which == "missing":
        return [c for c in found if stored.get(c) is None or stored[c] in host_ids]
    if which == "differs":
        return [c for c in found if stored.get(c) is not None and (new.get(c) or (
                found[c] and not studio_family(stored[c], studios) & {sid for sid, _ in found[c]}))]
    return list(found)


def guess_order(entry):
    """studio()'s order: sure guesses first, then watermarks, then by the look's share."""
    guess = entry["guess"] or {}
    return not guess.get("sure"), guess.get("how") != "watermark", entry["guess"] is None, -(guess.get("share") or 0)


class StudioReport:
    """studio()'s answer for each item: what Stash has, the guess, the watermarks, the look and the handles."""

    def __init__(self, stash, studios, host_ids, stored, read, found):
        self.stash, self.studios, self.host_ids, self.stored = stash, studios, host_ids, stored
        self.read, self.found, self.seen, self.handles = read, found, {}, {}
        self.new, self.listed = {}, {}
        self.cam, self.platforms = set(), set()

    def read_handles(self, chosen, hosts, root):
        """The handles read in `chosen`, with the performers they may be (handle_entries)."""
        read = {c: text.handles(read_words(self.read, c), hosts) for c in chosen}
        self.handles = handle_entries(self.stash, root, read)[0]

    def new_entry(self, sid, key):
        """A listed studio Stash doesn't have, as studio() answers it: what to add, and where it's described."""
        studio = self.listed[sid]
        parent = self.listed.get(studio.get("parent") or "")
        return {"name": studio["name"], "stash_id": sid, "endpoint": studio["endpoint"], "key": key,
                "parent": parent and parent["name"], "sites": studio.get("sites") or []}

    def entry(self, c):
        studios, found, seen = self.studios, self.found[c], self.seen.get(c)
        new = self.new.get(c)
        guess = text.combine(found[0][0] if found else None, seen)
        if new and guess:
            guess["sure"] = False  # the text names a studio Stash doesn't have: the look can't be sure of another
        if c in self.cam and guess and guess["how"] == "look" and guess["id"] not in self.platforms:
            guess["sure"] = False  # a cam recording that looks like a studio's scenes, not a cam site's
        kind, item_id = c.split(":", 1)
        return {"type": kind, "id": item_id,
                "studio": studio_entry(self.stored.get(c), studios, self.host_ids),
                "guess": guess and {**guess, "name": studio_name(guess["id"], studios)},
                "watermark": [{"id": sid, "name": studio_name(sid, studios), "key": key} for sid, key in found],
                "look": seen and {"id": seen[0], "name": studio_name(seen[0], studios), "share": seen[1]},
                "new_studio": new and self.new_entry(*new),
                "cam": c in self.cam,
                "handles": self.handles.get(c, []),
                "text": read_words(self.read, c) or []}


TEXT_NAMES = ("studio", "performer")


def unread_problem(stash, code):
    """Why an item has no text: "too_long" when it's longer than Longest scene or clip (Read text leaves it out),
    else "not_read". Asks Stash for that one item's length, only with a limit set."""
    if TEXT_MAX_MINUTES:
        kind, item_id = code.split(":", 1)
        try:
            if (stash.duration(kind, item_id) or 0) > TEXT_MAX_MINUTES * 60:
                return "too_long"
        except Exception as e:
            log("w", f"couldn't read the length of {code}: {e}")
    return "not_read"


def text_mode(conn, args):
    """{item?, query?, names?, types?, hosts?, limit?, offset?} -> {problem, read, items: [{type, id, text, found,
    handles}], total}:
    the text read in scenes and images (Text reading), one item's, those whose text contains `query`
    (case, spaces and punctuation ignored), and with `names` the studios and performers each names. Only the
    stored text is used, so it answers in about a second for a whole library."""
    item, query = item_arg(args, "text"), query_arg(args)
    names = list_arg(args, "names", TEXT_NAMES, [], "names takes studio and performer")
    types = list_arg(args, "types", STUDIO_TYPES, STUDIO_TYPES, "text's types are scene and image")
    offset, limit = page_arg(args)
    if not READ_TEXT:
        return {"problem": "ocr_off", "read": 0, "items": [], "total": 0}
    root = data_dir(conn)
    with read_text_file(os.path.join(root, "search")) as read:
        return text_read(conn, args, (item, query, names, types, offset, limit), read, root)


def unmatched_mode(conn, args):
    """{types?, hosts?, min_items?, limit?, offset?} -> {problem, read, items: [{text, key, count, examples,
    new_studio}], total}: the short lines of text (a watermark's) read in `min_items` (default 5) or more scenes and
    images that name none of Stash's studios or performers, nor a host or cam site (text.unmatched), most items first.
    A studio or alias made in Stash names them all from then on; new_studio is the listed studio (studio()'s
    new_studio) one names, to add from its stash-box. Only the stored text is used."""
    types = list_arg(args, "types", STUDIO_TYPES, STUDIO_TYPES, "unmatched's types are scene and image")
    min_items = int(args["min_items"]) if args.get("min_items") is not None else 5
    if min_items < 1:
        raise ValueError(f"min_items is 1 or more, not {min_items}")
    offset, limit = page_arg(args)
    if not READ_TEXT:
        return {"problem": "ocr_off", "read": 0, "items": [], "total": 0}
    with read_text_file(os.path.join(data_dir(conn), "search")) as read:
        if not read:
            return {"problem": "nothing_read", "read": 0, "items": [], "total": 0}
        items = {c: read_words(read, c) for c in read if c.split(":")[0] in types}
        count = len(read)
    stash = Stash(conn)
    studios = {str(s["id"]): s for s in stash.studios()}
    hosts = text.host_set(args.get("hosts"))
    studio_keys = text.studio_keys(studios.values(), hosts)[0]
    performers = text.HandleTable(text.performer_handles(stash.performer_urls()))
    listed, unlisted = studios_not_in_stash(studios, hosts)
    new_keys = text.name_keys(unlisted.values(), text.listed_names, hosts)
    report = StudioReport(stash, studios, set(), {}, {}, {})
    report.listed = listed
    out = []
    for key, written, codes in text.unmatched(items, studio_keys, performers, text.handle_hosts(hosts), min_items):
        new = text.names_in([written], new_keys)
        out.append({"text": written, "key": key, "count": len(codes),
                    "examples": [dict(zip(("type", "id"), c.split(":", 1))) for c in codes[:5]],
                    "new_studio": report.new_entry(*new[0]) if new else None})
    return {"problem": None, "read": count, "items": page(out, offset, limit), "total": len(out)}


def text_read(conn, args, asked, read, root):
    """text_mode() with the text read so far (`read`) open."""
    item, query, names, types, offset, limit = asked
    if not read:
        return {"problem": "nothing_read", "read": 0, "items": [], "total": 0}
    code = f"{item['type']}:{item['id']}" if item else None
    if code and code not in read:
        return {"problem": unread_problem(Stash(conn), code), "read": len(read), "items": [], "total": 0}
    codes = [code] if code else text_codes(read, types, query)
    stash = Stash(conn)
    hosts = text.host_set(args.get("hosts"))
    handles = {c: text.handles(read[c].get("text"), text.handle_hosts(hosts)) for c in codes}
    handles, people_found = handle_entries(stash, root, handles,
                                           stash.performer_urls() if "performer" in names else None)
    performer_names = {str(p["id"]): p["name"] for p in people_found}
    finders = name_finders(stash, names, hosts, people_found, performer_names)
    out = []
    for c in codes:
        texts = read[c].get("text") or []
        found = names_found(texts, finders)
        if names and not code and not query and not found:
            continue  # asked only for names: the items that name something
        kind, item_id = c.split(":", 1)
        out.append({"type": kind, "id": item_id, "text": texts, "found": found,
                    "handles": handles[c]})
    return {"problem": None, "read": len(read), "items": page(out, offset, limit), "total": len(out)}


def query_arg(args):
    """text()'s `query`, normalized; None without one."""
    if args.get("query") is None:
        return None
    query = text.normalise(args["query"])
    if not query:
        raise ValueError("text's query needs letters or digits")
    return query


def text_codes(read, types, query):
    """The items of `types` whose text was read, those containing `query` when one is given."""
    return read.matching(types, query)


def name_finders(stash, names, hosts, people_found, performer_names):
    """{kind: (keys, sizes, {id: name})} to find studios and performers named in text, for the kinds in `names`."""
    finders = {}
    if "studio" in names:
        studios = {str(s["id"]): s for s in stash.studios()}
        keys, _ = text.studio_keys(studios.values(), hosts)
        sizes = {sid: (s.get("scene_count") or 0) + (s.get("image_count") or 0) for sid, s in studios.items()}
        finders["studio"] = (keys, sizes, {sid: s["name"] for sid, s in studios.items()})
    if "performer" in names:
        finders["performer"] = (text.performer_keys(people_found, hosts), {}, performer_names)
    return finders


def names_found(texts, finders):
    """[{kind, id, name, key}] of what `finders` find in `texts`."""
    return [{"kind": kind, "id": found_id, "name": label.get(found_id, ""), "key": key}
            for kind, (keys, sizes, label) in finders.items() for found_id, key in text.names_in(texts, keys, sizes)]


def item_looks(index, codes, stored, host_ids, cam=None, k=text.NEIGHBOURS, chunk=512):
    """{item code: (studio id, share)} of the look of each item in `codes`: the studios of the k items of its type
    whose average picture is most like its own (the item itself left out). `cam` is (the codes of cam recordings, the
    cam sites' studio ids): for those items a cam site among the neighbours wins (text.look's prefer)."""
    cam_codes, platforms = cam or ((), ())
    looks = {}
    for kind in STUDIO_TYPES:
        wanted = [c for c in codes if c.startswith(f"{kind}:")]
        if not wanted:
            continue
        found, vectors = index.item_vectors(kind)
        position = {f"{t}:{i}": n for n, (t, i) in enumerate(found)}
        rows = [position[c] for c in wanted if c in position]
        labels = [stored.get(f"{t}:{i}") for t, i in found]
        keep = min(k, len(found) - 1)
        for start in range(0, len(rows) if keep > 0 else 0, chunk):
            part = rows[start:start + chunk]
            scores = vectors[part] @ vectors.T
            scores[np.arange(len(part)), part] = -np.inf
            top = np.argpartition(-scores, keep - 1, axis=1)[:, :keep]
            for row, near in zip(part, top):
                code = f"{found[row][0]}:{found[row][1]}"
                guess = text.look([labels[n] for n in near], host_ids, platforms if code in cam_codes else ())
                if guess:
                    looks[code] = guess
    return looks


def studio_family(sid, studios):
    """The studio, its parent and its children: a watermark of any of them doesn't differ from it."""
    parent = str(((studios.get(sid) or {}).get("parent_studio") or {}).get("id") or "")
    children = {i for i, s in studios.items() if str((s.get("parent_studio") or {}).get("id") or "") == sid}
    return {sid, *children} | ({parent} if parent else set())


def studio_name(sid, studios):
    return (studios.get(sid) or {}).get("name") or ""


def studio_entry(sid, studios, host_ids):
    return None if sid is None else {"id": sid, "name": studio_name(sid, studios), "host": sid in host_ids}


def performer_entry(pid, names):
    return None if pid is None else {"id": pid, "name": names.get(pid, "")}


FEW_HANDLES = 10  # up to this many handles, handle_entries asks Stash only for the performers they're in


def handle_entries(stash, root, handles, people_found=None):
    """({code: [{host, handle, performer, new_performer}]}, Stash's performers (people_found, or read when a handle
    needs them)): each handle with the performer whose name, alias or link it is, or one OCR error from it for 8 or more
    letters (text.find_handle). Else, when the handle looks like one
    (text.index_key), the person of the performer indexes with that name or alias: the Stash performer they were
    joined to, or `new_performer` (name, disambiguation, image_url, stash_ids) when Stash hasn't got them yet."""
    people_found = people_found or []
    written = {h["handle"] for hs in handles.values() for h in hs}
    if written and not people_found and len(written) <= FEW_HANDLES:
        # only the performers a handle is in: a few tens of ms, against every performer's links (~0.3 s for 1,400)
        people_found = stash.performers_with(sorted(written))
        by_handle = text.performer_handles(people_found)
        if any(text.normalise(w) not in by_handle for w in written):
            people_found = []  # one isn't written as Stash has it: compare with everyone (one OCR error off too)
    if written and not people_found:
        people_found = stash.performer_urls()
    names = {str(p["id"]): p["name"] for p in people_found}
    by_handle = text.HandleTable(text.performer_handles(people_found))
    asked = {text.index_key(h["handle"]) for hs in handles.values() for h in hs
             if text.find_handle(text.normalise(h["handle"]), by_handle) is None} - {None}
    by_index = people.name_lookup(root, text.normalise, text.HALF, text.FUZZY_KEY - 1) if asked else {}
    out = {}
    for c, found in handles.items():
        out[c] = []
        for h in found:
            pid, person = text.find_handle(text.normalise(h["handle"]), by_handle), None
            key = text.index_key(h["handle"])
            if pid is None and key and by_index:
                person = text.find_handle(key, by_index)
                pid = person and person.get("local_id")
            out[c].append({**h, "performer": performer_entry(pid, names),
                           "new_performer": None if pid or not person else new_performer(person)})
    return out, people_found


def new_performer(person):
    """A performer index person Stash hasn't got, as handle_entries answers it."""
    return {"name": person["name"], "disambiguation": person.get("disambiguation") or "",
            "image_url": person.get("image_url"),
            "stash_ids": [{"endpoint": person["endpoints"][site], "stash_id": sid}
                          for site, sid in sorted((person.get("ids") or {}).items())
                          if (person.get("endpoints") or {}).get(site)]}


def similar(conn, args):
    """{item: {type: marker|image|scene, id, at?} or a Stash link, types?, limit?, offset?} -> like search_text, ranked by
    how much each item looks like this one. The item's own scene and that scene's markers are left out, so the
    results come from other videos. With `image` (base64 JPEG, the frame on screen) that picture is compared;
    else a scene with `at` is compared by the frame nearest that moment, else by all its frames."""
    item = args.get("item")
    item = item if isinstance(item, dict) else parse_item(item)
    kind, item_id = item.get("type"), str(item.get("id") or "")
    if kind not in search.TYPES or not item_id:
        raise ValueError("similar needs an item: {type: marker|image|scene, id}")
    index = search.Index(np, data_dir(conn), CLIP_MODEL)
    if not len(index):
        return {"problem": "index_empty", "results": [], "total": 0}
    at = item.get("at") if isinstance(item.get("at"), (int, float)) else None
    stash = Stash(conn)
    query = None if args.get("image") else index.vector_of(kind, item_id, at)
    if query is None:
        query, problem = picture_vector(stash, item, args)
        if problem:
            return {"problem": problem, "results": [], "total": 0}
    exclude, types, (offset, limit) = same_scene(stash, kind, item_id), search_types(args), page_arg(args, 500)
    results = index.rank(query, types, offset + limit, exclude=exclude)[offset:]
    return {"problem": None, "results": results, "total": index.count(types, exclude)}


def picture_vector(stash, item, args):
    """(vector, None) for the picture sent with the call, else the item's own picture; (None, problem) if that fails."""
    try:
        picture = base64.b64decode(args["image"]) if args.get("image") else item_picture(stash, item)
        if picture is None:
            return None, "unreadable"
        return ml_image_vector(picture), None
    except urllib.error.HTTPError as e:
        return None, ml_problem(e, "search")
    except (urllib.error.URLError, TimeoutError, ConnectionError):
        return None, "ml_unreachable"


def search_health(conn):
    index = search.Index(np, data_dir(conn), CLIP_MODEL)
    return {"model": CLIP_MODEL, "pictures": len(index), "built_at": index.updated_at or None, **index.counts(),
            "types": list(SEARCH_TYPES),
            "learned_tags": len(learned.Learned(np, index.dir, CLIP_MODEL)), "learn_tags": LEARN_TAGS}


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
        weights = np.array([w for _, w in found])
        found = [found[i] for i in rng.choice(len(found), size, replace=False, p=weights / weights.sum())]
    return [vector for vector, _ in found]


def for_you(conn, args):
    """{types?, limit?, offset?, seed?} -> like search: what looks most like something you like. Each picture scores its
    similarity to the closest of a random sample of your liked items (FOR_YOU_SAMPLE, a better liked one more
    often), so the order changes from call to call; the same `seed` gives the same order. Liked items and the
    markers of liked scenes are left out: you know those already."""
    index = search.Index(np, data_dir(conn), CLIP_MODEL)
    if not len(index):
        return {"problem": "index_empty", "results": [], "total": 0}
    liked, liked_markers = liked_items(Stash(conn))
    sample = liked_sample(index, liked, np.random.default_rng(args.get("seed")))
    if not sample:
        return {"problem": "nothing_liked", "results": [], "total": 0}
    sample = np.stack(sample).T
    exclude = {(kind, item_id) for kind, item_id, _ in liked} | {("marker", m) for m in liked_markers}
    types, (offset, limit) = search_types(args), page_arg(args, 500)
    return {"problem": None,
            "results": index.rank_by(lambda vectors: (vectors @ sample).max(axis=1), types,
                                     offset + limit, exclude)[offset:],
            "total": index.count(types, exclude)}


def ml_reachable(url=None):
    try:
        with urllib.request.urlopen(f"{(url or ML_URL).rstrip('/')}/ping", timeout=5) as resp:
            return resp.status == 200
    except Exception:
        return False


def check_ml(args):
    """Whether an ML server answers at `url`, before it is saved as the ML server address (Tools → StashNet)."""
    url = str(args.get("url") or "").strip()
    if not url.startswith(("http://", "https://")):
        return {"reachable": False, "problem": "not_a_url"}
    return {"reachable": ml_reachable(url), "problem": None}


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
    for rows in prefetched(stash.pages("scene", files)):
        found, hashed, missing = sprite_files(rows, root, kind)
        videos += found
        sprites.add(hashed, missing)
    for rows in prefetched(stash.pages("marker", f"seconds scene {{ id {files} }}")):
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
    for scenes in prefetched(stash.pages("scene", "files { duration fingerprints { type value } }")):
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
    for images in prefetched(stash.pages("image", "visual_files { ... on VideoFile { duration fingerprints { type "
                                                  "value } } }", VIDEO_IMAGES)):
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
    for images in prefetched(stash.pages("image", "visual_files { ... on ImageFile { width height fingerprints { "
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


def stash_time(text):
    """A Stash date ("2026-12-14T11:54:47Z") as Unix time; None when there's none."""
    return datetime.datetime.fromisoformat(text.replace("Z", "+00:00")).timestamp() if text else None


def update_checks(stash):
    """Whether the plugin source StashNet was installed from has a newer one, as Settings → Plugins marks it (the
    source's date is later). Unknown when StashNet wasn't installed from a source or Stash can't read it."""
    packages = stash.query("{ installedPackages(type: Plugin) { package_id version date "
                           "source_package { version date } } }")["installedPackages"] or []
    mine = next((p for p in packages if p["package_id"] == PLUGIN_ID), None)
    source = (mine or {}).get("source_package") or {}
    if not source.get("date") or not mine.get("date"):
        return [unknown_check("stashnet_update")]
    newer = stash_time(source["date"]) > stash_time(mine["date"])
    return [check_result("stashnet_update", 1, [{"type": "version", "id": source["version"],
                                                 "installed": mine["version"]}] if newer else [])]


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
    return path if path and not file_exists(path) else None


SEARCHABLE = {"marker": None, "image": None, "scene": {"file_count": {"value": 0, "modifier": "GREATER_THAN"}}}


def search_totals(stash, index_dir):
    """What a full index holds, for Info's "indexed / total": Stash's counts of the markers, images and scenes the
    update reads, and the tags learned (None with Learn your tags off)."""
    totals = {kind: stash.count(kind, SEARCHABLE[kind]) if kind in SEARCH_TYPES else 0 for kind in search.TYPES}
    totals["tags"] = len(learned.Learned(np, index_dir, CLIP_MODEL)) if LEARN_TAGS else None
    return totals


def changed_waiting(stash, index, since, unreadable):
    """([item], changed): up to CHECK_ITEMS items Stash added or changed since `since` (the last listing) that the next
    update reads, and how many of them are indexed already (the rest are in Stash's count and not the index's)."""
    found, changed = [], 0
    pages = (sources for kind in SEARCH_TYPES for where in (changed_since(kind, since) if since else [])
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
    index = search.Index(np, data_dir(conn), CLIP_MODEL)
    totals, counts = search_totals(stash, index.dir), index.counts()
    total = sum(totals[kind] for kind in search.TYPES)
    unreadable = {item: entry.get("error") for item, entry in
                  people.read_json(os.path.join(index.dir, FAILED_FILE), {}).items() if entry.get("version") == VERSION}
    retry = people.read_json(os.path.join(index.dir, RETRY_FILE), {})
    with auto_state(conn) as state:
        since = ((state.get("listed") or {}).get(SEARCH_TASK) or {}).get("listed_at")
    changed, indexed = changed_waiting(stash, index, since and since - DELTA_MARGIN, unreadable)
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
    folder = os.path.join(data_dir(conn), "search")
    with read_text_file(folder) as read:
        stored = read.counts()
        unreadable = {code: entry.get("error") for code, entry in
                      people.read_json(os.path.join(folder, TEXT_FAILED_FILE), {}).items()
                      if entry.get("version") == VERSION}
        retry = people.read_json(os.path.join(folder, TEXT_RETRY_FILE), {})
        with auto_state(conn) as state:
            since = ((state.get("listed") or {}).get(TEXT_TASK) or {}).get("listed_at")
        changed = []
        for kind in TEXT_TYPES:
            for where in changed_since(kind, since - DELTA_MARGIN) if since else []:
                for _, sources in stash.text_source_pages(kind, where):
                    old = read.src_of(code for code, _ in sources)
                    changed += [code for code, (src, _, _) in sources
                                if code in old and old[code] != src and code not in unreadable]
    counts, waiting = {}, len(set(changed))
    for kind in TEXT_TYPES:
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
    if reads_nothing(gallery.root):
        return [check_result("faces_pending", 0, [], "info"), check_result("faces_failed", 0, [])]
    performers = stash.performers()
    names = {p["id"]: p["name"] for p in performers}
    known = {row["key"]: row["url"] for row in gallery.rows}
    wanted = [*local_profile_pictures(performers), *folder_pictures(gallery.root, performers)]
    changed = {pid for key, pid, _, url in wanted if known.get(key) != url}
    mined = {pid: keys for pid, keys in gallery.mined.items() if pid in names and pid not in changed}
    refs = {}
    for row, emb in gallery.embeddings():
        if emb is not None:
            refs.setdefault(row["id"], []).append(emb)
    mode = learning(gallery.root)
    since = (((people.read_json(os.path.join(gallery.root, "auto_update.json"), {}).get("listed") or {})
              .get(FACE_TASK) or {}).get("listed_at"))
    previews = mode != "all"
    if not LEARN_FROM_SCENES:
        items = []
    elif since:  # the next update picks only from what changed since it last listed everything
        items = delta_tagged_items(stash, previews, since - DELTA_MARGIN, changed,
                                   people.read_json(os.path.join(gallery.root, "gallery", RETRY_FILE), {}))
    else:
        items = stash.tagged_items(previews)
    picked = pick_items(items, refs, mined, names, mode)
    tagged = sum(stash.count(kind, HAS_PERFORMERS) for kind in TAGGED_KINDS) if LEARN_FROM_SCENES else 0

    def as_item(key):
        kind, item_id = key.split(":", 1)
        return {"type": kind, "id": item_id}

    pending = [{"type": "performer", "id": str(pid)} for pid in changed] + [as_item(key) for key in picked]
    retry = people.read_json(os.path.join(gallery.root, "gallery", RETRY_FILE), {})
    total = max(len(wanted) + tagged, len(pending))
    return [check_result("faces_pending", total, pending, "info"),
            check_result("faces_failed", total,
                         [{**as_item(key), "error": error} for key, error in retry.items() if key in picked])]


def blank_picture(side=64):
    """A grey PNG, to ask Immich ML for an answer."""
    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))

    rows = (b"\x00" + b"\x80" * side) * side
    return (PNG_SIGNATURE + chunk(b"IHDR", struct.pack(">IIBBBBB", side, side, 8, 0, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(rows)) + chunk(b"IEND", b""))


def model_checks(root):
    """Whether Immich ML can load and run the models of the features that are on: it answers /ping without them.
    The first call loads them, and downloads them when they are new."""
    if not ml_reachable():
        return [unknown_check("ml_models")]
    picture, failing = blank_picture(), []
    models = (*((("search", ml_image_vector),) if search_feature(root) is not False else ()),
              *((("faces", ml_faces),) if learning(root) != "off" else ()),
              *((("ocr", ml_text),) if READ_TEXT else ()))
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
    pictured = {pid for _, pid, _, _ in local_profile_pictures(performers)}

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
    if reads_nothing(gallery.root):  # nobody's face is learned on purpose: not worth listing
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
    stash = Stash(conn)
    faces_on, search_on = learning(gallery.root) != "off", search_feature(gallery.root) is not False
    out = []
    for names, run in (
            (("ml_models",), lambda: model_checks(gallery.root)),
            *(((("faces_pending", "faces_failed"), lambda: face_update_checks(stash, gallery)),
               (("scene_covers",), lambda: cover_checks(stash)),
               (("scene_previews", "clip_previews"), lambda: preview_checks(stash)),
               (("performer_faces", "performer_pictures", "scenes_with_performers", "images_with_performers"),
                lambda: performer_checks(stash, gallery))) if faces_on else ()),
            *(((("scrubber_sprites", "marker_screenshots", "markers_past_end"), lambda: generated_checks(stash)),)
              if search_on and {"scene", "marker"} & set(SEARCH_TYPES) else ()),
            *(((("image_thumbnails",), lambda: thumbnail_checks(stash)),) if search_on and "image" in SEARCH_TYPES else ()),
            *(((("search_pending", "search_failed", "search_unreadable"), lambda: search_index_checks(stash, conn)),)
              if search_on else ()),
            (("scan_options",), lambda: scan_option_checks(stash)),
            (("stashnet_update",), lambda: update_checks(stash)),
            (("library",), lambda: library_counts(stash)),
            *(((("text_pending", "text_failed"), lambda: text_checks(stash, conn)),) if READ_TEXT else ())):
        if only is not None and not set(names) & only:
            continue
        try:
            out += run()
        except Exception as e:
            log("w", f"health checks {', '.join(names)}: {e}")
            out += [unknown_check(name) for name in names]
    try:
        name_markers(stash, out)
    except Exception as e:
        log("w", f"health checks: marker names: {e}")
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
    faces = {"problem": "needs_numpy", "performers": 0, "learned": 0, "people": 0, "external": [], "built_at": None,
             "learning": learning(data_dir(conn)), "auto_update": {"on": AUTO_UPDATE, "next_at": None}, "task_error": None}
    searching = {"problem": "needs_numpy", "model": CLIP_MODEL, "pictures": 0, "built_at": None,
                 **dict.fromkeys(search.TYPES, 0), "types": list(SEARCH_TYPES), "ocr": {"on": bool(READ_TEXT), "read": 0, "problem": None, "task_error": None},
                 "task_error": None}
    result = {"api": API, "version": VERSION, "capabilities": CAPABILITIES, "ml_url": ML_URL, "faces": faces,
              "search": searching, "features": features(data_dir(conn)), "workers": WORKERS, "text_max_minutes": TEXT_MAX_MINUTES, "cpus": available_cpus(), "match_threshold": MATCH_THRESHOLD,
              "suggest_genders": sorted(SUGGEST_GENDERS)}
    if np is None:
        return result
    gallery = Gallery(conn)
    with_face = [row for row in gallery.rows if row["face"]]
    performers = len({row["id"] for row in with_face if not is_folder_person(row["id"])})
    index = people_index(conn, gallery)
    problem = faces_problem(index, performers)
    if not problem:
        start_update_if_due(conn)  # health is asked whenever StashGifs opens
    with auto_state(conn) as state:
        last = last_update_at(state)
        errors = state.get("errors") or {}
    faces.update(problem=problem, performers=performers, learned=len(with_face),
                 people=index.manifest["people"] if index else performers,
                 external=[external_entry(gallery.root, db) for db in people.summary(gallery.root, MODEL)],
                 built_at=gallery.updated_at or None,
                 task_error=errors.get("update_faces"))
    if AUTO_UPDATE:  # at the latest: any edit runs it sooner
        faces["auto_update"]["next_at"] = last + AUTO_DAILY
    fill_search_health(conn, gallery, searching, problem, errors)
    if learning(gallery.root) == "off":
        faces["problem"] = "faces_off"
    if (args or {}).get("checks"):  # reads the whole library: only for callers that ask
        checks = (args or {}).get("checks")
        add_health_checks(result, conn, gallery, set(checks) if isinstance(checks, list) else None)
    return result


def last_update_at(state):
    """When the auto-update last started, finished or did a round; 0 if never."""
    return max(state.get("started_at") or 0, state.get("finished_at") or 0, (state.get("round") or {}).get("at") or 0)


def fill_search_health(conn, gallery, searching, face_problem, errors):
    """Fills health's search part; the ML server being away (`face_problem`) is search's problem too."""
    searching.update(search_health(conn), task_error=errors.get("update_search"))
    with read_text_file(os.path.join(data_dir(conn), "search")) as read:
        searching["ocr"].update(read=len(read), task_error=errors.get("update_text"))
    if search_feature(gallery.root) is False:
        searching["problem"] = "search_off"
    elif face_problem == "ml_unreachable":
        searching["problem"] = "ml_unreachable"
    else:
        searching["problem"] = None if searching["pictures"] else "index_empty"


def people_index(conn, gallery):
    try:
        return load_index(Stash(conn), gallery)
    except Exception as e:
        log("w", f"people database unavailable: {e}")
        return None


def faces_problem(index, performers):
    if not ml_reachable():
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


BLAS_THREADS = ("OPENBLAS_NUM_THREADS", "OMP_NUM_THREADS", "MKL_NUM_THREADS")


def apply_features(root):
    """Text is read only while Text reading is on (Visual search needn't be). The search index is read at the
    chosen level."""
    global READ_TEXT, SEARCH_LEVEL
    READ_TEXT = text_feature(root) or False
    SEARCH_LEVEL = search_feature(root) or "all"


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
    chosen = {"Performers": learning, SEARCH_NAME: search_feature, "Text reading": text_feature}.get(name)
    if chosen and chosen(root) is None:
        return f"StashNet isn't set up yet: open Settings → Tools → StashNet and choose {name} before running this task"
    return None


def feature_off(root, mode):
    """The problem a mode answers with when its feature is turned off (faces_off, search_off), else None."""
    feature, problem = FEATURE_MODES.get(mode, (None, None))
    if feature == "faces" and learning(root) == "off":
        return problem
    if feature == "search" and search_feature(root) is False:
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
    log("i", f"StashNet {VERSION}: {TASKS.get(mode, mode)} started")
    if mode in TASKS:
        beat(conn)
    try:
        return run(conn)
    except Exception as e:
        error = str(e)
        raise
    finally:
        with auto_state(conn) as state:
            errors = {key: value for key, value in (state.get("errors") or {}).items() if key != mode}
            state["errors"] = {**errors, mode: error} if error else errors
        task = TASKS.get(mode)
        if task:
            update_ended(conn, task)


def main():
    global np
    payload = json.load(sys.stdin)
    conn, args = payload.get("server_connection") or {}, payload.get("args") or {}
    mode = args.get("mode", "health")
    try:
        configure(Stash(conn))
        apply_features(data_dir(conn))
        if args.get("hookContext") is not None:  # before numpy: a bulk edit runs one hook per item
            print(json.dumps({"output": hook(conn, args["hookContext"])}))
            return
        for name in BLAS_THREADS:  # before numpy loads: ranking the index mustn't take every core from Stash
            os.environ.setdefault(name, str(WORKERS))
        np = people.ensure_numpy(data_dir(conn))
        if mode in TASKS and args.get("auto") and not settle(conn, mode):
            print(json.dumps({"output": {"deferred": True}}))
            return
        handlers = {"identify": lambda: identify(conn, args),
                    "update_faces": lambda: run_task(conn, mode, lambda c: refresh(c, bool(args.get("auto")))),
                    "health": lambda: health(conn, args),
                    "update_search": lambda: run_task(conn, mode, lambda c: build_search(c, bool(args.get("auto")))),
                    "update_text": lambda: run_task(conn, mode, lambda c: build_text(c, bool(args.get("auto")))),
                    "search": lambda: search_text(conn, args), "similar": lambda: similar(conn, args),
                    "for_you": lambda: for_you(conn, args),
                    "duplicates": lambda: duplicates(conn, args),
                    "find_duplicates": lambda: run_task(conn, mode, lambda c: find_duplicates(c, args)),
                    "studio": lambda: studio(conn, args),
                    "text": lambda: text_mode(conn, args),
                    "unmatched": lambda: unmatched_mode(conn, args),
                    "sources": lambda: list_sources(conn),
                    "add_index": lambda: add_index(conn, args),
                    "remove_index": lambda: remove_index(conn, args),
                    "check_ml": lambda: check_ml(args)}
        if mode not in handlers:
            raise ValueError(f"unknown mode {mode}")
        if np is None and mode not in ("health", "sources", "add_index", "remove_index", "check_ml"):
            print(json.dumps({"output": without_numpy(mode, args)}))
            return
        setup = not args.get("auto") and not_set_up(data_dir(conn), mode)
        if setup:
            def refuse(c):
                raise RuntimeError(setup)
            run_task(conn, mode, refuse)
        off = feature_off(data_dir(conn), mode)
        if off:
            print(json.dumps({"output": empty_answer(mode, args, off)}))
            return
        print(json.dumps({"output": handlers[mode]()}))
    except Exception as e:
        print(json.dumps({"error": f"StashNet {VERSION}: {e}"}))


if __name__ == "__main__":
    main()
