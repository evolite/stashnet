"""Copies the kit next to this file into a Stash plugin's own files, between its markers:
- the tool-page kit (tool-kit.js and tool-kit.css), with `kit-` and `--kit-` swapped for the plugin's prefixes;
- the StashNet client (stashnet-client.js), as it is, for any plugin that asks StashNet.
With --check it changes nothing and fails when a copy isn't what the kit makes, so a plugin's CI catches a kit that
moved on.

  python3 kit/sync.py --js stashnet/page/core.js --css stashnet/stashnet.css --prefix stashnet --var sn \
      --client stashnet/page/core.js [--check]
  python3 kit/sync.py --client page/stashnet.mjs --check      (the client only)

A page built from parts (kit/build_page.py) has the markers in one part: sync that part, then build the page.

The markers, which must be in the plugin's files already (inside the plugin's own function; the tool-page kit after
it sets api, PLUGIN and DOCS):
  JS   // stash-tool-kit: start ... // stash-tool-kit: end
  CSS  /* stash-tool-kit: start ... */ ... /* stash-tool-kit: end */
  JS   // stashnet-client: start ... // stashnet-client: end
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
    "client": ("  // stashnet-client: start (kit/stashnet-client.js of the StashNet repo, copied by kit/sync.py: edit it "
               "there, not here)", "  // stashnet-client: end"),
}
SOURCES = {"js": "tool-kit.js", "css": "tool-kit.css", "client": "stashnet-client.js"}


def body(kind):
    """The kit's code without its opening comment, which is about the kit itself."""
    lines = (HERE / SOURCES[kind]).read_text(encoding="utf-8").split("\n")
    if kind != "css":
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
    text = Path(path).read_text(encoding="utf-8")
    start, end = MARKERS[kind]
    starts = [i for i, line in enumerate(text.split("\n")) if line.strip().startswith(start.strip().split(" (")[0])]
    if len(starts) != 1 or text.count(end.strip()) != 1:
        sys.exit(f"{path}: needs one '{start.strip().split(' (')[0]}' and one '{end.strip()}' line")
    lines = text.split("\n")
    a = starts[0]
    b = next(i for i, line in enumerate(lines) if line.strip() == end.strip())
    code = body(kind) if kind == "client" else prefixed(body(kind), prefix, var)
    new = lines[:a] + [start, code, end] + lines[b + 1:]
    return text, "\n".join(new)


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--js", help="the plugin's JS, for the tool-page kit")
    parser.add_argument("--css", help="the plugin's CSS, for the tool-page kit")
    parser.add_argument("--prefix", help="the plugin's class and storage prefix, e.g. stashnet")
    parser.add_argument("--var", help="its CSS variable prefix, e.g. sn for --sn-*")
    parser.add_argument("--client", help="the JS file to copy the StashNet client into")
    parser.add_argument("--check", action="store_true", help="change nothing; fail when a copy differs from the kit")
    args = parser.parse_args()
    kit = [args.js, args.css, args.prefix, args.var]
    if any(kit) and not all(kit):
        parser.error("the tool-page kit needs --js, --css, --prefix and --var")
    if not any(kit) and not args.client:
        parser.error("give the tool-page kit's files, --client, or both")
    parts = ([(args.js, "js"), (args.css, "css")] if all(kit) else []) + ([(args.client, "client")] if args.client else [])
    stale = []
    for path, kind in parts:
        now, new = synced(path, kind, args.prefix, args.var)
        if now == new:
            continue
        if args.check:
            stale.append(path)
            sys.stdout.writelines(difflib.unified_diff(now.splitlines(True), new.splitlines(True), path, "kit", n=1))
        else:
            Path(path).write_text(new, encoding="utf-8", newline="")
            print(f"{path}: kit copied in")
    if stale:
        sys.exit(f"\nNot the kit's code: {', '.join(stale)}. Run kit/sync.py without --check, from the StashNet repo's kit.")
    if args.check:
        print("the kit copies are up to date")


if __name__ == "__main__":
    main()
