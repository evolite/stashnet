"""Builds a Stash plugin's page script from its parts, so no hand-written file passes the line limit.

Stash loads one script for a page (the plugin's .yml: ui: javascript:). It's written as parts, split by area, in a
page/ folder next to it: one function's body cut in pieces, sharing its scope. They're joined as they are, in the
order page/parts.txt lists them (the first opens the function, the last closes it), under a first line saying the
file is built. Edit the parts, then build; commit both. With --check it changes nothing and fails when the built file
isn't what the parts make, so a plugin's CI catches a part changed without building. Standard library only.

  python3 kit/build_page.py stashnet/stashnet.js [--check]

page/parts.txt: one part's file name a line, in order; blank lines and lines starting with # are left out. The kit's
markers (kit/sync.py) are in one of the parts: sync that part, then build.
"""
import argparse
import difflib
import sys
from pathlib import Path

HEADER = "// Built by StashNet's kit/build_page.py from the parts in page/ (page/parts.txt): edit them, not this file.\n"


def parts(page):
    """The part files of the page folder `page`, in the order its parts.txt lists them."""
    listed = (page / "parts.txt").read_text(encoding="utf-8").split("\n")
    names = [line.strip() for line in listed if line.strip() and not line.strip().startswith("#")]
    if not names:
        sys.exit(f"{page / 'parts.txt'}: lists no parts")
    return [page / name for name in names]


def built(target):
    """The text the page script `target` is built to: the header, then its parts as they are."""
    return HEADER + "".join(part.read_text(encoding="utf-8") for part in parts(Path(target).parent / "page"))


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("target", help="the page script Stash loads, e.g. stashnet/stashnet.js; its parts are in page/")
    parser.add_argument("--check", action="store_true", help="change nothing; fail when the file isn't built from its parts")
    args = parser.parse_args()
    target = Path(args.target)
    new = built(target)
    now = target.read_text(encoding="utf-8") if target.exists() else ""
    if now == new:
        print(f"{target} is built from its parts")
    elif args.check:
        sys.stdout.writelines(difflib.unified_diff(now.splitlines(True), new.splitlines(True), str(target), "parts", n=1))
        sys.exit(f"\n{target} isn't what its parts in page/ make. Edit the parts, not it, then run "
                 f"kit/build_page.py {target}.")
    else:
        target.write_text(new, encoding="utf-8", newline="")
        print(f"built {target}")


if __name__ == "__main__":
    main()
