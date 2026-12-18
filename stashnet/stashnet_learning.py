"""Learning the performer gallery: faces read from profile pictures, the faces/ drop folder and the scenes and
images each performer is tagged in, kept when they match that performer (the update_faces task, "Update performer
gallery").
"""

import contextlib
import json
import os
import tempfile
import time

import people

import stashnet_core as core
import stashnet_frames
import stashnet_ml
import stashnet_gallery
import stashnet_body
import stashnet_sources
import stashnet_indexing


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


def upscale_small(image_bytes):
    """Small pictures (thumbnails) enlarged so the detector finds their faces; others unchanged."""
    side = PROFILE_UPSCALE_BELOW
    cmd = ["ffmpeg", "-v", "error", "-i", "-", *stashnet_frames.ONE_FRAME,
           "-vf", f"scale='if(lt(max(iw,ih),{side}),iw*{side * 2}/max(iw,ih),iw)':-2:flags=lanczos",
           "-f", "image2pipe", *stashnet_frames.MJPEG, "-q:v", "2", "-"]
    out = core.run(cmd, input=image_bytes, capture_output=True, timeout=60)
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


def items_to_pick(conn, stash, gallery, how, changed):
    """(how they're listed, the scenes and images to pick faces from): what Stash changed since the last listing
    (delta_tagged_items), or None for all of them. `how`: (mode, auto, stamp)."""
    mode, auto, stamp = how
    listing, since = stashnet_indexing.update_mode(conn, core.FACE_TASK, auto, stamp)
    items = None if listing == "full" else core.delta_tagged_items(
        stash, mode != "all", since, changed, people.read_json(os.path.join(gallery.root, "gallery", core.RETRY_FILE), {}))
    core.log("i", f"performer gallery: {'picking from every scene and image' if items is None else 'picking from what changed'}")
    return listing, items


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
    learned, all_mined, revived = stashnet_gallery.revive(list(gallery.embeddings()), gallery.mined, performers)
    mined = {pid: keys for pid, keys in all_mined.items() if pid in names and (pid not in changed or pid in revived)}
    kept_rows = [(row, emb) for row, emb in learned if row.get("source") == "mined" and row["id"] in mined]
    dormant = [(row, emb) for row, emb in learned if stashnet_gallery.is_dormant(row["id"])]
    for row, _ in kept_rows:
        row["name"] = names[row["id"]]
    errors, stamp, started = {}, face_stamp(mode), time.time()
    listing, items = items_to_pick(conn, stash, gallery, (mode, auto, stamp), changed)
    reading = Reading(gallery.dir, "" if mode == "all" else core.PREVIEW_MARK)
    new_rows, mine_failed = (mine(stash, profile_rows, kept_rows, mined, names, errors, mode, reading, items)
                             if core.LEARN_FROM_SCENES else ([], 0))
    core.write_errors(os.path.join(gallery.root, "gallery", core.RETRY_FILE), errors)
    rows = profile_rows + kept_rows + new_rows + dormant
    gallery.save(rows, {**mined, **{pid: keys for pid, keys in all_mined.items() if stashnet_gallery.is_dormant(pid)}})
    reading.remove()  # the gallery has it all now
    built = stashnet_gallery.build_index(gallery, performers, reuse=True)
    core.log("i", f"people database: {built['people']} people ({built['local']} of them yours)")
    if core.search_feature(gallery.root):  # its model describes the pictures
        try:
            stashnet_body.refresh(stash, gallery.root, performers, gallery)
        except Exception as e:  # lookalikes do without it: the faces learned stand
            core.log("w", f"body: not updated: {e}")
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
    rows, mined, _ = stashnet_gallery.revive([(row, next(faces) if row["face"] else None) for row in gallery.rows],
                                             gallery.mined, performers)
    gallery.save(rows, mined)
    built = stashnet_gallery.build_index(gallery, performers, reuse=True)
    core.log("i", f"people database: {built['people']} people ({built['local']} of them yours); "
             "faces aren't learned from your library (Performers: performer indexes only, or not chosen yet)")
    learned = [row for row in gallery.rows if row["face"]]
    return {"performers": len({row["id"] for row in learned}), "learned": len(learned), "new": 0, "failed": 0}
