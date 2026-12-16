"""Back up and restore: StashNet's data in one zip, and a restore into another Stash that re-keys every store from the
old Stash's ids to the new one's, so the updates after it read only what is new.

A backup holds the data folder's stores (search index, text, performer gallery, taste, drop folder) and what each of
the old Stash's items and performers was (ids.jsonl): a scene's or image's files with their fingerprints, a marker's
scene, span and tag, a performer's Stash IDs, name and a hash of their picture. The restore asks the new Stash the
same, matches them (match()), rewrites the stores in a staging folder and swaps it in: a restore that stops before
the swap leaves the data as it was. What the new Stash doesn't have is dropped from the search index and the text;
faces and likes are kept (stashnet_gallery dormant ids, search.gone_item).
"""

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

FORMAT = 1
META, IDS = "backup.json", "ids.jsonl"
PREFIX = "stashnet-backup-"
STORES = ("search", "gallery", "taste", "faces")  # the data folder's folders a backup holds
# Left out: worked out again (lookalikes, duplicates), tried again (retry, failed), copied apart (text.db), locks
LEFT_OUT = {"lookalikes", "duplicates.json", "retry.json", "failed.json", "text-retry.json", "text-failed.json",
            "update.lock", "text.lock", textdb.DB, textdb.DB + "-wal", textdb.DB + "-shm"}
INDEX_LISTS = ("databases.json", "indexes.json", "indexed.json")  # external/: the performer indexes added; downloaded again
MACHINE_SETTINGS = ("mlUrl", "workers")  # belong to the machine, so a restore keeps this Stash's
FINGERPRINTS = ("oshash", "md5")  # never phash: different files can share one
MARKER_SLACK = 0.05  # seconds a marker's start and end may differ by
MATCHED_ENOUGH = 0.5  # fewer of the backup's scenes and images matched: the page says to scan, then restore again
FILE_FIELDS = "path size mod_time fingerprints { type value }"
ID_FIELDS = {"scene": f"files {{ {FILE_FIELDS} }}",
             "image": f"visual_files {{ ... on ImageFile {{ {FILE_FIELDS} }} ... on VideoFile {{ {FILE_FIELDS} }} }}",
             "marker": "seconds end_seconds scene { id } primary_tag { name }"}
UPDATE_TASKS = (core.FACE_TASK, core.SEARCH_TASK, core.TEXT_TASK)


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


def version_tuple(version):
    return tuple(int(part) for part in str(version).split(".") if part.isdigit())


def refuse_while_updating(conn, doing):
    running = [d.removeprefix("Running plugin task: ") for d, status in core.stash_jobs(conn) or [] if status == "RUNNING"]
    busy = [task for task in UPDATE_TASKS if task in running]
    if busy:
        raise RuntimeError(f"{busy[0]} is running: {doing} once it has ended")


def file_id(f):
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


def library_ids(stash):
    """What each scene, image, marker and performer of `stash` is, one dict each (see the module's docstring)."""
    for kind in ("scene", "image"):
        for rows in core.prefetched(stash.pages(kind, ID_FIELDS[kind])):
            for row in rows:
                files = row.get("files") or row.get("visual_files") or []
                yield {"key": f"{kind}:{row['id']}", "files": [file_id(f) for f in files if f and f.get("path")]}
    for rows in core.prefetched(stash.pages("marker", ID_FIELDS["marker"])):
        for m in rows:
            yield {"key": f"marker:{m['id']}", "scene": f"scene:{(m.get('scene') or {}).get('id')}",
                   "seconds": float(m.get("seconds") or 0), "end": m.get("end_seconds"),
                   "tag": (m.get("primary_tag") or {}).get("name")}
    for p in stash.performers():
        yield {"key": f"performer:{p['id']}", "id": p["id"], "name": p["name"],
               "disambiguation": p.get("disambiguation") or "", "stash_ids": p.get("stash_ids") or [],
               "image_path": p.get("image_path"), "picture": picture_hash(stash, p)}


def kind_of(line):
    return line["key"].split(":", 1)[0]


def match(old, new):
    """{"items": {old item: new item}, "files": {old file: new file}, "performers": {old id: new id}} from the
    library_ids of the backup's Stash (`old`) and this one (`new`). A scene or image matches on any fingerprint of
    any of its files, the new one's primary file first; a new item is taken once. A marker matches on its scene, span
    and tag; a performer on a Stash ID, else a unique name."""
    by_fingerprint = {}
    for line in new:
        for n, f in enumerate(line.get("files") or []):
            for kind, value in f["fp"].items():
                by_fingerprint.setdefault((kind_of(line), kind, value), []).append((n, line["key"], f["file"]))
    items, files, taken = {}, {}, set()
    for line in old:
        if "files" not in line:
            continue
        found = None
        for f in line["files"]:
            hits = sorted(hit for kind, value in f["fp"].items() for hit in by_fingerprint.get((kind_of(line), kind, value), []))
            found = next((key for _, key, _ in hits if key not in taken), None)
            if found:
                break
        if not found:
            continue
        items[line["key"]] = found
        taken.add(found)
        for f in line["files"]:
            for kind, value in f["fp"].items():
                hit = next((nf for _, key, nf in by_fingerprint.get((kind_of(line), kind, value), []) if key == found), None)
                if hit:
                    files[f["file"]] = hit
                    break
    markers = {}
    for line in new:
        if kind_of(line) == "marker":
            markers.setdefault((line["scene"], line["tag"]), []).append(line)
    for line in old:
        if kind_of(line) != "marker" or line["scene"] not in items:
            continue
        for candidate in markers.get((items[line["scene"]], line["tag"]), []):
            same_end = (line["end"] is None) == (candidate["end"] is None) and (
                line["end"] is None or abs(float(line["end"]) - float(candidate["end"])) <= MARKER_SLACK)
            if candidate["key"] not in taken and abs(line["seconds"] - candidate["seconds"]) <= MARKER_SLACK and same_end:
                items[line["key"]] = candidate["key"]
                taken.add(candidate["key"])
                break
    find = stashnet_gallery.performer_finder([line for line in new if kind_of(line) == "performer"])
    performers, claimed = {}, set()
    for line in old:
        if kind_of(line) == "performer":
            found = find(line)
            if found is not None and found not in claimed:
                performers[line["id"]] = found
                claimed.add(found)
    return {"items": items, "files": files, "performers": performers}


def kept_files(root):
    """(path in the zip, file) of the data folder's stores, without what LEFT_OUT names and left-overs."""
    for store in STORES:
        base = os.path.join(root, store)
        for folder, dirs, names in os.walk(base):
            dirs[:] = [d for d in dirs if d not in LEFT_OUT]
            for name in names:
                if name in LEFT_OUT or ".bak" in name or name.endswith((core.PART, ".lock", ".part.npz")):
                    continue
                path = os.path.join(folder, name)
                yield os.path.relpath(path, root).replace(os.sep, "/"), path
    for name in INDEX_LISTS:
        path = os.path.join(root, "external", name)
        if os.path.exists(path):
            yield f"external/{name}", path


def backup(conn):
    """Task "Back up StashNet": writes stashnet-backup-<version>-<time>.zip into the backup folder (folder_of)."""
    refuse_while_updating(conn, "back up")
    stash, root = core.Stash(conn), core.data_dir(conn)
    folder = folder_of(stash, conn)
    os.makedirs(folder, exist_ok=True)
    name = f"{PREFIX}{core.VERSION}-{time.strftime('%Y%m%d-%H%M%S')}.zip"
    path = os.path.join(folder, name)
    settings = {k: v for k, v in plugin_settings(stash).items() if k not in MACHINE_SETTINGS}
    counts = {}
    with search.update_lock(root), stashnet_reading.text_lock(os.path.join(root, "search")):
        with zipfile.ZipFile(path + core.PART, "w", zipfile.ZIP_DEFLATED, allowZip64=True) as z:
            with z.open(IDS, "w", force_zip64=True) as f:
                for n, line in enumerate(library_ids(stash)):
                    counts[kind_of(line)] = counts.get(kind_of(line), 0) + 1
                    f.write((json.dumps(line) + "\n").encode())
                    if n % 2000 == 0:
                        core.log("p", 0.4 * min(n / max(sum(counts.values()), 1), 1))
            for arcname, file in kept_files(root):
                z.write(file, arcname)
            text_db = os.path.join(root, "search", textdb.DB)
            if os.path.exists(text_db):
                with tempfile.TemporaryDirectory() as tmp:
                    copy = os.path.join(tmp, textdb.DB)
                    with contextlib.closing(sqlite3.connect(text_db)) as src, contextlib.closing(sqlite3.connect(copy)) as dst:
                        src.backup(dst)
                    z.write(copy, f"search/{textdb.DB}")
            z.writestr(META, json.dumps({"format": FORMAT, "version": core.VERSION, "search_format": search.FORMAT,
                                         "clip_model": core.CLIP_MODEL, "face_model": core.MODEL, "rules": core.RULES,
                                         "created": time.time(), "settings": settings, "counts": counts}))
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
                        meta = json.loads(z.read(META))
                    found.append({"backup": name, "size": os.path.getsize(os.path.join(folder, name)),
                                  "created": meta.get("created"), "version": meta.get("version"),
                                  "counts": meta.get("counts") or {}})
    found.sort(key=lambda b: -(b["created"] or 0))
    report = None
    with contextlib.suppress(OSError, ValueError):
        with open(os.path.join(core.data_dir(conn), "restore.json")) as f:
            report = json.load(f)
    return {"folder": folder, "backups": found, "restored": report}


def unpack(path, target):
    """Unpacks the backup at `path` into `target`; returns (backup.json, ids)."""
    with zipfile.ZipFile(path) as z:
        try:
            meta = json.loads(z.read(META))
        except KeyError:
            raise ValueError("this file isn't a StashNet backup") from None
        if meta.get("format") != FORMAT or version_tuple(meta.get("version")) > version_tuple(core.VERSION):
            raise ValueError(f"this backup is from StashNet {meta.get('version')}: update StashNet first, then restore it")
        for member in z.infolist():
            name = os.path.normpath(member.filename)
            if member.is_dir() or name in (META, IDS):
                continue
            if name.startswith(("..", os.sep)) or os.path.isabs(name) or name.split(os.sep)[0] not in (*STORES, "external"):
                continue
            os.makedirs(os.path.dirname(os.path.join(target, name)), exist_ok=True)
            with z.open(member) as src, open(os.path.join(target, name), "wb") as dst:
                shutil.copyfileobj(src, dst)
        with z.open(IDS) as f:
            ids = [json.loads(line) for line in f if line.strip()]
    return meta, ids


def restore_settings(stash, saved):
    current = plugin_settings(stash)
    merged = {**{k: v for k, v in saved.items() if k not in MACHINE_SETTINGS},
              **{k: current[k] for k in MACHINE_SETTINGS if k in current}}
    stash.query("mutation($p: ID!, $s: Map!) { configurePlugin(plugin_id: $p, input: $s) }",
                {"p": core.PLUGIN_ID, "s": merged})


def same_pictures(stash, old, new, performers):
    """{old performer id: new profile picture url} of the matched performers whose picture is the same."""
    hashes = {line["id"]: line.get("picture") for line in old if kind_of(line) == "performer"}
    by_id = {line["id"]: line for line in new if kind_of(line) == "performer"}
    return {pid: by_id[new_id]["image_path"] for pid, new_id in performers.items()
            if hashes.get(pid) and by_id[new_id].get("picture") == hashes[pid]}


def rekey(stash, staging, ids, new, matches, profiles):
    """Rewrites the unpacked stores in `staging` (a data folder) for this Stash."""
    items = matches["items"]
    index = search.Index(core.np, staging, core.CLIP_MODEL)
    if index.segments:
        sources = {item: src for kind in search.TYPES for _, page in stash.search_source_pages(kind)
                   for item, (src, _) in page}
        index.remap({old: (n, sources[n]) for old, n in items.items() if n in sources})
    folder = os.path.join(staging, "search")
    if os.path.exists(os.path.join(folder, textdb.DB)):
        sources = {code: source[0] for kind in core.TEXT_TYPES for _, page in stash.text_source_pages(kind)
                   for code, source in page}
        with textdb.TextStore(folder) as store:
            store.remap({old: (n, sources[n]) for old, n in items.items() if n in sources})
    stashnet_duplicates.remap_caches(folder, matches["files"], items)
    stashnet_taste.remap(os.path.join(staging, stashnet_taste.TASTE_DIR), items)
    gallery = stashnet_gallery.Gallery({"Dir": os.path.dirname(staging)})
    if gallery.rows:
        dormant = {line["id"]: stashnet_gallery.dormant_id(line) for line in ids
                   if kind_of(line) == "performer" and line["id"] not in matches["performers"]}
        stashnet_gallery.remap(gallery, items, matches["performers"], dormant, profiles)


def report_of(ids, matches, profiles, backup_name):
    totals, pictured = {}, set()  # pictured: performers that had a profile picture
    for line in ids:
        totals[kind_of(line)] = totals.get(kind_of(line), 0) + 1
        if kind_of(line) == "performer" and line.get("picture"):
            pictured.add(line["id"])
    matched = {"performer": len(matches["performers"])}
    for item in matches["items"]:
        matched[item.split(":", 1)[0]] = matched.get(item.split(":", 1)[0], 0) + 1
    media = sum(totals.get(k, 0) for k in ("scene", "image"))
    share = sum(matched.get(k, 0) for k in ("scene", "image")) / media if media else 1.0
    return {"backup": backup_name, "at": time.time(), "totals": totals, "matched": matched,
            "pictures_to_read": len(set(matches["performers"]) & pictured) - len(profiles), "enough": share >= MATCHED_ENOUGH}


def aside(root):
    """Where the data from before a restore is kept: stashnet.before-restore-<time>, made unique."""
    base = f"{root}.before-restore-{time.strftime('%Y%m%d-%H%M%S')}"
    path, n = base, 1
    while os.path.exists(path):
        n += 1
        path = f"{base}-{n}"
    return path


SWAP_TRIES = 10  # seconds a restore waits for other StashNet calls to let go of the data folder (Windows)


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
    parent = root + ".restoring"
    shutil.rmtree(parent, ignore_errors=True)  # a restore that stopped before its swap
    staging = os.path.join(parent, core.DATA_DIR)
    os.makedirs(staging)
    try:
        core.log("i", f"restoring StashNet from {name}")
        meta, ids = unpack(path, staging)
        restore_settings(stash, meta.get("settings") or {})
        reconfigure(staging)  # the restored settings, with the features as the backup's stores have them
        core.log("p", 0.3)
        new = list(library_ids(stash))
        matches = match(ids, new)
        profiles = same_pictures(stash, ids, new, matches["performers"])
        core.log("p", 0.6)
        rekey(stash, staging, ids, new, matches, profiles)
        report = report_of(ids, matches, profiles, name)
        with open(os.path.join(staging, "restore.json"), "w") as f:
            json.dump(report, f)
        # an update writing now ends first; the locks are let go before the swap, as their files are in the folder
        # it moves (Windows can't move a folder with a file open in it)
        with search.update_lock(root), stashnet_reading.text_lock(os.path.join(root, "search")):
            pass
        swap(root, staging)
    finally:
        shutil.rmtree(parent, ignore_errors=True)
    with contextlib.suppress(Exception):  # the next update builds it if this fails
        stashnet_gallery.build_index(stashnet_gallery.Gallery(conn), stash.performers())
    core.log("i", "StashNet restored: " + ", ".join(f"{report['matched'].get(k, 0)} of {n} {k}s"
                                                    for k, n in sorted(report["totals"].items())))
    return report
