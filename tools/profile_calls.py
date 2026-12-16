"""StashNet's call profiler (stashnet/stashnet_profile.py) from the command line: turn it on or off, and read what it
logged. Standard library only.

    python3 tools/profile_calls.py on|off|status [--dir <stash config>/stashnet]
    python3 tools/profile_calls.py report [--mode identify] [--since 2026-12-15T20:00] [--last 200] [--top 10]
    python3 tools/profile_calls.py clear

report: per mode, how many calls, their seconds (median, 95th percentile, slowest), the seconds since the process
started (Python and imports too) and the peak memory; then, for each mode asked (or the slowest by total time),
the functions that took longest in those calls, on their own and with what they called, summed over the calls.
"""
import argparse
import collections
import json
import os
import statistics

FLAG = "profile.on"  # as stashnet_profile.py
LOG = "profile.jsonl"
# The dispatch every call goes through (main, answer, a mode's lambda, a task's wrapper): first in every "total" list
WRAPPERS = ("stashnet.py:", "stashnet_profile.py:")
# Time spent waiting, not working: on Stash, the ML server, a file lock, worker threads or a pause between retries
WAITS = ("time.sleep", "select.poll", "recv_into", "_socket.socket", "acquire", "select.select", "waitpid", "flock",
         "threading.py:", "_base.py:")  # the last two: waiting for worker threads, whose own work shows apart
DEFAULT_DIRS = (os.environ.get("STASHNET_DIR", ""), os.path.expanduser("~/.stash/stashnet"),
                os.path.expanduser("~/Services/containers/data/stash/stashnet"))


def data_dir(asked):
    if asked:
        return asked
    found = next((d for d in DEFAULT_DIRS if d and os.path.isdir(d)), None)
    if not found:
        raise SystemExit("StashNet's data folder not found: pass --dir <stash config>/stashnet")
    return found


def entries(folder, mode=None, since=None, last=None):
    """The logged calls, oldest first (the rotated log too), filtered."""
    rows = []
    for name in (LOG + ".1", LOG):
        path = os.path.join(folder, name)
        if not os.path.exists(path):
            continue
        with open(path, encoding="utf-8") as f:
            for line in f:
                try:
                    row = json.loads(line)
                except ValueError:
                    continue  # a line cut short by a full disk or a killed call
                if (mode is None or row.get("mode") == mode) and (since is None or row.get("at", "") >= since):
                    rows.append(row)
    return rows[-last:] if last else rows


def p95(values):
    values = sorted(values)
    return values[min(len(values) - 1, int(round(0.95 * (len(values) - 1))))]


def summary(rows):
    """[(mode, calls, median s, p95 s, max s, median process s, max peak MB, total s)], most total time first."""
    by_mode = collections.defaultdict(list)
    for row in rows:
        by_mode[row.get("mode", "?")].append(row)
    out = []
    for mode, calls in by_mode.items():
        secs = [c["seconds"] for c in calls]
        procs = [c["process"] for c in calls if c.get("process") is not None]
        peaks = [c["peak_mb"] for c in calls if c.get("peak_mb") is not None]
        out.append((mode, len(calls), statistics.median(secs), p95(secs), max(secs),
                    statistics.median(procs) if procs else None, max(peaks) if peaks else None, sum(secs)))
    return sorted(out, key=lambda r: -r[7])


def hot_functions(rows, key, top):
    """Functions summed over `rows`' `key` lists ("own" or "total"): [(where, calls, seconds, in how many calls)].
    Each call logs only its slowest functions, so a function is counted where it made a call's list."""
    seconds, calls, seen = collections.Counter(), collections.Counter(), collections.Counter()
    column = 2 if key == "own" else 3
    for row in rows:
        for entry in row.get(key) or []:
            if key == "total" and entry[0].startswith(WRAPPERS):
                continue
            seconds[entry[0]] += entry[column]
            calls[entry[0]] += entry[1]
            seen[entry[0]] += 1
    return [(where, calls[where], s, seen[where]) for where, s in seconds.most_common(top)]


def fmt(value, digits=2):
    return "-" if value is None else f"{value:.{digits}f}"


def report(folder, mode, since, last, top):
    rows = entries(folder, mode, since, last)
    if not rows:
        print(f"nothing logged in {folder}" + (f" for {mode}" if mode else "") + (f" since {since}" if since else ""))
        return
    print(f"{len(rows)} calls, {rows[0]['at']} to {rows[-1]['at']}  ({folder})\n")
    print(f"{'mode':16} {'calls':>6} {'median':>8} {'p95':>8} {'max':>8} {'process':>8} {'peak MB':>8} {'total s':>8}")
    modes = summary(rows)
    for m, n, med, p, mx, proc, peak, total in modes:
        print(f"{m:16} {n:6} {med:8.3f} {p:8.3f} {mx:8.3f} {fmt(proc, 3):>8} {fmt(peak, 0):>8} {total:8.1f}")
    for m in [mode] if mode else [r[0] for r in modes[:3]]:
        chosen = [r for r in rows if r.get("mode") == m]
        for key, what in (("own", "on their own"), ("total", "with what they called")):
            print(f"\n{m}: longest {what}, summed over {len(chosen)} calls")
            for where, n, s, seen in hot_functions(chosen, key, top):
                wait = "  (waiting)" if any(w in where for w in WAITS) else ""
                print(f"  {s:9.3f} s {n:8} calls  in {seen:5} of them  {where}{wait}")


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("action", choices=("on", "off", "status", "report", "clear"))
    parser.add_argument("--dir", help="StashNet's data folder: <stash config>/stashnet")
    parser.add_argument("--mode")
    parser.add_argument("--since", help="ISO time, e.g. 2026-12-15T20:00")
    parser.add_argument("--last", type=int, help="only the last N calls (after --mode and --since)")
    parser.add_argument("--top", type=int, default=10)
    asked = parser.parse_args()
    folder = data_dir(asked.dir)
    flag, log = os.path.join(folder, FLAG), os.path.join(folder, LOG)
    if asked.action == "on":
        open(flag, "a").close()
        print(f"profiling on: every call adds a line to {log} (calls run a little slower; turn it off when done)")
    elif asked.action == "off":
        if os.path.exists(flag):
            os.remove(flag)
        print("profiling off")
    elif asked.action == "status":
        size = sum(os.path.getsize(p) for p in (log, log + ".1") if os.path.exists(p))
        print(f"profiling {'on' if os.path.exists(flag) else 'off'}; {size / 1e6:.1f} MB logged in {folder}")
    elif asked.action == "clear":
        for path in (log, log + ".1"):
            if os.path.exists(path):
                os.remove(path)
        print("log cleared")
    else:
        report(folder, asked.mode, asked.since, asked.last, asked.top)


if __name__ == "__main__":
    main()
