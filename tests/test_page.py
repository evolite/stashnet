"""The page script runs as Stash loads it: with a stand-in PluginApi, everything it does at load (its constants,
the feature list, the routes and patches it registers) has to run without an error. node --check only checks the
syntax; a constant used before it's defined passes that and stops the whole script in Stash."""
import os, shutil, subprocess, sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPT = os.path.join(ROOT, "stashnet", "stashnet.js")


def check(c, m): print(("PASS " if c else "FAIL ") + m); assert c, m


if not shutil.which("node"):
    print("SKIP node isn't installed")
    sys.exit(0)

RUN = r"""
const fs = require("fs"), vm = require("vm");
const registered = [];
const api = {
  React: { createElement: () => null, useState: (v) => [typeof v === "function" ? v() : v, () => {}],
           useEffect: () => {}, useRef: (v) => ({ current: v }), useCallback: (f) => f, useMemo: (f) => f(),
           createContext: (v) => ({ Provider: "Provider", value: v }), useContext: (c) => c.value,
           Fragment: "Fragment" },
  libraries: { ReactRouterDOM: { Link: () => null }, Bootstrap: {} },
  components: {},
  register: { route: (path) => registered.push("route " + path) },
  patch: { before: (name) => registered.push("patch " + name), after: (name) => registered.push("patch " + name),
           instead: (name) => registered.push("patch " + name) },
};
const window = { PluginApi: api, addEventListener() {}, removeEventListener() {}, dispatchEvent() {},
                 location: { pathname: "/" } };
const context = { window, document: { baseURI: "http://stash/", createElement: () => ({}) }, console, URL,
                  setTimeout, clearTimeout, fetch: async () => ({ json: async () => ({}) }), CustomEvent: class {} };
vm.runInNewContext(fs.readFileSync(process.argv[1], "utf8"), context);
console.log(JSON.stringify(registered));
"""
out = subprocess.run(["node", "-e", RUN, SCRIPT], capture_output=True, text=True, timeout=60)
check(out.returncode == 0, f"the page script runs at load without an error ({out.stderr.strip()[:300]})")
check("route /plugins/stashnet" in out.stdout, f"it registers the StashNet page ({out.stdout.strip()[:200]})")
