"""Back up and restore: StashNet's data in one zip, and a restore into another Stash that re-keys every store from the
old Stash's ids to the new one's, so the updates after it read only what is new.

A backup, stashnet-backup-<version>-<time>.zip:

  backup.json     what it is: StashNet's version and models, when it was made, the settings (not this machine's), how
                  many of each kind of item the library had, and what each store holds
  library.jsonl   one line per item of the old Stash: a scene's or image's files with their fingerprints, a marker's
                  scene, span and tag, a performer's Stash IDs, name and a hash of their picture
  stashnet/...    the data folder's stores, laid out as on disk: search index and text, performer gallery, taste,
                  drop folder, and the list of performer indexes added (they are downloaded again)

The restore lists this Stash's library the same way, matches the two (match()), rewrites the stores in a staging
folder and swaps it in: a restore that stops before the swap leaves the data as it was. What the new Stash doesn't
have is dropped from the search index and the text; faces and likes are kept (stashnet_gallery dormant ids,
search.gone_item).
"""

import collections
import contextlib
import hashlib
import json
import os
import shutil
import sqlite3
import tempfile
import time
import zipfile

import search
import textdb

import stashnet_core as core
import stashnet_taste
import stashnet_gallery
import stashnet_duplicates
import stashnet_reading

# the backup file
FORMAT = 1
PREFIX = "stashnet-backup-"
SUMMARY, LIBRARY, DATA = "backup.json", "library.jsonl", "stashnet/"  # DATA: the data folder's files in the zip
REPORT = "restore.json"  # in the data folder: the last restore's report, for the page
# what of the data folder a backup holds
STORES = ("search", "gallery", "taste", "faces", "same_type")  # same_type: the user's says on pairs of performers
EXTERNAL = "external"
INDEX_LISTS = ("databases.json", "indexes.json", "indexed.json")  # in EXTERNAL: the performer indexes added
# left out: worked out again (lookalikes, duplicates), tried again (retry, failed), copied apart (text.db), locks
LEFT_OUT = {"lookalikes", "duplicates.json", "retry.json", "failed.json", "text-retry.json", "text-failed.json",
            "update.lock", "text.lock", textdb.DB, textdb.DB + "-wal", textdb.DB + "-shm"}
MACHINE_SETTINGS = ("mlUrl", "workers")  # belong to the machine, so a restore keeps this Stash's

# listing the library
FINGERPRINTS = ("oshash", "md5")  # never phash: different files can share one
FILE_FIELDS = "path size mod_time fingerprints { type value }"
LIBRARY_FIELDS = {"scene": f"files {{ {FILE_FIELDS} }}",
                  "image": f"visual_files {{ ... on ImageFile {{ {FILE_FIELDS} }} ... on VideoFile {{ {FILE_FIELDS} }} }}",
                  "marker": "seconds end_seconds scene { id } primary_tag { name }"}

# restoring
MARKER_SLACK = 0.05  # seconds a marker's start and end may differ by
MATCHED_ENOUGH = 0.5  # fewer of the backup's scenes and images matched: the page says to scan, then restore again
SWAP_TRIES = 10  # seconds a restore waits for other StashNet calls to let go of the data folder (Windows)


# --- shared ------------------------------------------------------------------------------------------------------

def folder_of(stash, conn):
    """Where backups go: Stash's backup folder, else <stash config>/stashnet-backups."""
    with contextlib.suppress(Exception):
        path = stash.query("{ configuration { general { backupDirectoryPath } } }")["configuration"]["general"]["backupDirectoryPath"]
        if path:
            return path
    return os.path.join(conn.get("Dir") or ".", "stashnet-backups")


def plugin_settings(stash):
    return (stash.query(f'{{ configuration {{ plugins(include: ["{core.PLUGIN_ID}"]) }} }}')["configuration"]["plugins"]
            or {}).get(core.PLUGIN_ID) or {}


def refuse_while_updating(conn, doing):
    if any(status == "RUNNING" and core.is_ours(description) for description, status in core.stash_jobs(conn) or []):
        raise RuntimeError(f"a StashNet update is running: {doing} once it has ended")


def kind_of(entry):
    """"scene", "image", "marker" or "performer": what a library entry is."""
    return entry["key"].split(":", 1)[0]


# --- the library: what each item is, in a way another Stash can recognise ----------------------------------------

def file_entry(f):
    return {"file": f"{f['path']}#{f.get('size')}#{f.get('mod_time')}",
            "fp": {p["type"]: p["value"] for p in f.get("fingerprints") or [] if p["type"] in FINGERPRINTS}}


def picture_hash(stash, performer):
    path = performer.get("image_path") or ""
    if not path or "default=true" in path:
        return None
    try:
        return hashlib.sha256(stash.get(path)).hexdigest()
    except Exception:
        return None


def library(stash):
    """One entry per scene, image, marker and performer of `stash` (see the module's docstring)."""
    for kind in ("scene", "image"):
        for rows in core.prefetched(stash.pages(kind, LIBRARY_FIELDS[kind])):
            yield from (media_entry(kind, row) for row in rows)
    for rows in core.prefetched(stash.pages("marker", LIBRARY_FIELDS["marker"])):
        yield from (marker_entry(m) for m in rows)
    for p in stash.performers():
        yield {"key": f"performer:{p['id']}", "id": p["id"], "name": p["name"],
               "disambiguation": p.get("disambiguation") or "", "stash_ids": p.get("stash_ids") or [],
               "image_path": p.get("image_path"), "picture": picture_hash(stash, p)}


def media_entry(kind, row):
    files = row.get("files") or row.get("visual_files") or []
    return {"key": f"{kind}:{row['id']}", "files": [file_entry(f) for f in files if f and f.get("path")]}


def marker_entry(m):
    return {"key": f"marker:{m['id']}", "scene": f"scene:{(m.get('scene') or {}).get('id')}",
            "seconds": float(m.get("seconds") or 0), "end": m.get("end_seconds"),
            "tag": (m.get("primary_tag") or {}).get("name")}


# --- backing up ---------------------------------------------------------------------------------------------------

def data_files(root):
    """(path in the data folder, file) of what a backup holds: the stores without LEFT_OUT, and the index lists."""
    for store in STORES:
        for folder, dirs, names in os.walk(os.path.join(root, store)):
            dirs[:] = [d for d in dirs if d not in LEFT_OUT]
            for name in names:
                if name in LEFT_OUT or ".bak" in name or name.endswith((core.PART, ".lock", ".part.npz")):
                    continue
                path = os.path.join(folder, name)
                yield os.path.relpath(path, root).replace(os.sep, "/"), path
    for name in INDEX_LISTS:
        path = os.path.join(root, EXTERNAL, name)
        if os.path.exists(path):
            yield f"{EXTERNAL}/{name}", path


def list_library(stash, path):
    """Writes the library to `path`, one entry a line; returns how many of each kind."""
    counts = collections.Counter()
    with open(path, "w", encoding="utf-8") as f:
        for n, entry in enumerate(library(stash)):
            counts[kind_of(entry)] += 1
            f.write(json.dumps(entry) + "\n")
            if n % 2000 == 0:
                core.log("p", 0.4 * min(n / max(sum(counts.values()), 1), 1))
    return dict(counts)


def copy_text_db(root, folder):
    """A consistent copy of the text store in `folder` (SQLite's backup), or None without one."""
    db = os.path.join(root, "search", textdb.DB)
    if not os.path.exists(db):
        return None
    copy = os.path.join(folder, textdb.DB)
    with contextlib.closing(sqlite3.connect(db)) as src, contextlib.closing(sqlite3.connect(copy)) as dst:
        src.backup(dst)
    return copy


def summary(stash, counts, files):
    """backup.json: what the backup is, for restoring it and for anyone opening the zip."""
    contents = collections.defaultdict(lambda: {"files": 0, "bytes": 0})
    for arcname, path in files:
        store = contents[arcname.split("/", 1)[0]]
        store["files"] += 1
        store["bytes"] += os.path.getsize(path)
    now = time.time()
    return {"format": FORMAT, "version": core.VERSION, "created": now,
            "created_at": time.strftime("%Y-%m-%d %H:%M:%S %z", time.localtime(now)),
            "search_format": search.FORMAT, "clip_model": core.CLIP_MODEL, "face_model": core.MODEL, "rules": core.RULES,
            "settings": {k: v for k, v in plugin_settings(stash).items() if k not in MACHINE_SETTINGS},
            "counts": counts, "contents": dict(sorted(contents.items()))}


def backup(conn):
    """Task "Back up StashNet": writes stashnet-backup-<version>-<time>.zip into the backup folder (folder_of)."""
    refuse_while_updating(conn, "back up")
    stash, root = core.Stash(conn), core.data_dir(conn)
    folder = folder_of(stash, conn)
    os.makedirs(folder, exist_ok=True)
    name = f"{PREFIX}{core.VERSION}-{time.strftime('%Y%m%d-%H%M%S')}.zip"
    path = os.path.join(folder, name)
    with tempfile.TemporaryDirectory() as tmp, \
            search.update_lock(root), stashnet_reading.text_lock(os.path.join(root, "search")):
        counts = list_library(stash, os.path.join(tmp, LIBRARY))
        files = list(data_files(root))
        text_db = copy_text_db(root, tmp)
        if text_db:
            files.append((f"search/{textdb.DB}", text_db))
        with zipfile.ZipFile(path + core.PART, "w", zipfile.ZIP_DEFLATED, allowZip64=True) as z:
            z.writestr(SUMMARY, json.dumps(summary(stash, counts, files), indent=2))
            z.write(os.path.join(tmp, LIBRARY), LIBRARY)
            for arcname, file in files:
                z.write(file, DATA + arcname)
    os.replace(path + core.PART, path)
    core.log("i", f"StashNet backed up to {path} ({os.path.getsize(path) / 1e6:.0f} MB)")
    return {"backup": name, "folder": folder, "size": os.path.getsize(path), "counts": counts}


def backups(conn):
    """The backups in the backup folder, newest first: [{backup, size, created, version, counts}], and the last
    restore's report."""
    stash = core.Stash(conn)
    folder = folder_of(stash, conn)
    found = []
    with contextlib.suppress(OSError):
        for name in os.listdir(folder):
            if name.startswith(PREFIX) and name.endswith(".zip"):
                with contextlib.suppress(OSError, ValueError, KeyError, zipfile.BadZipFile):
                    with zipfile.ZipFile(os.path.join(folder, name)) as z:
                        about = json.loads(z.read(SUMMARY))
                    found.append({"backup": name, "size": os.path.getsize(os.path.join(folder, name)),
                                  "created": about.get("created"), "version": about.get("version"),
                                  "counts": about.get("counts") or {}})
    found.sort(key=lambda b: -(b["created"] or 0))
    report = None
    with contextlib.suppress(OSError, ValueError), open(os.path.join(core.data_dir(conn), REPORT)) as f:
        report = json.load(f)
    return {"folder": folder, "backups": found, "restored": report}


# --- matching the backup's library to this Stash's ----------------------------------------------------------------

def match_media(old, new):
    """({old item: new item}, {old file: new file}) of scenes and images: a match on any fingerprint of any of its
    files, the new one's primary file first; a new item is taken once (copies: the first)."""
    by_fingerprint = fingerprint_index(new)
    items, files, taken = {}, {}, set()
    for entry in old:
        if "files" not in entry:
            continue
        kind = kind_of(entry)
        hits = lambda f: sorted(hit for fp in f["fp"].items() for hit in by_fingerprint[(kind, *fp)])
        found = next((key for f in entry["files"] for _, key, _ in hits(f) if key not in taken), None)
        if not found:
            continue
        items[entry["key"]] = found
        taken.add(found)
        files.update(same_files(entry["files"], hits, found))
    return items, files


def fingerprint_index(entries):
    """{(kind, fingerprint type, value): [(file's place in its item, item, file)]} of `entries`."""
    by_fingerprint = collections.defaultdict(list)
    for entry in entries:
        for n, f in enumerate(entry.get("files") or []):
            for fp in f["fp"].items():
                by_fingerprint[(kind_of(entry), *fp)].append((n, entry["key"], f["file"]))
    return by_fingerprint


def same_files(old_files, hits, found):
    """{old file: new file} for the files of an item matched to the new item `found`."""
    pairs = ((f["file"], next((new_file for _, key, new_file in hits(f) if key == found), None)) for f in old_files)
    return {old: new for old, new in pairs if new}


def match_markers(old, new, items):
    """{old marker: new marker}: one on the matched scene with the same tag, start and end (within MARKER_SLACK)."""
    near = lambda a, b: (a is None) == (b is None) and (a is None or abs(float(a) - float(b)) <= MARKER_SLACK)
    candidates = collections.defaultdict(list)
    for entry in new:
        if kind_of(entry) == "marker":
            candidates[(entry["scene"], entry["tag"])].append(entry)
    markers, taken = {}, set()
    for entry in old:
        if kind_of(entry) != "marker" or entry["scene"] not in items:
            continue
        found = next((c["key"] for c in candidates[(items[entry["scene"]], entry["tag"])]
                      if c["key"] not in taken and near(entry["seconds"], c["seconds"]) and near(entry["end"], c["end"])),
                     None)
        if found:
            markers[entry["key"]] = found
            taken.add(found)
    return markers


def match_performers(old, new):
    """{old performer id: new performer id}: a Stash ID, else a name only one performer has (performer_finder)."""
    find = stashnet_gallery.performer_finder([entry for entry in new if kind_of(entry) == "performer"])
    performers, taken = {}, set()
    for entry in old:
        if kind_of(entry) == "performer":
            found = find(entry)
            if found is not None and found not in taken:
                performers[entry["id"]] = found
                taken.add(found)
    return performers


def match(old, new):
    """{"items": {old item: new item}, "files": {old file: new file}, "performers": {old id: new id}} from the
    backup's library (`old`) and this Stash's (`new`)."""
    items, files = match_media(old, new)
    items.update(match_markers(old, new, items))
    return {"items": items, "files": files, "performers": match_performers(old, new)}


# --- restoring ----------------------------------------------------------------------------------------------------

def version_tuple(version):
    return tuple(int(part) for part in str(version).split(".") if part.isdigit())


def find_backup(conn, stash, args):
    """The backup file to restore: `backup` from the backup folder, the newest without it."""
    folder = folder_of(stash, conn)
    name = os.path.basename(str(args.get("backup") or ""))
    if not name:
        found = backups(conn)["backups"]
        if not found:
            raise RuntimeError(f"there's no StashNet backup in {folder}")
        name = found[0]["backup"]
    path = os.path.join(folder, name)
    if not os.path.isfile(path):
        raise RuntimeError(f"{name} isn't in {folder}")
    return path


def unpack(path, target):
    """Unpacks the backup at `path`: its data into the data folder `target`. Returns (backup.json, library)."""
    with zipfile.ZipFile(path) as z:
        try:
            about = json.loads(z.read(SUMMARY))
        except KeyError:
            raise ValueError("this file isn't a StashNet backup") from None
        if about.get("format") != FORMAT or version_tuple(about.get("version")) > version_tuple(core.VERSION):
            raise ValueError(f"this backup is from StashNet {about.get('version')}: update StashNet first, then restore it")
        for member in z.infolist():
            name = os.path.normpath(member.filename.removeprefix(DATA))
            if member.is_dir() or not member.filename.startswith(DATA) or name.startswith(("..", os.sep)) \
                    or os.path.isabs(name) or name.split(os.sep)[0] not in (*STORES, EXTERNAL):
                continue
            os.makedirs(os.path.dirname(os.path.join(target, name)), exist_ok=True)
            with z.open(member) as src, open(os.path.join(target, name), "wb") as dst:
                shutil.copyfileobj(src, dst)
        with z.open(LIBRARY) as f:
            old = [json.loads(line) for line in f if line.strip()]
    return about, old


def restore_settings(stash, saved):
    current = plugin_settings(stash)
    merged = {**{k: v for k, v in saved.items() if k not in MACHINE_SETTINGS},
              **{k: current[k] for k in MACHINE_SETTINGS if k in current}}
    stash.query("mutation($p: ID!, $s: Map!) { configurePlugin(plugin_id: $p, input: $s) }",
                {"p": core.PLUGIN_ID, "s": merged})


def same_pictures(old, new, performers):
    """{old performer id: new profile picture url} of the matched performers whose picture is the same."""
    hashes = {entry["id"]: entry.get("picture") for entry in old if kind_of(entry) == "performer"}
    by_id = {entry["id"]: entry for entry in new if kind_of(entry) == "performer"}
    return {pid: by_id[new_id]["image_path"] for pid, new_id in performers.items()
            if hashes.get(pid) and by_id[new_id].get("picture") == hashes[pid]}


def rekey(stash, staging, old, matches, profiles):
    """Rewrites the unpacked stores in `staging` (a data folder) for this Stash."""
    items = matches["items"]
    index = search.Index(core.np, staging, core.CLIP_MODEL)
    if index.segments:
        sources = {item: src for kind in search.TYPES for _, page in stash.search_source_pages(kind)
                   for item, (src, _) in page}
        index.remap({was: (now, sources[now]) for was, now in items.items() if now in sources})
    folder = os.path.join(staging, "search")
    if os.path.exists(os.path.join(folder, textdb.DB)):
        sources = {code: source[0] for kind in core.TEXT_TYPES for _, page in stash.text_source_pages(kind)
                   for code, source in page}
        with textdb.TextStore(folder) as store:
            store.remap({was: (now, sources[now]) for was, now in items.items() if now in sources})
    stashnet_duplicates.remap_caches(folder, matches["files"], items)
    stashnet_taste.remap(os.path.join(staging, stashnet_taste.TASTE_DIR), items)
    gallery = stashnet_gallery.Gallery({"Dir": os.path.dirname(staging)})
    if gallery.rows:
        dormant = {entry["id"]: stashnet_gallery.dormant_id(entry) for entry in old
                   if kind_of(entry) == "performer" and entry["id"] not in matches["performers"]}
        stashnet_gallery.remap(gallery, items, matches["performers"], dormant, profiles)


def report_of(old, matches, profiles, backup_name):
    """What the page shows of a restore: how many of each kind the backup had and this Stash matched."""
    totals = collections.Counter(kind_of(entry) for entry in old)
    matched = collections.Counter(item.split(":", 1)[0] for item in matches["items"])
    matched["performer"] = len(matches["performers"])
    pictured = {entry["id"] for entry in old if kind_of(entry) == "performer" and entry.get("picture")}
    media = totals["scene"] + totals["image"]
    share = (matched["scene"] + matched["image"]) / media if media else 1.0
    return {"backup": backup_name, "at": time.time(), "totals": dict(totals), "matched": dict(matched),
            "pictures_to_read": len(set(matches["performers"]) & pictured) - len(profiles), "enough": share >= MATCHED_ENOUGH}


def aside(root):
    """Where the data from before a restore is kept: stashnet.before-restore-<time>, made unique."""
    base = f"{root}.before-restore-{time.strftime('%Y%m%d-%H%M%S')}"
    path, n = base, 1
    while os.path.exists(path):
        n += 1
        path = f"{base}-{n}"
    return path


def swap(root, staging):
    """Puts `staging` in the data folder's place, the data from before beside it (aside()). On Windows a call that
    has a file open in the data folder (a search, an identify) holds the move up: tried for SWAP_TRIES seconds, then
    the data is left as it was."""
    before = aside(root) if os.path.exists(root) else None
    for _ in range(SWAP_TRIES):
        try:
            if before and os.path.exists(root):
                os.replace(root, before)
            os.replace(staging, root)
            return
        except PermissionError:
            time.sleep(1)
    if before and not os.path.exists(root):
        os.replace(before, root)
    raise RuntimeError("another StashNet call is using its data, so it couldn't be replaced: try Restore again")


def restore(conn, args, reconfigure):
    """Task "Restore StashNet": `backup` (a file in the backup folder; the newest without it). Restores the settings
    (keeping this machine's MACHINE_SETTINGS; then reconfigure(data folder)), re-keys the stores for this Stash in a staging
    folder and swaps it in; StashNet's data before it is kept beside it as stashnet.before-restore-<time>."""
    refuse_while_updating(conn, "restore")
    stash, root = core.Stash(conn), core.data_dir(conn)
    path = find_backup(conn, stash, args)
    parent = root + ".restoring"
    shutil.rmtree(parent, ignore_errors=True)  # a restore that stopped before its swap
    staging = os.path.join(parent, core.DATA_DIR)
    os.makedirs(staging)
    try:
        core.log("i", f"restoring StashNet from {os.path.basename(path)}")
        about, old = unpack(path, staging)
        restore_settings(stash, about.get("settings") or {})
        reconfigure(staging)  # the restored settings, with the features as the backup's stores have them
        core.log("p", 0.3)
        new = list(library(stash))
        matches = match(old, new)
        profiles = same_pictures(old, new, matches["performers"])
        core.log("p", 0.6)
        rekey(stash, staging, old, matches, profiles)
        report = report_of(old, matches, profiles, os.path.basename(path))
        with open(os.path.join(staging, REPORT), "w") as f:
            json.dump(report, f)
        with search.update_lock(root), stashnet_reading.text_lock(os.path.join(root, "search")):
            # only waits: an update writing now ends first; the locks are let go before the swap, as their files
            # are in the folder it moves (Windows can't move a folder with a file open in it)
            pass
        swap(root, staging)
    finally:
        shutil.rmtree(parent, ignore_errors=True)
    with contextlib.suppress(Exception):  # the next update builds it if this fails
        stashnet_gallery.build_index(stashnet_gallery.Gallery(conn), stash.performers())
    core.log("i", "StashNet restored: " + ", ".join(f"{report['matched'].get(k, 0)} of {n} {k}s"
                                                    for k, n in sorted(report["totals"].items())))
    return report
