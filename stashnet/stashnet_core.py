"""StashNet's shared parts: settings, the Stash client, what an item is read from (its frames, its search index
sources), the search index handle, and the auto-update state. Every other module uses it; it uses none of them.
Frames and pictures are in stashnet_frames, the ML server in stashnet_ml, the performer gallery in stashnet_gallery.
"""

import datetime
import functools
import json
import os
import queue
import re
import shutil
import subprocess
import sys
import threading
import time
import urllib.request
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait

import filelock
import learned
import people
import search
import stashnet_hook
import stashnet_index
import stashnet_text as text
import textdb


np = None  # numpy, set by main() (people.ensure_numpy)
PLUGIN_ID = "stashnet"
VERSION = "0.41.2"
API = 5  # reported by health (2: 0.19 renamed the index modes; 3: 0.33 one item's text carries its studio answer;
# 4: for_you takes reverse; 5: the Tag review modes are gone)
# What callers can rely on, reported by health. Add a name for each new mode, argument or result field; never reuse
# one, and drop one only with its mode (docs/developers/plugin-api.md, "Capabilities").
CAPABILITIES = ["identify", "search", "similar", "for_you", "duplicates", "find_duplicates", "health", "update_faces", "update_search",
                "sources", "add_index", "remove_index", "studio", "text", "check_ml", "update_text", "unmatched",
                "overlays", "react", "forget_taste", "backup", "backups", "restore", "performer", "suggest_markers",
                "find_doubts", "doubts", "answer_doubt"]
DATA_DIR = stashnet_hook.DATA_DIR
MANIFEST = people.MANIFEST
IMAGE_KEY, SCENE_KEY = "image:", "scene:"
PART = ".part"  # a file being written, renamed into place when done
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


@functools.cache
def _dies_with_us():
    """`setpriv --pdeathsig KILL` where it works (Linux with util-linux), else nothing. Stash kills only StashNet's own
    process when a request is cancelled, so an ffmpeg started through it stops then instead of running on."""
    if not sys.platform.startswith("linux") or not shutil.which("setpriv"):
        return ()
    guard = ("setpriv", "--pdeathsig", "KILL")
    try:
        works = subprocess.run([*guard, "true"], capture_output=True, timeout=5).returncode == 0
    except (OSError, subprocess.SubprocessError):
        works = False
    return guard if works else ()


class NotInstalled(RuntimeError):
    """ffmpeg or ffprobe is nowhere to be found: no item is to blame, so none is marked as unreadable."""


STASH = None  # the Stash that program() asks, set by configure()


@functools.cache
def _stash_programs():
    """{ffmpegPath, ffprobePath}: those Stash itself uses (its settings, its own folder); empty when it doesn't say."""
    try:
        return STASH.query("{ systemStatus { ffmpegPath ffprobePath } }")["systemStatus"] if STASH is not None else {}
    except Exception as e:
        log("w", f"couldn't ask Stash where ffmpeg is, looking on the PATH: {e}")
        return {}


def program(name):
    """Where `name` (ffmpeg or ffprobe) is: the one Stash uses, else the one on the PATH, None without either. Stash
    started from the macOS Finder has a PATH without Homebrew's folder."""
    path = _stash_programs().get(f"{name}Path")
    return (shutil.which(path) if path else None) or shutil.which(name)


def run(cmd, **kwargs):
    """subprocess.run for ffmpeg and ffprobe: the program stops when StashNet is killed, where the system allows."""
    path = program(cmd[0])
    if not path:
        raise NotInstalled(f"{cmd[0]} wasn't found: set the FFmpeg and FFprobe paths in Stash's Settings → System")
    return subprocess.run([*_dies_with_us(), path, *cmd[1:]], **kwargs)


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
# Auto-update's modes (the autoUpdate setting): off, on (after each edit) or relaxed (at most once a day: RELAXED_GAP
# after the last round, once no edit has come in for RELAXED_QUIET, short enough to fit between scans every half hour)
AUTO_MODES = ("off", "on", "relaxed")
AUTO_RELAXED = False
RELAXED_QUIET = 10 * 60
RELAXED_GAP = 24 * 3600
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
    """(src, path, duration or None) a scene or image's text is read from (see Stash.text_source_pages); None without a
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


@functools.cache
def _plain_opener():
    """urllib's opener without its HTTPS handler, whose SSL context takes ~20 ms to make: one per process."""
    opener = urllib.request.OpenerDirector()
    for handler in (urllib.request.ProxyHandler, urllib.request.UnknownHandler, urllib.request.HTTPHandler,
                    urllib.request.HTTPDefaultErrorHandler, urllib.request.HTTPRedirectHandler, urllib.request.HTTPErrorProcessor):
        opener.add_handler(handler())
    return opener


def urlopen(request, timeout):
    """urllib.request.urlopen, without making an SSL context for an http:// address (Stash, the ML server)."""
    url = request.full_url if isinstance(request, urllib.request.Request) else request
    if url.lower().startswith("http://"):
        return _plain_opener().open(request, timeout=timeout)
    return urllib.request.urlopen(request, timeout=timeout)


def without_gone(ask, ids):
    """ask(ids), leaving out each id Stash says is gone: it refuses a whole list for one deleted item
    ('image with id 14868 not found'), and the stored ones can be older than Stash's."""
    ids = list(ids)
    while True:
        try:
            return ask(ids)
        except RuntimeError as e:
            gone = re.search(r"with id (\d+) not found", str(e))
            if not gone or gone.group(1) not in map(str, ids):
                raise
            ids = [i for i in ids if str(i) != gone.group(1)]
            if not ids:
                return []  # all gone; an empty list would ask for every item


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
        with urlopen(urllib.request.Request(url, headers=self.headers), timeout=30) as resp:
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
            rows = without_gone(lambda part: self.ask(query, {"ids": part})[field][key],
                                     [str(i) for i in ids[at:at + PAGE_SIZE]])
            if rows:
                yield rows

    def ask(self, query, variables=None):
        req = urllib.request.Request(
            f"{self.base}/graphql",
            data=json.dumps({"query": query, "variables": variables or {}}).encode(),
            headers={**self.headers, "Content-Type": "application/json"},
        )
        with urlopen(req, timeout=300) as resp:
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

    def item_studios(self, codes=None):
        """{"scene:3" / "image:2": studio id or None} of every scene and image, or of only `codes` (item codes)."""
        lists = {"scene": "findScenes", "image": "findImages"}
        ids = {kind: [int(c.split(":", 1)[1]) for c in codes if c.startswith(kind + ":")] for kind in lists} if codes is not None else None
        asked = [kind for kind in lists if ids is None or ids[kind]]  # an empty id list would be every item
        if not asked:
            return {}
        out = {}
        for kind in asked:
            def rows(part, kind=kind):
                where = "" if part is None else f"{kind}_ids: {json.dumps(part)}, "
                return self.query("{ %s(%sfilter: {per_page: -1}) { %ss { id studio { id } } } }"
                                  % (lists[kind], where, kind))[lists[kind]][kind + "s"]
            found = rows(None) if ids is None else without_gone(rows, ids[kind])
            out.update({f"{kind}:{row['id']}": str(row["studio"]["id"]) if row.get("studio") else None for row in found})
        return out

    def performers_stamp(self):
        """(count, latest updated_at) of the performers: changes when one is added, changed or deleted."""
        found = self.query('{ findPerformers(filter: {per_page: 1, sort: "updated_at", direction: DESC}) '
                           '{ count performers { updated_at } } }')["findPerformers"]
        return found["count"], (found["performers"] or [{}])[0].get("updated_at")

    def performer_urls(self):
        return self.query("{ findPerformers(filter: {per_page: -1}) { performers { id name alias_list urls stash_ids { stash_id } } } }")[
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


def auto_mode():
    """"off", "on" or "relaxed": Auto-update as set."""
    if not AUTO_UPDATE:
        return "off"
    return "relaxed" if AUTO_RELAXED else "on"


def relaxed_due(state, now):
    """Relaxed: edits are waiting and the last round auto-update queued ended RELAXED_GAP ago."""
    return bool(state.get("again")) and now - max(state.get("ended_at") or 0, (state.get("round") or {}).get("at") or 0) >= RELAXED_GAP


def start_update(conn, edited):
    """An edit (edited) or a health call: queues the updates when auto-update is on. An edit while they wait or run
    queues them once more when they end, so a bulk edit runs them twice at most; with no edit, they run once a day.
    Relaxed, an edit is only noted until RELAXED_GAP has passed since the last round; the next edit or health call
    then queues them. Returns whether it queued them."""
    if not AUTO_UPDATE:
        return False
    now = time.time()
    with auto_state(conn) as state:
        if edited:
            state["edited_at"] = now
        busy = in_flight(state, now) or (state.get("round") or {}).get("left") and queued_in_stash(conn)
        if edited and (busy or AUTO_RELAXED):
            state["again"] = True
        if busy or not wants_update(state, now, edited):
            return False
        return queue_updates(conn, state, now)


def wants_update(state, now, edited):
    """Whether the updates are due now, auto-update's mode and the last edit and round considered."""
    if AUTO_RELAXED:
        return relaxed_due(state, now) or update_due(state, now)
    return edited or update_due(state, now)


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
    """The item as {type, id, ...}. Also takes a Stash link such as ".../scenes/123?t=312", ".../images/45" or
    ".../performers/12" (t becomes `at`); a mode that doesn't take that type refuses it."""
    if isinstance(item, dict):
        return item
    m = re.search(r"/(scene|image|performer)s/(\d+)", str(item or ""))
    if not m:
        return {}
    t = re.search(r"[?&]t=(\d+(?:\.\d+)?)", str(item))
    return {"type": m.group(1), "id": m.group(2), **({"at": float(t.group(1))} if t else {})}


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
