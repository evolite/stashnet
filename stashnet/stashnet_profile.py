"""Opt-in profiling of StashNet's calls, for developers: while `<stash config>/stashnet/profile.on` exists, each call
runs under cProfile and appends one JSON line to `profile.jsonl` beside it: when, the mode and arguments, the seconds
it took, the seconds since its process started (Python and imports too), its peak memory, and the functions that
took longest, with what they called and on their own. Off, it costs one stat."""
import cProfile
import json
import os
import pstats
import sys
import time

FLAG = "profile.on"
LOG = "profile.jsonl"
LOG_MAX = 20 * 1024 * 1024  # then it moves to profile.jsonl.1, replacing the one before
TOP = 15
ARGS_MAX = 400  # characters of a call's arguments kept


def run(folder, args, call):
    """call(), profiled into `folder`/LOG when `folder`/FLAG exists."""
    if not os.path.exists(os.path.join(folder, FLAG)):
        return call()
    profiler, started = cProfile.Profile(), time.time()
    try:
        return profiler.runcall(call)
    finally:
        _write(folder, args, time.time() - started, pstats.Stats(profiler))


def _process_seconds():
    """Seconds since this process started (Linux), or None."""
    try:
        with open("/proc/self/stat") as f:
            started = int(f.read().rsplit(")", 1)[1].split()[19]) / os.sysconf("SC_CLK_TCK")
        with open("/proc/uptime") as f:
            return round(float(f.read().split()[0]) - started, 3)
    except (OSError, ValueError, IndexError):
        return None


def _peak_mb():
    """This process's peak memory (resident) in MB: VmHWM, which starts afresh when Stash starts the plugin (ru_maxrss
    carries Stash's own peak over, as Stash starts it); ru_maxrss where /proc is missing (macOS); None on Windows."""
    try:
        with open("/proc/self/status") as f:
            for line in f:
                if line.startswith("VmHWM:"):
                    return round(int(line.split()[1]) / 1024, 1)
    except OSError:
        pass
    try:
        import resource
    except ImportError:
        return None
    scale = 1024 * 1024 if sys.platform == "darwin" else 1024  # bytes on macOS, KB on Linux
    return round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / scale, 1)


def _where(func):
    path, line, name = func
    return f"{os.path.basename(path)}:{line} {name}" if line else name


def _top(stats, key):
    """The TOP functions by `key` (2: own time, 3: with what they called): [where, calls, own s, total s]."""
    rows = sorted(stats.stats.items(), key=lambda kv: kv[1][key], reverse=True)[:TOP]
    return [[_where(f), s[1], round(s[2], 4), round(s[3], 4)] for f, s in rows]


def _write(folder, args, seconds, stats):
    shown = {k: v for k, v in args.items() if k != "hookContext"}
    entry = {"at": time.strftime("%Y-%m-%dT%H:%M:%S"), "mode": args.get("mode", "hook" if "hookContext" in args else "health"),
             "seconds": round(seconds, 3), "process": _process_seconds(), "peak_mb": _peak_mb(), "args": json.dumps(shown, default=str)[:ARGS_MAX],
             "total": _top(stats, 3), "own": _top(stats, 2)}
    path = os.path.join(folder, LOG)
    try:
        if os.path.exists(path) and os.path.getsize(path) > LOG_MAX:
            os.replace(path, path + ".1")
        with open(path, "a", encoding="utf-8") as f:
            f.write(json.dumps(entry) + "\n")
    except OSError:
        pass  # profiling never breaks a call
