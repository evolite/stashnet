"""Copies the tool-page kit (tool-kit.js and tool-kit.css, next to this file) into a Stash plugin's own JS and CSS,
between its stash-tool-kit markers, with `kit-` and `--kit-` swapped for the plugin's prefixes. With --check it changes
nothing and fails when a copy isn't what the kit makes, so a plugin's CI catches a kit that moved on.

  python3 kit/sync.py --js stashnet/stashnet.js --css stashnet/stashnet.css --prefix stashnet --var sn [--check]

The markers, which must be in the plugin's files already (the kit goes inside the plugin's own function, after it
sets api, PLUGIN and DOCS):
  JS   // stash-tool-kit: start ... // stash-tool-kit: end
  CSS  /* stash-tool-kit: start ... */ ... /* stash-tool-kit: end */
"""
import argparse
import difflib
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
NOTE = "kit/tool-kit.{} of the StashNet repo, copied by kit/sync.py: edit it there, not here"
MARKERS = {
    "js": ("  // stash-tool-kit: start ({})".format(NOTE.format("js")), "  // stash-tool-kit: end"),
    "css": ("/* stash-tool-kit: start ({}) */".format(NOTE.format("css")), "/* stash-tool-kit: end */"),
}


def body(kind):
    """The kit's code without its opening comment, which is about the kit itself."""
    lines = (HERE / f"tool-kit.{kind}").read_text().split("\n")
    if kind == "js":
        while lines and lines[0].startswith("//"):
            lines.pop(0)
    else:
        end = next(i for i, line in enumerate(lines) if line.rstrip().endswith("*/"))
        lines = lines[end + 1:]
    return "\n".join(lines).strip("\n")


def prefixed(text, prefix, var):
    text = re.sub(r"(?<![\w-])--kit-", f"--{var}-", text)
    return re.sub(r"(?<![\w-])kit-", f"{prefix}-", text)


def synced(path, kind, prefix, var):
    """(the file's text now, its text with the kit copied in)."""
    text = Path(path).read_text()
    start, end = MARKERS[kind]
    starts = [i for i, line in enumerate(text.split("\n")) if line.strip().startswith(start.strip().split(" (")[0])]
    if len(starts) != 1 or text.count(end.strip()) != 1:
        sys.exit(f"{path}: needs one '{start.strip().split(' (')[0]}' and one '{end.strip()}' line")
    lines = text.split("\n")
    a = starts[0]
    b = next(i for i, line in enumerate(lines) if line.strip() == end.strip())
    new = lines[:a] + [start, prefixed(body(kind), prefix, var), end] + lines[b + 1:]
    return text, "\n".join(new)


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--js", required=True)
    parser.add_argument("--css", required=True)
    parser.add_argument("--prefix", required=True, help="the plugin's class and storage prefix, e.g. stashnet")
    parser.add_argument("--var", required=True, help="its CSS variable prefix, e.g. sn for --sn-*")
    parser.add_argument("--check", action="store_true", help="change nothing; fail when a copy differs from the kit")
    args = parser.parse_args()
    stale = []
    for path, kind in ((args.js, "js"), (args.css, "css")):
        now, new = synced(path, kind, args.prefix, args.var)
        if now == new:
            continue
        if args.check:
            stale.append(path)
            sys.stdout.writelines(difflib.unified_diff(now.splitlines(True), new.splitlines(True), path, "kit", n=1))
        else:
            Path(path).write_text(new)
            print(f"{path}: kit copied in")
    if stale:
        sys.exit(f"\nNot the kit's code: {', '.join(stale)}. Run kit/sync.py without --check, from the StashNet repo's kit.")
    if args.check:
        print("the kit copies are up to date")


if __name__ == "__main__":
    main()
