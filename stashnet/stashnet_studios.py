"""The studios a watermark can name: Stash's own and those of the studio list that ships with StashNet
(studios.json.gz, ~15,000), with the keys they're found by. Building the keys takes ~0.3 s, so they're kept in
`<stash config>/stashnet/cache/studios.pickle` until Stash's studios, the list or the hosts change."""
import functools
import gzip
import hashlib
import json
import os
import pickle

import stashnet_core as core
import stashnet_text as text

STUDIO_LIST = os.path.join(os.path.dirname(os.path.abspath(__file__)), "studios.json.gz")
STUDIO_READS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "studio_reads.json")
CACHE = os.path.join("cache", "studios.pickle")


@functools.lru_cache(maxsize=1)
def studio_list():
    """{id: studio} of the studio list that ships with StashNet: the studios of stash-boxes, so a watermark can name a
    studio that isn't in Stash yet. Each studio: {id, name, endpoint, aliases?, sites?, parent?, reads?}: `reads`
    are how its watermark reads, from studio_reads.json."""
    try:
        with gzip.open(STUDIO_LIST, "rt", encoding="utf-8") as f:
            doc = json.load(f)
    except (OSError, ValueError):
        return {}
    try:
        with open(STUDIO_READS, encoding="utf-8") as f:
            reads = {i: e["reads"] for i, e in json.load(f)["reads"].items()}
    except (OSError, ValueError, KeyError, TypeError):
        reads = {}
    return {s["id"]: {**s, "endpoint": part["endpoint"], **({"reads": reads[s["id"]]} if s["id"] in reads else {})}
            for part in doc.get("lists") or [] for s in part["studios"]}


def with_reads(studios, listed):
    """Stash's `studios` ({id: studio}), each linked by stash ID to a listed studio (of `listed`) with `reads` having
    them among its aliases, so its watermark counts as read there."""
    out = {}
    for i, s in studios.items():
        reads = [r for x in s.get("stash_ids") or [] for r in listed.get(x["stash_id"], {}).get("reads") or []
                 if listed[x["stash_id"]]["endpoint"] == x.get("endpoint")]
        out[i] = {**s, "aliases": [*(s.get("aliases") or []), *reads]} if reads else s
    return out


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


class Known:
    """For Stash's `studios` ({id: studio}) and `hosts`: `keys` and `host_ids` (text.studio_keys), `listed` (the
    studio list) and `new_keys`, the keys of the listed studios not in Stash (text.listed_names)."""

    def __init__(self, stamp, studios, hosts):
        self.stamp = stamp
        self.listed, unlisted = studios_not_in_stash(studios, hosts)
        self.keys, self.host_ids = text.studio_keys(with_reads(studios, self.listed).values(), hosts)
        self.new_keys = text.name_keys(unlisted.values(), text.listed_names, hosts)


def _stamp(studios, hosts):
    """What Known depends on: Stash's studios, the hosts and the studio list's files."""
    files = []
    for path in (STUDIO_LIST, STUDIO_READS):
        try:
            found = os.stat(path)
            files.append((path, found.st_size, found.st_mtime_ns))
        except OSError:
            files.append((path, None, None))
    return hashlib.sha1(json.dumps([studios, sorted(hosts), files], sort_keys=True, default=str).encode(),
                        usedforsecurity=False).hexdigest()


def known(studios, hosts, root):
    """Known for Stash's `studios` and `hosts`: the one kept from an earlier call when nothing it depends on changed."""
    stamp, path = _stamp(studios, hosts), os.path.join(root, CACHE)
    try:
        with open(path, "rb") as f:
            kept = pickle.load(f)
        if isinstance(kept, Known) and kept.stamp == stamp:
            return kept
    except (OSError, EOFError, pickle.UnpicklingError, AttributeError, TypeError, ValueError):
        pass  # none yet, or from another version: build again
    found = Known(stamp, studios, hosts)
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path + f".{os.getpid()}", "wb") as f:
            pickle.dump(found, f, pickle.HIGHEST_PROTOCOL)
        os.replace(path + f".{os.getpid()}", path)
    except OSError as e:
        core.log("w", f"studios cache not saved: {e}")
    return found
