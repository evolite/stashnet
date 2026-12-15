"""StashNet's shared parts: settings, the Stash client, reading frames and pictures, the ML server, the performer
gallery's reading and matching, the search index handle, and the auto-update state. Every other module uses it;
it uses none of them.
"""

import contextlib
import datetime
import functools
import hashlib
import heapq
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
import urllib.request
import uuid
import zipfile
import zlib
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait

import filelock
import learned
import people
import search
import stashnet_index
import stashnet_text as text
import textdb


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
# Bump when the learning rules change: items examined under older rules are examined again.
RULES = 2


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


def write_errors(path, errors):
    """{item: error} of what the last update failed to read and will try again, for health's checks."""
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path + PART, "w") as f:
        json.dump(errors, f)
    os.replace(path + PART, path)


WrongModel, SiteTaken = stashnet_index.WrongModel, stashnet_index.SiteTaken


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


def start_update_if_due(conn):
    """health: queues the updates when auto-update is on and they haven't run for a day."""
    return start_update(conn, edited=False)


def lower_priority():
    """A background update runs at a lower priority, and ffmpeg children inherit it. Windows has no os.nice."""
    if hasattr(os, "nice"):
        os.nice(10)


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


def read_text_file(folder):
    """The text read so far ({item code: {src, text, frames}}, a textdb.TextStore); empty when the reading rules
    changed since."""
    return textdb.TextStore(folder)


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


def search_health(conn):
    index = search.Index(np, data_dir(conn), CLIP_MODEL)
    return {"model": CLIP_MODEL, "pictures": len(index), "built_at": index.updated_at or None, **index.counts(),
            "types": list(SEARCH_TYPES),
            "learned_tags": len(learned.Learned(np, index.dir, CLIP_MODEL)), "learn_tags": LEARN_TAGS}


def ml_reachable(url=None):
    try:
        with urllib.request.urlopen(f"{(url or ML_URL).rstrip('/')}/ping", timeout=5) as resp:
            return resp.status == 200
    except Exception:
        return False


def blank_picture(side=64):
    """A grey PNG, to ask Immich ML for an answer."""
    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))

    rows = (b"\x00" + b"\x80" * side) * side
    return (PNG_SIGNATURE + chunk(b"IHDR", struct.pack(">IIBBBBB", side, side, 8, 0, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(rows)) + chunk(b"IEND", b""))
