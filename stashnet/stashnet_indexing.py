"""Updating the visual search index: listing what changed, reading frames into vectors, and learning tags (the
update_search task).
"""

import contextlib
import hashlib
import json
import os
import re
import subprocess
import time

import filelock
import learned
import people
import search

import stashnet_core as core
import stashnet_taste
import stashnet_frames
import stashnet_ml
import stashnet_duplicates


def build_search(conn, auto=False):
    """Task "Update search index", incremental: reads only what is new or changed since the last update, and drops
    what is gone, then prepares the duplicates mode (prepare_duplicates()). A failed item is left out and tried again next time, except one that can't be read as it is
    (Unreadable): it waits in failed.json until it changes or StashNet's version does. One update at a time."""
    core.lower_priority()
    if core.search_feature(core.data_dir(conn)) is False:
        core.log("i", "Visual search is off (Tools → StashNet): nothing to update")
        return {"off": True}
    if not stashnet_ml.ml_reachable():
        raise RuntimeError(f"The ML server (Immich ML or stashnet-ml) isn't reachable at {core.ML_URL}")
    with search.update_lock(core.data_dir(conn)):
        return update_search(conn, auto)


def has_new_sprite(stash, how, count):
    """Whether a scene read from decoded frames (`count` pictures) has a sprite now with more tiles at the visual
    search level. Decoding gives at most SCENE_FRAMES[1] pictures, so only a scene with that few is asked about."""
    if count > core.SCENE_FRAMES[1] or how[0] != "sprite":
        return False
    _, sprite, vtt, *_ = how
    try:
        step = core.SEARCH_LEVELS[core.SEARCH_LEVEL][0]  # the tiles the level reads, not the sprite's all
        return bool(sprite and vtt and len(stashnet_frames.vtt_cues(stash.get(vtt).decode(errors="replace"))[step // 2::step]) > count)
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
    path = os.path.join(core.data_dir(conn), DELETED_FILE)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "a") as f:
        filelock.lock(f)
        f.write(json.dumps({"item": f"{kind}:{context['id']}", "at": time.time()}) + "\n")


def deletions_since(conn, since):
    """The items the hook noted as deleted after `since`. Notes older than DELETED_DAYS are dropped."""
    path = os.path.join(core.data_dir(conn), DELETED_FILE)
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


def noted_deletions(conn, after):
    """The items the hook noted as deleted after `after`, read without tidying the notes: for answers."""
    path = os.path.join(core.data_dir(conn), DELETED_FILE)
    if not os.path.exists(path):
        return []
    notes = []
    with open(path) as f:
        for line in f:
            with contextlib.suppress(ValueError):
                notes.append(json.loads(line))
    return sorted({n["item"] for n in notes if n.get("at", 0) > after and n.get("item")})


def open_index(conn):
    """The search index for an answer: items deleted in Stash since its last update are left out, so they aren't
    suggested while Auto-update (relaxed) waits. Stash can give a new item a deleted one's id, so only deletions
    after the update count."""
    index = search.Index(core.np, core.data_dir(conn), core.CLIP_MODEL)
    index.hide(noted_deletions(conn, index.updated_at))
    return index


def update_mode(conn, task, auto, stamp):
    """("full", None) or ("delta", since) for an update of `task`. It lists the whole library when run by hand, the
    first time, a day after the last full listing, or when what decides the reading (`stamp`) changed; otherwise only
    what Stash says changed since the last listing started (less DELTA_MARGIN)."""
    with core.auto_state(conn) as state:
        done = (state.get("listed") or {}).get(task) or {}
    if not auto or done.get("stamp") != stamp or not done.get("listed_at") \
            or time.time() - (done.get("full_at") or 0) >= core.AUTO_DAILY:
        return "full", None
    return "delta", done["listed_at"] - core.DELTA_MARGIN


def listing_done(conn, task, mode, started, stamp):
    """An update of `task` listed all it set out to (`mode`, from `started`): the next delta starts from there."""
    with core.auto_state(conn) as state:
        done = state.setdefault("listed", {}).setdefault(task, {})
        done["listed_at"] = started
        if mode == "full":
            done["full_at"], done["stamp"] = started, stamp


def search_stamp():
    """What decides the reading: a change lists the whole library again. Choosing fewer types is in it, so the full
    listing that follows drops what's no longer chosen; with all of them it's as before they could be chosen."""
    chosen = "" if core.SEARCH_TYPES == tuple(search.TYPES) else "|" + ",".join(core.SEARCH_TYPES)
    return f"{core.CLIP_MODEL}|{core.SEARCH_LEVEL}|{core.SCENE_RULES}|{core.CLIP_RULES}{chosen}"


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
        for where in core.changed_since(kind, since):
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
        core.log("p", min(self.checked / self.total, 1.0))
        if time.time() - self.logged >= PROGRESS_LOG_SECONDS:
            self.logged = time.time()
            core.log("i", f"{self.name}: {self.checked:,} of {self.total:,} items checked, {read:,} read")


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
            self.seen.append(core.np.array([search.item_code(item) for item, _ in sources], core.np.int64))
        todo = []
        for (item, (src, how)), known in zip(sources, self.index.lookup([item for item, _ in sources])):
            same = known is not None and known[0] == search.src_hash(src)
            if same and not (kind == "scene" and has_new_sprite(self.stash, how, known[1])):
                continue
            entry = self.unreadable.get(item)
            if entry and entry.get("src") == src and entry.get("version") == core.VERSION:
                self.waiting[item] = entry
                if known is not None and not same:
                    self.drop.append(item)
                continue
            todo.append((item, src, how, known is not None))
        return todo

    def gone(self):
        """After a full update listed everything: the stored items Stash no longer has (or can't be read now)."""
        codes = self.index.codes()
        listed = core.np.concatenate(self.seen) if self.seen else core.np.zeros(0, core.np.int64)
        return ["%s:%s" % search.item_of(code) for code in codes[~core.np.isin(codes, listed)]]


def search_batches(conn, index, groups, lister, progress, reader):
    """The pages of `groups` as IndexReader.run's batches: each page's items to read, with the stored pictures of
    those that changed, so what they still show keeps its vector."""
    for kind, _, pages in groups:
        for rows, sources in pages:
            todo = lister.page(kind, sources)
            replacing = [item for item, _, _, stored in todo if stored]
            progress.add(rows, reader.done)
            core.beat(conn)
            yield todo, index.pictures(replacing) if replacing else {}


def save_search_failures(index, reader, lister, unreadable, before, deleted, full):
    """Writes failed.json (the items that can't be read as they are) and retry.json (those to try again); returns
    (failed: [(item, src, error, lasting)], unreadable: {item: {src, version, error}})."""
    failed = [(item, src, *timed_out(error, before.get(item))) if not lasting else (item, src, error, lasting)
              for item, src, error, lasting in reader.failed]
    kept = lister.waiting if full else {  # a delta looked at only some: the rest still wait
        **{item: entry for item, entry in unreadable.items() if item not in lister.done and item not in deleted},
        **lister.waiting}
    unreadable = {**kept, **{item: {"src": src, "version": core.VERSION, "error": error}
                             for item, src, error, lasting in failed if lasting}}
    os.makedirs(index.dir, exist_ok=True)
    with open(os.path.join(index.dir, core.FAILED_FILE + core.PART), "w") as f:
        json.dump(unreadable, f)
    os.replace(os.path.join(index.dir, core.FAILED_FILE + core.PART), os.path.join(index.dir, core.FAILED_FILE))
    core.write_errors(os.path.join(index.dir, core.RETRY_FILE), {item: error for item, _, error, lasting in failed if not lasting})
    return failed, unreadable


def update_search_from(conn, auto=False):
    stash = core.Stash(conn)
    index = search.Index(core.np, core.data_dir(conn), core.CLIP_MODEL)
    stamp = search_stamp()
    mode, since = update_mode(conn, core.SEARCH_TASK, auto, stamp)
    started = time.time()
    unreadable = people.read_json(os.path.join(index.dir, core.FAILED_FILE), {})
    before = people.read_json(os.path.join(index.dir, core.RETRY_FILE), {})
    stashnet_taste.resolve(conn, index)  # before deleted items are dropped: a reaction to one keeps its look
    deleted = [] if mode == "full" else [item for item in deletions_since(conn, since) if index.has(item)]
    if deleted:
        index.update([], drop=deleted)
    lister = SearchLister(stash, index, unreadable, mode == "full")
    groups = listing_groups(stash, core.SEARCH_TYPES, stash.search_source_pages, mode, since, before)
    progress = Progress("search index", sum(total for _, total, _ in groups))
    core.log("i", f"search index: {'listing everything' if mode == 'full' else 'reading what changed'} "
             f"({progress.total:,} items)")
    reader = IndexReader(stash, index, on_save=lambda: core.beat(conn))
    reader.run(search_batches(conn, index, groups, lister, progress, reader))
    gone = lister.gone() if mode == "full" and not reader.stopped else []
    if gone or lister.drop:
        index.update([], drop=gone + lister.drop)
    failed, unreadable = save_search_failures(index, reader, lister, unreadable, before, deleted, mode == "full")
    retry = sum(1 for *_, lasting in failed if not lasting)
    if reader.stopped:
        raise RuntimeError(f"Update search index stopped: {reader.stopped}. What it read is kept; check that the ML "
                           "server and Stash are up, then run it again")
    listing_done(conn, core.SEARCH_TASK, mode, started, stamp)
    core.log("i", f"search index: {len(index)} pictures ({reader.added} new from {reader.done - len(failed)} items in "
             f"{time.time() - started:.0f} s, {len(gone) + len(deleted)} gone; {retry} items failed and will be "
             f"retried next update, {len(unreadable)} unreadable until they change)")
    changed = bool(reader.done or gone or deleted or lister.drop)
    with core.auto_state(conn) as state:
        groups = state.get("duplicate_groups")
    if changed or groups is None:  # with nothing new or gone, the groups are as last time (65 s saved here)
        groups = stashnet_duplicates.prepare_duplicates(conn)
        with core.auto_state(conn) as state:
            state["duplicate_groups"] = groups
    # a delta in which Stash changed nothing (not even a tag) leaves the learned tags as they were, unread
    tags = learn_tags(stash, index) if mode == "full" or changed or lister.done else known_tags(index)
    return {"mode": mode, "pictures": len(index), "new": reader.added, "failed": retry, "unreadable": len(unreadable),
            **index.counts(), "duplicate_groups": groups, "learned_tags": tags}


def known_tags(index):
    """The number of tags learned before; 0 with Learn your tags off."""
    return len(learned.Learned(core.np, index.dir, core.CLIP_MODEL)) if core.LEARN_TAGS else 0


def learn_tags(stash, index):
    """Learns a search query for each tag on enough indexed items (learned.py), so searching for a tag's name or
    alias finds what your tagged items look like. Part of Update search index; a failure doesn't fail the update,
    as search then uses the queries learned before. Returns the number of tags, None after a failure; 0 with Learn
    your tags off, keeping what was learned for when it's turned on again. The library's tags are read a page at a
    time: what is learned from is a sample of at most learned.MAX_TRAIN tagged items, and only their vectors are
    read, so a library of millions takes no more memory than one of 50,000."""
    if not core.LEARN_TAGS:
        return 0
    started = time.time()
    try:
        aliases, pages = stash.item_tag_pages()
        digest = hashlib.sha256(json.dumps([index.stamp(), sorted((k, sorted(v)) for k, v in aliases.items())]).encode())
        sample, codes = learned.Sample(), index.codes()
        for items in pages:
            keys = sorted(items)
            digest.update(json.dumps([(k, sorted(items[k])) for k in keys]).encode())
            stored = core.np.isin(core.np.array([search.item_code(k) for k in keys], core.np.int64), codes)
            for key, indexed in zip(keys, stored):
                if indexed:
                    sample.add(key, items[key])
        stamp = digest.hexdigest()
        before = learned.Learned(core.np, index.dir, core.CLIP_MODEL)
        if before.stamp == stamp:  # neither the tags nor the indexed items changed
            return len(before)
        labels = dict(sample.items)
        found, X = index.item_vectors(items=[tuple(key.split(":", 1)) for key in labels])
        names, Q, bias, counts = learned.fit(core.np, X, [labels["%s:%s" % f] for f in found],
                                             counts=sample.counts, total=sample.seen)
        learned.save(core.np, index.dir, core.CLIP_MODEL, names, Q, bias, counts, aliases, stamp)
    except Exception as e:
        core.log("w", f"learned tags: not updated ({e}); search uses the ones learned before")
        return None
    core.log("i", f"learned tags: {len(names)} tags on {learned.MIN_ITEMS}+ of {sample.seen} tagged items "
             f"({len(labels)} learned from), in {time.time() - started:.0f} s")
    return len(names)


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
    return f"{error} ({times} updates in a row)", times >= core.SEARCH_TIMEOUTS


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
        with core.ThreadPoolExecutor(core.WORKERS) as pool:
            try:
                for todo, reuse in batches:
                    for entry in todo:
                        if self.stopped:
                            break
                        self.todo[self.next] = (*entry[:3], reuse, entry[3])
                        self.pending[pool.submit(self.read, self.next)] = self.next
                        self.next += 1
                        while len(self.pending) >= core.WORKERS * 4 and not self.stopped:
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
        finished, _ = core.wait(self.pending, timeout=60, return_when=core.FIRST_COMPLETED)
        for future in finished:
            self.finished(self.pending.pop(future), future)
        self.name_slow()
        self.save_now_and_then()

    def read(self, n):
        item, _, how, reuse, _ = self.todo[n]
        self.started[n] = time.time()
        out = []
        try:
            for key, picture, image in stashnet_frames.search_pictures(self.stash, item, how, reuse):
                if image is None:
                    vector = reuse[picture]
                else:
                    with stashnet_ml.ML_SEARCH_SLOTS:
                        vector = stashnet_ml.ml_image_vector(image)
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
        lasting = isinstance(e, stashnet_frames.Unreadable)
        self.failed.append((item, src, str(e)[:200], lasting))
        core.log("w", f"search index: {item}: {e}")
        if lasting and replacing:
            self.gone.append(item)
        self.in_a_row = 0 if lasting else self.in_a_row + 1
        if self.in_a_row >= core.SEARCH_FAILS_IN_A_ROW:  # the ML server or Stash is down: don't read on
            self.stopped = f"{self.in_a_row} items in a row failed, the last with: {str(e)[:200]}"

    def name_slow(self):
        """Logs each item that has been read for SEARCH_SLOW_SECONDS, once."""
        for n, at in self.started.copy().items():  # a copy: workers add to `started` meanwhile
            entry = self.todo.get(n)
            if entry and n not in self.named and time.time() - at >= core.SEARCH_SLOW_SECONDS:
                self.named.add(n)
                core.log("w", f"search index: {entry[0]} has been read for {(time.time() - at) / 60:.0f} minutes")

    def save_now_and_then(self):
        # a long first update keeps what it has if it is stopped: on a CPU 500 scenes take hours
        if len(self.batch) >= 500 or (self.batch and time.time() - self.saved >= core.SAVE_SECONDS):
            self.save()

    def save(self):
        self.index.update(self.batch, drop=self.gone)
        if self.on_save:
            self.on_save()
        self.batch, self.gone, self.saved = [], [], time.time()
