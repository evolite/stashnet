"""Fails when a hand-written source file of a Stash plugin grows past its line limit.

Run from a plugin repo's root: python <stashnet>/kit/file_limits.py [file-limits.json]. The JSON holds
  limit: the most lines a file may have (1,000),
  skip:  paths or folders (ending in /) that aren't checked: built files, legacy code,
  over:  {path: lines} of the files already over the limit, each at most that long. A listed file may never grow,
         and when it shrinks its number has to come down with it, so the list only ever gets shorter.
Every file git tracks with a source extension is checked. Standard library only, so any plugin's CI can run it.
"""
import json
import subprocess
import sys
from pathlib import Path

EXTENSIONS = (".py", ".js", ".mjs", ".cjs", ".ts", ".tsx", ".css")


def lines(path):
    with open(path, encoding="utf-8", errors="replace") as f:
        return sum(1 for _ in f)


def skipped(path, skip):
    return any(path == s or (s.endswith("/") and path.startswith(s)) for s in skip)


def main():
    config_path = Path(sys.argv[1] if len(sys.argv) > 1 else "file-limits.json")
    config = json.loads(config_path.read_text(encoding="utf-8"))
    limit, skip, over = config.get("limit", 1000), config.get("skip", []), config.get("over", {})
    tracked = subprocess.run(["git", "ls-files"], capture_output=True, text=True, check=True).stdout.split("\n")
    files = [p for p in tracked if p.endswith(EXTENSIONS) and not skipped(p, skip)]
    problems = []
    for path in files:
        n, allowed = lines(path), over.get(path)
        if allowed is None and n > limit:
            problems.append(f"{path}: {n} lines, over {limit}. Split its largest feature out into its own file first.")
        elif allowed is not None and n > allowed:
            problems.append(f"{path}: {n} lines, more than the {allowed} it may have. It may only shrink: split a "
                            "feature out before adding to it.")
        elif allowed is not None and n <= limit:
            problems.append(f"{path}: {n} lines, under {limit} now. Take it out of 'over' in {config_path}.")
        elif allowed is not None and n < allowed:
            problems.append(f"{path}: {n} lines, fewer than its {allowed}. Lower it to {n} in {config_path}.")
    gone = [p for p in over if p not in files]
    problems += [f"{p}: listed in 'over' but not a checked file. Take it out of {config_path}." for p in gone]
    if problems:
        sys.exit("\n".join(problems))
    print(f"every source file is within {limit} lines ({len(over)} older ones held at their size)")


if __name__ == "__main__":
    main()
