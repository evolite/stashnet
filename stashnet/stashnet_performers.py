"""Every Stash performer, with the keys their names and handles are found by, kept between calls in
`<stash config>/stashnet/cache/performers.pickle` until a performer is added, changed or deleted: asking Stash
whether one was (their count and latest updated_at) takes ~10 ms, fetching them all and building the keys ~0.15 s
for 1,400."""
import json
import os
import pickle

import stashnet_core as core
import stashnet_text as text

CACHE = os.path.join("cache", "performers.pickle")
HANDLE_READS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "handle_reads.json")


def handle_reads():
    """{stash-box performer id: [how their handle reads]} that ships with StashNet (handle_reads.json)."""
    try:
        with open(HANDLE_READS, encoding="utf-8") as f:
            return {i: e["reads"] for i, e in json.load(f)["reads"].items()}
    except (OSError, ValueError, KeyError, TypeError):
        return {}


def with_reads(performers, reads):
    """`performers`, each linked by stash ID to a performer of `reads` having how their handle reads as `reads`."""
    out = []
    for p in performers:
        found = [r for x in p.get("stash_ids") or [] for r in reads.get(x.get("stash_id"), [])]
        out.append({**p, "reads": found} if found else p)
    return out


class Everyone:
    """Stash's performers [{id, name, alias_list, urls, stash_ids?, reads?}], their handle table (text.HandleTable) and, per set of
    hosts, their name keys (text.performer_keys)."""

    def __init__(self, stamp, performers):
        self.stamp, self.performers = stamp, performers
        self.handles = text.HandleTable(text.performer_handles(performers))
        self._keys, self.changed = {}, True

    def keys(self, hosts):
        """The performers' name keys, leaving out `hosts`."""
        asked = tuple(sorted(hosts))
        if asked not in self._keys:
            self._keys[asked], self.changed = text.performer_keys(self.performers, hosts), True
        return self._keys[asked]


def everyone(stash, root):
    """Everyone with Stash's performers now: the cached one when none changed since, nor the handle reads that ship,
    else read again."""
    try:
        shipped = os.stat(HANDLE_READS)
        stamp = (stash.performers_stamp(), shipped.st_size, shipped.st_mtime_ns)
    except OSError:
        stamp = (stash.performers_stamp(), None, None)
    path = os.path.join(root, CACHE)
    try:
        with open(path, "rb") as f:
            kept = pickle.load(f)
        if isinstance(kept, Everyone) and kept.stamp == stamp:
            kept.changed = False
            return kept
    except (OSError, EOFError, pickle.UnpicklingError, AttributeError, TypeError, ValueError):
        pass  # none yet, or from another version: read again
    return Everyone(stamp, with_reads(stash.performer_urls(), handle_reads()))


def keep(found, root):
    """Saves `found` (an Everyone) for the next call, when it was read or gained keys in this one."""
    if not found.changed:
        return
    path = os.path.join(root, CACHE)
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path + f".{os.getpid()}", "wb") as f:
            pickle.dump(found, f, pickle.HIGHEST_PROTOCOL)
        os.replace(path + f".{os.getpid()}", path)
    except OSError as e:
        core.log("w", f"performers cache not saved: {e}")
