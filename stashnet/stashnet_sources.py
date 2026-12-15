"""Performer indexes and catalogs: installing, downloading, listing and removing them (the sources, add_index and
remove_index modes).
"""

import hashlib
import json
import os
import re
import shutil
import urllib.request

import people
import stashnet_index

import stashnet_core as core


def install_index(root, data, fallback_name, allowed=None):
    """Unpacks a premade index (a .zip of one external/ folder, stashnet_index) into external/<site>/; returns
    (site, manifest). Raises ValueError (stashnet_index.NotAnIndex) when the zip doesn't hold exactly one manifest,
    WrongModel when it was made with another model, and SiteTaken when `allowed` (site -> bool) says another database
    already holds that site."""
    return stashnet_index.unpack_zip(data, os.path.join(root, "external"), fallback_name, core.MODEL, allowed)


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
        core.log("w", f"catalog {url}: {e}")
        return "index_unreachable", None, None
    except Exception as e:
        core.log("w", f"catalog {url}: {e}")
        return "index_unreachable", None, None
    try:
        site, manifest = install_index(root, data, database_name(url))
    except core.WrongModel as e:
        core.log("w", f"catalog {url}: {e}")
        return "wrong_model", None, None
    except Exception as e:
        core.log("w", f"catalog {url}: {e}")
        return "not_an_index", None, None
    write_json_file(state_path, {"url": url, "site": site, "etag": etag, "modified": modified})
    core.log("i", f"index {site}: {manifest.get('performers', '?')} people from {url}")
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
                   for url in dict.fromkeys(core.LEGACY_DATABASE_URLS)]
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
    root = core.data_dir(conn)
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
    root = core.data_dir(conn)
    if args.get("catalog"):
        return remove_catalog(root, str(args["catalog"]))
    folders = {db["site"]: db["folder"] for db in people.summary(root, core.MODEL)}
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
    core.log("i", f"index {site}: removed")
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
    req = urllib.request.Request(url, headers={"User-Agent": f"StashNet/{core.VERSION}"})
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
        core.log("w", f"catalog {url}: {e}")
        return None
    write_json_file(catalogs_path(root), [i for i in catalog_links(root) if i["url"] != url]
                    + [{"url": url, "name": name}])
    core.log("i", f"catalog {name}: {len(entries)} indexes, from {url}")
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
    core.log("i", f"catalog {url}: removed, with its indexes")
    return {"problem": None}


def catalog_listing(root):
    """For sources: each index ({url, name, problem}) and the databases it lists."""
    added = {(e["index"], e["id"]) for e in from_catalogs(root)}
    indexes, listed = [], []
    for index in catalog_links(root):
        try:
            entries, _ = fetch_catalog(index["url"])
        except Exception as e:
            core.log("w", f"catalog {index['url']}: {e}")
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
    if entry.get("model") and entry["model"] != core.MODEL:
        return "wrong_model"
    try:
        req = urllib.request.Request(entry["url"], headers={"User-Agent": f"StashNet/{core.VERSION}"})
        with urllib.request.urlopen(req, timeout=300) as r:
            data = r.read()
    except Exception as e:
        core.log("w", f"catalog index {sub['id']}: {e}")
        return "index_unreachable"
    if hashlib.sha256(data).hexdigest() != entry["sha256"]:
        core.log("w", f"catalog index {sub['id']}: download is damaged (checksum mismatch)")
        return "index_damaged"
    owners = {e["site"] for e in from_catalogs(root) if e.get("site") and (e["index"], e["id"]) != (sub["index"], sub["id"])}
    owners |= {e.get("site") for e in linked_indexes(root)}
    def allowed(site):
        folder = os.path.join(root, "external", site)
        return site == sub.get("site") or (site not in owners and not os.path.exists(folder))
    try:
        site, manifest = install_index(root, data, sub["id"], allowed)
    except core.SiteTaken as e:
        core.log("w", f"catalog index {sub['id']}: {e}")
        return "site_taken"
    except core.WrongModel as e:
        core.log("w", f"catalog index {sub['id']}: {e}")
        return "wrong_model"
    except Exception as e:
        core.log("w", f"catalog index {sub['id']}: {e}")
        return "not_an_index"
    if sub.get("site") and sub["site"] != site:  # the new version names another site: drop the old folder
        shutil.rmtree(os.path.join(root, "external", sub["site"]), ignore_errors=True)
    sub.update(site=site, sha256=entry["sha256"], name=str(entry.get("name") or site), version=entry.get("version"))
    core.log("i", f"catalog index {site}: {manifest.get('performers', '?')} people, version {entry.get('version') or '-'}")
    return None


def add_from_catalog(conn, url, key):
    """Adds one database from an index and downloads it now."""
    root = core.data_dir(conn)
    if url not in [i["url"] for i in catalog_links(root)]:
        raise ValueError("add_index needs a catalog that sources lists")
    try:
        entries, _ = fetch_catalog(url)
    except Exception as e:
        core.log("w", f"catalog {url}: {e}")
        return {"problem": "catalog_unreachable", "site": None, "performers": 0, "catalog": None}
    if key not in entries:
        raise ValueError(f"the catalog doesn't list {key}")
    subs = from_catalogs(root)
    sub = next((e for e in subs if (e["index"], e["id"]) == (url, key)), {"index": url, "id": key})
    problem = install_from_catalog(root, sub, entries[key])
    if problem:
        return {"problem": problem, "site": None, "performers": 0, "catalog": None}
    write_json_file(from_catalogs_path(root), [e for e in subs if (e["index"], e["id"]) != (url, key)] + [sub])
    manifest = read_json_file(os.path.join(root, "external", sub["site"], core.MANIFEST), {})
    return {"problem": None, "site": sub["site"], "performers": manifest.get("performers", 0), "catalog": None}


def update_from_catalogs(root):
    """Downloads each database added from an index whose sha256 changed. An index that can't be read, or no longer
    lists a database, keeps the copy you have. Returns how many were updated."""
    subs, updated = from_catalogs(root), 0
    for url in dict.fromkeys(e["index"] for e in subs):
        try:
            entries, _ = fetch_catalog(url)
        except Exception as e:
            core.log("w", f"catalog {url}: {e}; keeping the indexes you have")
            continue
        for sub in (e for e in subs if e["index"] == url):
            entry = entries.get(sub["id"])
            if not entry:
                core.log("w", f"catalog index {sub['id']}: no longer listed; keeping the copy you have")
            elif entry["sha256"] != sub.get("sha256") or not os.path.exists(
                    os.path.join(root, "external", sub.get("site") or "-", core.MANIFEST)):
                updated += install_from_catalog(root, sub, entry) is None
    write_json_file(from_catalogs_path(root), subs)
    return updated


def list_sources(conn):
    """The performer indexes that can be added: those of each catalog added."""
    indexes, listed = catalog_listing(core.data_dir(conn))
    return {"problem": None, "sources": listed, "catalogs": indexes}
