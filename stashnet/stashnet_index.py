"""The performer index format: one folder per site, shared as a .zip of that folder. Whoever makes an index (the
crawler) and whoever installs one (StashNet) use these, so they can't come to disagree.

A zip holds <site>/ with:
  centroids.jsonl  one line per performer: {stash_id, name, ..., offset, count}, `count` faces from row `offset`
  vectors.f16      every face vector, little-endian float16, `dim` values each, grouped by performer
  aliases.json     {stash_id: [other names]}
  README.txt       what it is, for people
  manifest.json    {format: 1, model, dim, site, performers, faces, ...}: written last, so a folder with a manifest is
                   whole
Never in a zip: the maker's own files (PRIVATE).

Python's standard library only, so other projects can use it too: pip install
"stashnet-lib @ git+https://github.com/evolite/stashnet.git", then import stashnet_index.
"""

import io
import json
import os
import re
import shutil
import zipfile

FORMAT = 1
MANIFEST = "manifest.json"
FILES = ("centroids.jsonl", "vectors.f16", "aliases.json", "README.txt", MANIFEST)  # in the order a zip holds them
PRIVATE = frozenset({"links.json", "state.json", "entries.jsonl", "centroids.f16"})  # the maker's own: never shared
ZIP_TIME = (1980, 1, 1, 0, 0, 0)  # fixed, so the same data always gives the same zip


class NotAnIndex(ValueError):
    """The zip isn't one performer index, or its parts don't add up."""


class WrongModel(ValueError):
    """The index was made with another face model than the one asked for."""


class SiteTaken(ValueError):
    """Another index already holds the site this one is for."""


def _manifest(z):
    """(the folder prefix inside the zip, the manifest) of its one manifest.json."""
    manifests = [n for n in z.namelist() if n.rsplit("/", 1)[-1] == MANIFEST]
    if len(manifests) != 1:
        raise NotAnIndex("the zip must hold exactly one manifest.json")
    try:
        manifest = json.loads(z.read(manifests[0]))
    except ValueError as e:
        raise NotAnIndex(f"its manifest.json doesn't read: {e}") from e
    if not isinstance(manifest, dict):
        raise NotAnIndex("its manifest.json isn't an object")
    return manifests[0][:-len(MANIFEST)], manifest


def _open(data):
    try:
        return zipfile.ZipFile(io.BytesIO(data))
    except zipfile.BadZipFile as e:
        raise NotAnIndex(f"not a zip: {e}") from e


def manifest_of(data, model):
    """The manifest of the index zip `data`, when it holds exactly one manifest.json made with the face model `model`
    (all an installer needs: a reader uses the rows the manifest counts, and skips any that don't add up). Raises
    NotAnIndex or WrongModel."""
    with _open(data) as z:
        _, m = _manifest(z)
    if m.get("model") != model:
        raise WrongModel(f"made with {m.get('model')}, not {model}")
    return m


def check_zip(data, model):
    """The manifest of the index zip `data`, after the checks a maker makes before sharing it: manifest_of's, no
    private files, format 1, and rows that add up exactly (every performer's faces in order, as many as the manifest
    says). Raises NotAnIndex or WrongModel."""
    manifest_of(data, model)
    with _open(data) as z:
        prefix, m = _manifest(z)
        if {n.rsplit("/", 1)[-1] for n in z.namelist()} & PRIVATE:
            raise NotAnIndex("private files in the zip")
        if m.get("format") != FORMAT:
            raise NotAnIndex(f"manifest says format {m.get('format')}, not {FORMAT}")
        try:
            rows = [json.loads(line) for line in z.read(prefix + "centroids.jsonl").splitlines()]
            vectors = z.getinfo(prefix + "vectors.f16").file_size
        except (KeyError, ValueError) as e:
            raise NotAnIndex(f"its rows don't read: {e}") from e
        if len(rows) != m.get("performers") or vectors != (m.get("faces") or 0) * (m.get("dim") or 0) * 2:
            raise NotAnIndex("row counts don't match the manifest")
        expected = 0
        for r in rows:
            if r.get("offset") != expected or not isinstance(r.get("count"), int) or r["count"] < 1:
                raise NotAnIndex(f"bad offsets at {r.get('stash_id')}")
            expected += r["count"]
        if expected != m["faces"]:
            raise NotAnIndex("offsets don't cover every face")
    return m


def write_zip(site, files):
    """The zip bytes of `files` ({name: bytes}, the names of FILES) in <site>/: in FILES order, the manifest last,
    with fixed times, so the same data always gives the same bytes."""
    unknown = set(files) - set(FILES)
    if unknown:
        raise NotAnIndex(f"not part of an index: {sorted(unknown)}")
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        for name in FILES:
            if name in files:
                info = zipfile.ZipInfo(f"{site}/{name}", ZIP_TIME)
                info.compress_type, info.external_attr = zipfile.ZIP_DEFLATED, 0o644 << 16
                z.writestr(info, files[name])
    return buf.getvalue()


def unpack_zip(data, root, fallback_name, model, allowed=None):
    """Unpacks the index zip `data` into <root>/<site>/, replacing what was there; the manifest is written last.
    Returns (site, manifest). Raises NotAnIndex or WrongModel (manifest_of), and SiteTaken when `allowed`
    (site -> bool) says the site is another index's."""
    manifest = manifest_of(data, model)
    site = re.sub(r"[^A-Za-z0-9._-]+", "-", str(manifest.get("site") or fallback_name))
    if allowed and not allowed(site):
        raise SiteTaken(f"another index already uses {site}")
    target = os.path.join(root, site)
    tmp = target + ".download"
    shutil.rmtree(tmp, ignore_errors=True)
    os.makedirs(tmp)
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        prefix, _ = _manifest(z)
        for member in z.namelist():
            rel = member[len(prefix):]
            if not member.startswith(prefix) or not rel or member.endswith("/") or "/" in rel or rel == MANIFEST:
                continue
            with open(os.path.join(tmp, rel), "wb") as f:
                f.write(z.read(member))
        with open(os.path.join(tmp, MANIFEST), "wb") as f:
            f.write(z.read(prefix + MANIFEST))
    shutil.rmtree(target, ignore_errors=True)
    os.replace(tmp, target)
    return site, manifest
