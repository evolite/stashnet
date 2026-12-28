"""The hooks that have nothing to do, answered before the rest of StashNet is imported: Stash starts a process per
hook and waits for it, and a full rescan runs one per file. Standard library only, and no questions to Stash."""

import os

DATA_DIR = "stashnet"  # <stash config>/stashnet
MODE_FILE = "auto_mode"  # Auto-update's mode as last read from Stash, dated when it was asked


def nothing_to_do(payload):
    """Whether `payload` is a hook that would change nothing: Auto-update is off, and it isn't a delete or a
    rating."""
    context = (payload.get("args") or {}).get("hookContext")
    if not context:
        return False
    if str(context.get("type") or "").endswith(".Destroy.Post") or "rating100" in (context.get("input") or {}):
        return False
    return known_mode((payload.get("server_connection") or {}).get("Dir") or ".") == "off"


def known_mode(config_dir):
    """The mode remembered, else None: also when Stash's config changed since, as the setting may have."""
    path = os.path.join(config_dir, DATA_DIR, MODE_FILE)
    try:
        if os.path.getmtime(path) <= os.path.getmtime(os.path.join(config_dir, "config.yml")):
            return None
        with open(path) as f:
            return f.read() or None
    except OSError:
        return None


def remember(root, mode, asked_at):
    """Keeps Auto-update's mode, read from Stash at `asked_at`, in the data folder `root`."""
    path = os.path.join(root, MODE_FILE)
    part = f"{path}.{os.getpid()}"
    try:
        os.makedirs(root, exist_ok=True)
        with open(part, "w") as f:
            f.write(mode)
        os.utime(part, (asked_at, asked_at))
        os.replace(part, path)
    except OSError:  # the next hook asks Stash again
        pass
