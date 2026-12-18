"""Text reading: reading the text in scenes and images (the update_text task), and what it names (the studio and text
modes).
"""

import contextlib
import os
import tempfile
import time

import filelock
import people
import search
import stashnet_text as text
import textdb

import stashnet_core as core
import stashnet_performers
import stashnet_studios
import stashnet_frames
import stashnet_gallery
import stashnet_ml
import stashnet_sources
import stashnet_indexing


def build_text(conn, auto=False):
    """Task "Read text": reads the text in new and changed scenes and images (read_text). It needs Text reading on,
    not Visual search; the text still goes in <data>/search (created if there's no search index). One at a time. Run
    by auto-update, it reads only what Stash changed since the last listing (update_mode)."""
    core.lower_priority()
    if not core.READ_TEXT:
        core.log("i", "Text reading is off (Tools → StashNet): nothing to read")
        return {"off": True}
    folder = os.path.join(core.data_dir(conn), "search")
    with text_lock(folder):
        stamp = f"{text.RULES}|{core.READ_TEXT}|{core.TEXT_MAX_MINUTES}"
        mode, since = stashnet_indexing.update_mode(conn, core.TEXT_TASK, auto, stamp)
        started = time.time()
        deleted = stashnet_indexing.deletions_since(conn, since) if mode == "delta" else []
        out = read_text(core.Stash(conn), folder, on_save=lambda: core.beat(conn), mode=mode, since=since, deleted=deleted)
        stashnet_indexing.listing_done(conn, core.TEXT_TASK, mode, started, stamp)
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
        retry = people.read_json(os.path.join(folder, core.TEXT_RETRY_FILE), {})
        groups = stashnet_indexing.listing_groups(stash, core.TEXT_TYPES, stash.text_source_pages, mode, since, retry)
        progress = stashnet_indexing.Progress("text", sum(total for _, total, _ in groups))
        reader.run(groups, progress)
        gone = store.drop_unseen(reader.run_id) if mode == "full" and not reader.stopped else 0
        unreadable, retry = reader.finish(set(deleted))
        if reader.stopped:
            raise RuntimeError(f"Read text stopped: {reader.stopped}. What it read is kept; check that the ML server "
                               "and Stash are up, then run it again")
        core.log("i", f"text: read {reader.done} items in {time.time() - started:.0f} s, {gone + len(deleted)} gone; "
                 f"{retry} failed and will be retried next time, {unreadable} unreadable until they change")
        return {"read": len(store), "new": reader.done, "failed": retry, "unreadable": unreadable}


class TextReader:
    """read_text's work: which items of each page to read, reading them several at once, and saving what was read."""

    def __init__(self, stash, store, folder, on_save, full):
        self.stash, self.store, self.folder, self.on_save, self.full = stash, store, folder, on_save, full
        self.run_id = time.time_ns()
        self.lasting = people.read_json(os.path.join(folder, core.TEXT_FAILED_FILE), {})
        self.waiting, self.failed, self.read_codes, self.pending = {}, {}, set(), {}
        self.batch, self.saved, self.done, self.in_a_row, self.stopped, self.checked = [], time.time(), 0, 0, None, False

    def page(self, sources):
        """The codes and sources of a page ([(code, source)]) to read."""
        stored = self.store.src_of(code for code, _ in sources)
        sources = core.text_to_read(sources, stored)
        if self.full:
            self.store.mark_seen((code for code, _ in sources), self.run_id)
        todo = []
        for code, source in sources:
            if stored.get(code) == source[0]:
                continue
            entry = self.lasting.get(code)
            if entry and entry.get("src") == source[0] and entry.get("version") == core.VERSION:
                self.waiting[code] = entry
                continue
            todo.append((code, source))
        return todo

    def run(self, groups, progress):
        with core.ThreadPoolExecutor(core.WORKERS) as pool:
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
        if not stashnet_ml.ml_reachable():
            raise RuntimeError(f"The ML server (Immich ML or stashnet-ml) isn't reachable at {core.ML_URL}")
        try:
            stashnet_ml.ml_text(stashnet_ml.blank_picture())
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
            while len(self.pending) >= core.WORKERS * 4 and not self.stopped:
                self.wait()

    def wait(self):
        finished, _ = core.wait(self.pending, timeout=60, return_when=core.FIRST_COMPLETED)
        for future in sorted(finished, key=lambda f: self.pending[f][0]):
            code, src = self.pending.pop(future)
            self.read_codes.add(code)
            try:
                self.batch.append((code, {"src": src, **future.result()}))
                self.done, self.in_a_row = self.done + 1, 0
            except Exception as e:
                self.failed[code] = text_failure(code, src, e)
                self.in_a_row = 0 if self.failed[code]["lasting"] else self.in_a_row + 1
                if self.in_a_row >= core.SEARCH_FAILS_IN_A_ROW:
                    self.stopped = f"{self.in_a_row} items in a row failed, the last with: {str(e)[:200]}"
        if len(self.batch) >= 500 or (self.batch and time.time() - self.saved >= core.SAVE_SECONDS):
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
        stashnet_sources.write_json_file(os.path.join(self.folder, core.TEXT_FAILED_FILE), unreadable)
        core.write_errors(os.path.join(self.folder, core.TEXT_RETRY_FILE), retry)
        return len(unreadable), len(retry)


def text_failure(code, src, e):
    """read_texts' record of an item it couldn't read; lasting: the item itself can't be read (not worth retrying)."""
    core.log("w", f"text: {code}: {e}")
    return {"src": src, "version": core.VERSION, "error": str(e)[:200], "lasting": isinstance(e, stashnet_frames.Unreadable)}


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
            raise stashnet_frames.Unreadable(f"Stash has no {kind}")
        if kind == "thumbnail":
            with stashnet_ml.ML_SEARCH_SLOTS:
                return {"text": stashnet_ml.ml_text(data), "frames": "image"}
        f = tempfile.NamedTemporaryFile(suffix=".mp4", delete=False)
        try:
            with f:
                f.write(data)
            return read_item_text((None, f.name, stashnet_frames.video_length(f.name)))
        finally:
            os.unlink(f.name)
    if not duration:
        picture = stashnet_frames.extract_frame(path, None)
        with stashnet_ml.ML_SEARCH_SLOTS:
            return {"text": stashnet_ml.ml_text(picture), "frames": "image"}
    frames = stashnet_frames.text_frames(path, duration)
    with stashnet_ml.ML_SEARCH_SLOTS:
        return {"text": stashnet_ml.ml_text(stashnet_frames.mean_png(frames)), "frames": "mean"}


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
    root = core.data_dir(conn)
    with core.read_text_file(os.path.join(root, "search")) if core.READ_TEXT else contextlib.nullcontext({}) as read:
        return studio_read(conn, args, (item, which, types, offset, limit), root, read)


def studio_read(conn, args, asked, root, read):
    """studio() with the text read so far (`read`) open."""
    item, which, types, offset, limit = asked
    index = search.Index(core.np, root, core.CLIP_MODEL) if core.search_feature(root) is not False else None
    indexed = {"%s:%s" % search.item_of(c) for c in index.codes()} if index is not None and len(index) else set()
    code = f"{item['type']}:{item['id']}" if item else None
    problem = studio_problem(conn, read, index, indexed, code)
    if problem:
        return {"problem": problem, "read": len(read), "items": [], "total": 0}
    universe = [code] if code else sorted(
        (c for c in indexed | set(read) if c.split(":")[0] in types),
        key=code_order)
    stash = core.Stash(conn)
    studios = {str(s["id"]): s for s in stash.studios()}
    hosts = text.host_set(args.get("hosts"))
    known = stashnet_studios.known(studios, hosts, root)
    keys, host_ids = known.keys, known.host_ids
    sizes = {sid: (s.get("scene_count") or 0) + (s.get("image_count") or 0) for sid, s in studios.items()}
    stored = stash.item_studios([code] if code else None)  # one item: its own, and its look's neighbours later
    found = {c: text.watermarks(read_words(read, c), keys, sizes) for c in universe}
    listed, new_keys = known.listed, known.new_keys
    new = {}
    handle_hosts = text.handle_hosts(hosts)
    for c in universe:
        new[c], found[c] = text.listed_watermark(read_words(read, c), new_keys, found[c], handle_hosts)
    chosen = [code] if code else studio_chosen(which, found, new, stored, studios, host_ids)
    report = StudioReport(stash, studios, host_ids, stored, read, found)
    report.new, report.listed = new, listed
    report.cam = {c for c in chosen if text.is_cam(read_words(read, c))}
    report.platforms = text.platform_ids(studios.values())
    studios_of = stash.item_studios if code else lambda codes: stored
    report.seen = item_looks(index, chosen, studios_of, host_ids, (report.cam, report.platforms)) if indexed else {}
    report.read_handles(chosen, handle_hosts, root)
    out = [entry for entry in map(report.entry, chosen)
           if entry["guess"] is not None or entry["new_studio"] or code or which != "missing"]
    out.sort(key=guess_order)
    return {"problem": None, "read": len(read), "items": page(out, offset, limit), "total": len(out)}


def studio_problem(conn, read, index, indexed, code):
    """Why studio() can't answer, or None: nothing read and no look (Visual search off or its index empty), or the
    item asked about is in neither."""
    if index is None and not read:
        return "nothing_read" if core.READ_TEXT else "ocr_off"
    if index is not None and not len(index) and not read:
        return "index_empty"
    if code and code not in indexed and code not in read:
        return "not_indexed" if index is not None else unread_problem(core.Stash(conn), code)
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
    item = core.parse_item(args.get("item")) if args.get("item") is not None else None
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
        words = read_words(self.read, c)
        sites = [(studio_name(sid, studios), text.studio_site((studios.get(sid) or {}).get("urls"), key, words))
                 for sid, key in found]
        if new:
            sites.append((self.listed[new[0]]["name"], text.studio_site(
                [f"https://{site}" for site in self.listed[new[0]].get("sites") or []], new[1], words)))
        return {"type": kind, "id": item_id,
                "studio": studio_entry(self.stored.get(c), studios, self.host_ids),
                "guess": guess and {**guess, "name": studio_name(guess["id"], studios)},
                "watermark": [{"id": sid, "name": studio_name(sid, studios), "key": key} for sid, key in found],
                "look": seen and {"id": seen[0], "name": studio_name(seen[0], studios), "share": seen[1]},
                "new_studio": new and self.new_entry(*new),
                "handles": self.handles.get(c, []),
                "links": text.links(self.handles.get(c, []), read_words(self.read, c), sites),
                "text": text.longest_first(read_words(self.read, c))}


TEXT_NAMES = ("studio", "performer")


def unread_problem(stash, code):
    """Why an item has no text: "too_long" when it's longer than Longest scene or clip (Read text leaves it out),
    else "not_read". Asks Stash for that one item's length, only with a limit set."""
    if core.TEXT_MAX_MINUTES:
        kind, item_id = code.split(":", 1)
        try:
            if (stash.duration(kind, item_id) or 0) > core.TEXT_MAX_MINUTES * 60:
                return "too_long"
        except Exception as e:
            core.log("w", f"couldn't read the length of {code}: {e}")
    return "not_read"


def text_mode(conn, args):
    """{item?, query?, names?, types?, hosts?, limit?, offset?} -> {problem, read, items: [{type, id, text, found,
    cam, handles, links}], total}:
    the text read in scenes and images (Text reading), one item's, those whose text contains `query`
    (case, spaces and punctuation ignored), and with `names` the studios and performers each names. One `item` also
    carries studio()'s answer for it (studio, guess, watermark, look, new_studio, and its links), so its handles,
    performers and studio come from one call. Only the stored text is used, so it answers in about a second for a
    whole library."""
    item, query = item_arg(args, "text"), query_arg(args)
    names = list_arg(args, "names", TEXT_NAMES, [], "names takes studio and performer")
    types = list_arg(args, "types", STUDIO_TYPES, STUDIO_TYPES, "text's types are scene and image")
    offset, limit = page_arg(args)
    if not core.READ_TEXT:
        return {"problem": "ocr_off", "read": 0, "items": [], "total": 0}
    root = core.data_dir(conn)
    with core.read_text_file(os.path.join(root, "search")) as read:
        return text_read(conn, args, (item, query, names, types, offset, limit), read, root)


def unmatched_mode(conn, args):
    """{types?, hosts?, min_items?, limit?, offset?} -> {problem, read, items: [{text, key, count, spellings,
    examples, new_studio}], total}: the short lines of text (a watermark's) read in `min_items` (default 5) or more scenes and
    images that name none of Stash's studios or performers, nor a host or cam site (text.unmatched), most items first.
    The same text read a little differently is one entry: its other spellings in `spellings`, as written.
    A studio or alias made in Stash names them all from then on; new_studio is the listed studio (studio()'s
    new_studio) one names, to add from its stash-box. Only the stored text is used."""
    types = list_arg(args, "types", STUDIO_TYPES, STUDIO_TYPES, "unmatched's types are scene and image")
    min_items = int(args["min_items"]) if args.get("min_items") is not None else 5
    if min_items < 1:
        raise ValueError(f"min_items is 1 or more, not {min_items}")
    offset, limit = page_arg(args)
    if not core.READ_TEXT:
        return {"problem": "ocr_off", "read": 0, "items": [], "total": 0}
    with core.read_text_file(os.path.join(core.data_dir(conn), "search")) as read:
        if not read:
            return {"problem": "nothing_read", "read": 0, "items": [], "total": 0}
        items = {c: read_words(read, c) for c in read if c.split(":")[0] in types}
        count = len(read)
    stash = core.Stash(conn)
    studios = {str(s["id"]): s for s in stash.studios()}
    hosts = text.host_set(args.get("hosts"))
    known = stashnet_studios.known(studios, hosts, core.data_dir(conn))
    studio_keys, new_keys = known.keys, known.new_keys
    everyone = stashnet_performers.everyone(stash, core.data_dir(conn))
    stashnet_performers.keep(everyone, core.data_dir(conn))
    performers = everyone.handles
    report = StudioReport(stash, studios, set(), {}, {}, {})
    report.listed = known.listed
    out = []
    for key, written, codes, others in text.unmatched(items, studio_keys, performers, text.handle_hosts(hosts), min_items):
        new = text.names_in([written, *others], new_keys)
        out.append({"text": written, "key": key, "count": len(codes), "spellings": others,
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
        return {"problem": unread_problem(core.Stash(conn), code), "read": len(read), "items": [], "total": 0}
    codes = [code] if code else text_codes(read, types, query)
    stash = core.Stash(conn)
    hosts = text.host_set(args.get("hosts"))
    handles = {c: text.handles(read[c].get("text"), text.handle_hosts(hosts)) for c in codes}
    everyone = stashnet_performers.everyone(stash, root) if "performer" in names else None
    handles, people_found = handle_entries(stash, root, handles, everyone)
    performer_names = {str(p["id"]): p["name"] for p in people_found}
    finders = name_finders(stash, root, names, hosts, everyone, performer_names)
    if everyone is not None:
        stashnet_performers.keep(everyone, root)
    out = []
    for c in codes:
        texts = read[c].get("text") or []
        found = names_found(texts, finders)
        if names and not code and not query and not found:
            continue  # asked only for names: the items that name something
        kind, item_id = c.split(":", 1)
        sites = [(f["name"], text.studio_site(finders["studio"][3].get(f["id"]), f["key"], texts))
                 for f in found if f["kind"] == "studio"]
        out.append({"type": kind, "id": item_id, "text": text.longest_first(texts), "found": found, "cam": text.is_cam(texts),
                    "handles": handles[c], "links": text.links(handles[c], texts, sites)})
    if code and out:
        with_studio(out[0], studio_read(conn, args, (item, "all", STUDIO_TYPES, 0, None), root, read))
    return {"problem": None, "read": len(read), "items": page(out, offset, limit), "total": len(out)}


STUDIO_KEYS = ("studio", "guess", "watermark", "look", "new_studio")


def with_studio(entry, answer):
    """Adds studio()'s answer for the same item to a text() entry: its studio keys (None when studio() has a
    problem), and its links that the entry doesn't have yet."""
    found = (answer.get("items") or [None])[0] if not answer.get("problem") else None
    for key in STUDIO_KEYS:
        entry[key] = found.get(key) if found else None
    have = {link["url"] for link in entry["links"]}
    entry["links"] += [link for link in (found or {}).get("links") or [] if link["url"] not in have]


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


def name_finders(stash, root, names, hosts, everyone, performer_names):
    """{kind: (keys, sizes, {id: name}, {id: urls})} to find studios and performers named in text, for the kinds in
    `names` (urls: a studio's own, for its link)."""
    finders = {}
    if "studio" in names:
        studios = {str(s["id"]): s for s in stash.studios()}
        keys = stashnet_studios.known(studios, hosts, root).keys
        sizes = {sid: (s.get("scene_count") or 0) + (s.get("image_count") or 0) for sid, s in studios.items()}
        finders["studio"] = (keys, sizes, {sid: s["name"] for sid, s in studios.items()},
                             {sid: s.get("urls") for sid, s in studios.items()})
    if "performer" in names:
        finders["performer"] = (everyone.keys(hosts), {}, performer_names, {})
    return finders


def names_found(texts, finders):
    """[{kind, id, name, key}] of what `finders` find in `texts`."""
    return [{"kind": kind, "id": found_id, "name": label.get(found_id, ""), "key": key}
            for kind, (keys, sizes, label, _) in finders.items()
            for found_id, key in text.names_in(texts, keys, sizes)]


def item_looks(index, codes, studios_of, host_ids, cam=None, k=text.NEIGHBOURS, chunk=512):
    """{item code: (studio id, share)} of the look of each item in `codes`: the studios of the k items of its type
    whose average picture is most like its own (the item itself left out). `studios_of(codes)` gives {code: studio id
    or None} of the neighbours, asked once per type. `cam` is (the codes of cam recordings, the cam sites' studio
    ids): for those items a cam site among the neighbours wins (text.look's prefer)."""
    cam_codes, platforms = cam or ((), ())
    looks = {}
    for kind in STUDIO_TYPES:
        wanted = [c for c in codes if c.startswith(f"{kind}:")]
        if not wanted:
            continue
        found, vectors = index.item_vectors(kind)
        position = {f"{t}:{i}": n for n, (t, i) in enumerate(found)}
        rows = [position[c] for c in wanted if c in position]
        nearest = nearest_rows(vectors, rows, min(k, len(found) - 1), chunk)
        name = lambda n: f"{found[n][0]}:{found[n][1]}"  # noqa: E731
        labels = studios_of({name(n) for _, near in nearest for n in near}) if nearest else {}
        guesses = ((name(row), [labels.get(name(n)) for n in near]) for row, near in nearest)
        guesses = ((code, text.look(near, host_ids, platforms if code in cam_codes else ())) for code, near in guesses)
        looks.update((code, guess) for code, guess in guesses if guess)
    return looks


def nearest_rows(vectors, rows, keep, chunk):
    """[(row, [the `keep` rows of `vectors` most like it, itself left out])] for each of `rows`, `chunk` at a time."""
    nearest = []
    if keep <= 0:
        return nearest
    for start in range(0, len(rows), chunk):
        part = rows[start:start + chunk]
        scores = vectors[part] @ vectors.T
        scores[core.np.arange(len(part)), part] = -core.np.inf
        nearest += zip(part, core.np.argpartition(-scores, keep - 1, axis=1)[:, :keep].tolist())
    return nearest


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


def handle_entries(stash, root, handles, everyone=None):
    """({code: [{host, handle, url, performer, new_performer}]}, Stash's performers (url: text.profile_url) (everyone's,
    or read when a handle needs them)): each handle with the performer whose name, alias or link it is, or one OCR
    error from it for 8 or more letters (text.find_handle). Else, when the handle looks like one
    (text.index_key), the person of the performer indexes with that name or alias: the Stash performer they were
    joined to, or `new_performer` (name, disambiguation, image_url, stash_ids) when Stash hasn't got them yet.
    `everyone` is stashnet_performers.everyone(), when the caller has it."""
    people_found, by_handle = handle_performers(stash, root, handles, everyone)
    names = {str(p["id"]): p["name"] for p in people_found}
    asked = {text.index_key(h["handle"]) for hs in handles.values() for h in hs
             if text.find_handle(text.normalise(h["handle"]), by_handle) is None} - {None}
    by_index = stashnet_gallery.names(root) if asked else {}
    out = {c: [handle_entry(h, by_handle, by_index, names) for h in found] for c, found in handles.items()}
    return out, people_found


def handle_performers(stash, root, handles, everyone):
    """(Stash's performers to compare `handles` with, their text.HandleTable): only the ones a handle is in when
    there are few handles and each is written as Stash has it, else everyone (`everyone`, or read and kept)."""
    people_found = []
    written = {h["handle"] for hs in handles.values() for h in hs}
    if written and everyone is None and len(written) <= FEW_HANDLES:
        # only the performers a handle is in: a few tens of ms, against every performer's links (~0.3 s for 1,400)
        people_found = stash.performers_with(sorted(written))
        by_handle = text.performer_handles(people_found)
        if any(text.normalise(w) not in by_handle for w in written):
            people_found = []  # one isn't written as Stash has it: compare with everyone (one OCR error off too)
    if written and not people_found and everyone is None:
        everyone = stashnet_performers.everyone(stash, root)
        stashnet_performers.keep(everyone, root)
    if everyone is not None:
        return everyone.performers, everyone.handles
    return people_found, text.HandleTable(text.performer_handles(people_found))


def handle_entry(h, by_handle, by_index, names):
    """One handle of handle_entries with its performer, or the indexed person when Stash hasn't got them."""
    pid, person = text.find_handle(text.normalise(h["handle"]), by_handle), None
    key = text.index_key(h["handle"])
    if pid is None and key and by_index:
        person = text.find_handle(key, by_index)
        pid = person and person.get("local_id")
    return {**h, "url": text.profile_url(h["host"], h["handle"]), "performer": performer_entry(pid, names),
            "new_performer": None if pid or not person else new_performer(person)}


def new_performer(person):
    """A performer index person Stash hasn't got, as handle_entries answers it."""
    return {"name": person["name"], "disambiguation": person.get("disambiguation") or "",
            "image_url": person.get("image_url"),
            "stash_ids": [{"endpoint": person["endpoints"][site], "stash_id": sid}
                          for site, sid in sorted((person.get("ids") or {}).items())
                          if (person.get("endpoints") or {}).get(site)]}
