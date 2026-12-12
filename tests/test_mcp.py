"""Offline test of mcp.py, StashNet for AI apps: a fake Stash over HTTP, and mcp.py run as an AI app runs it, over a
pipe. Run: python3 tests/test_mcp.py (standard library only)."""
import http.server, json, os, subprocess, sys, tempfile, threading

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "stashnet"))
import mcp  # noqa: E402

def check(c, m): print(("PASS " if c else "FAIL ") + m); assert c, m

SETTINGS, CALLS, HEADERS = {"mcp": True}, [], []
ALL = ["identify", "search", "similar", "for_you", "duplicates", "health"]
STATE = {"status": 200, "capabilities": ALL,
         "api": 1, "lookups": True}
HEALTH = lambda: {"api": STATE["api"], "version": "0.16.0", "capabilities": STATE["capabilities"],  # noqa: E731
                  "ml_url": "http://immich-ml:3003",
                  "faces": {"problem": None, "performers": 12, "learned": 340, "people": 5000, "built_at": 0,
                            "external": [{"site": "stashdb.org", "name": "StashDB (female)", "performers": 4660}]},
                  "search": {"problem": "index_empty", "model": "ViT-B-32", "pictures": 0, "marker": 0, "image": 0,
                             "scene": 0, "built_at": None, "task_error": None}}
SCENES = {"123": {"id": "123", "title": "Beach day", "date": "2021-05-02", "studio": {"name": "Sun"},
                  "performers": [{"name": "Ann"}, {"name": "Bea"}], "tags": [{"name": f"t{i}"} for i in range(10)],
                  "files": [{"basename": "beach.mp4", "duration": 1830.4}]},
          "9": {"id": "9", "title": "", "date": None, "studio": None, "performers": [], "tags": [],
                "files": [{"basename": "untitled.mp4", "duration": 60}]}}
IMAGES = {"45": {"id": "45", "title": "", "date": None, "studio": None, "performers": [], "tags": [],
                 "visual_files": [{"basename": "clip45.mp4", "duration": 12.0}]}}
MARKERS = {"7": {"id": "7", "title": "", "seconds": 200.0, "primary_tag": {"name": "Kiss"}, "tags": [],
                 "scene": {"id": "123", "title": "Beach day", "date": "2021-05-02", "studio": {"name": "Sun"},
                           "performers": [{"name": "Ann"}], "files": []}}}

def plugin(a):
    mode = a["mode"]
    if mode == "health":
        return HEALTH()
    if mode == "search":
        if a["text"] == "nothing":
            return {"problem": None, "results": []}
        if a["text"] == "broken":
            return {"problem": "ml_unreachable", "results": []}
        return {"problem": None, "results": [{"type": "scene", "id": "123", "score": 0.3125, "at": 312},
                                             {"type": "marker", "id": "7", "score": 0.3, "at": 200},
                                             {"type": "image", "id": "45", "score": 0.29, "at": 3}]}
    if mode in ("similar", "for_you"):
        return {"problem": None, "results": [{"type": "image", "id": "45", "score": 0.5}]}
    if mode == "identify":
        return {"problem": None, "frames": 8, "faces": [{"box": [0, 0, 9, 9], "matches": [
            {"id": "12", "name": "Ann", "score": 0.61, "local": True, "disambiguation": ""},
            {"id": "person:stashdb.org:x", "name": "Bea", "score": 0.42, "local": False, "disambiguation": "II",
             "stash_ids": [{"endpoint": "https://stashdb.org/graphql", "stash_id": "x"}]}]}]}
    if mode == "duplicates":
        if a.get("item"):
            return {"problem": None, "copies": [], "cut_of": [{"type": "scene", "id": "123", "at": 23.5}],
                    "cuts": [], "markers": [{"type": "marker", "id": "7"}]}
        return {"problem": None, "groups": [{"keep": {"type": "scene", "id": "123"},
                                             "copies": [{"type": "image", "id": "45"}],
                                             "cuts": [{"type": "scene", "id": "9", "at": 12.5}], "markers": []}] * 3}
    raise AssertionError(mode)

class Fake(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        HEADERS.append(self.headers.get("ApiKey"))
        if STATE["status"] != 200:
            self.send_response(STATE["status"]); self.end_headers(); return
        q, v = body["query"], body.get("variables") or {}
        if "runPluginOperation" in q:
            CALLS.append(v["a"]); data = {"runPluginOperation": plugin(v["a"])}
        elif "configuration" in q:
            data = {"configuration": {"plugins": {"stashnet": dict(SETTINGS)} if SETTINGS is not None else {}}}
        elif not STATE["lookups"]:
            out = json.dumps({"errors": [{"message": "Unknown argument ids"}]}).encode()
            self.send_response(200); self.end_headers(); self.wfile.write(out); return
        elif "findScenes" in q:
            data = {"findScenes": {"scenes": [SCENES[i] for i in v["ids"] if i in SCENES]}}
        elif "findImages" in q:
            data = {"findImages": {"images": [IMAGES[i] for i in v["ids"] if i in IMAGES]}}
        elif "findSceneMarkers" in q:
            data = {"findSceneMarkers": {"scene_markers": [MARKERS[i] for i in v["ids"] if i in MARKERS]}}
        else:
            raise AssertionError(q)
        out = json.dumps({"data": data}).encode()
        self.send_response(200); self.send_header("Content-Type", "application/json"); self.end_headers()
        self.wfile.write(out)

httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Fake)
threading.Thread(target=httpd.serve_forever, daemon=True).start()
URL = f"http://127.0.0.1:{httpd.server_address[1]}"

# ---- the parts ----
check(mcp.parse_item("http://localhost:9999/scenes/123?t=312") == {"type": "scene", "id": "123", "at": 312.0},
      "a Stash link to a moment becomes an item")
check(mcp.parse_item("marker:7") == {"type": "marker", "id": "7"} and
      mcp.parse_item("scene:5@12.5") == {"type": "scene", "id": "5", "at": 12.5} and
      mcp.parse_item("Image 45") == {"type": "image", "id": "45"}, "scene:5@12.5, marker:7 and 'Image 45' too")
check(mcp.parse_item({"type": "scene", "id": 3}) == {"type": "scene", "id": "3"}, "and {type, id}")
for bad in ("", "http://localhost:9999/performers/3", {"type": "studio", "id": "1"}):
    try:
        mcp.parse_item(bad); check(False, f"{bad!r} is refused")
    except mcp.ToolError as e:
        check("scene:123" in str(e), f"{bad!r} is refused with how to say it")
check(mcp.clock(65) == "1:05" and mcp.clock(3725.4) == "1:02:05", "times read as m:ss and h:mm:ss")
cfg = tempfile.mkdtemp()
open(os.path.join(cfg, "config.yml"), "w").write('host: 0.0.0.0\nport: 9998\napi_key: "abc.def"\nother: 1\n')
check(mcp.read_config(os.path.join(cfg, "config.yml")) == {"api_key": "abc.def", "host": "0.0.0.0", "port": "9998",
                                                          "dir": cfg}, "config.yml gives the key, host, port, folder")
data = os.path.join(cfg, "stashnet"); os.makedirs(data)
mcp.remember_client(data, {"name": "claude-ai", "title": "Claude", "version": "1.2"})
mcp.remember_client(data, {"name": "claude-code", "version": "2"})
mcp.remember_client(os.path.join(cfg, "missing"), {"name": "x"})  # no data folder: nothing, no error
seen = json.load(open(os.path.join(data, "mcp.json")))["clients"]
check(set(seen) == {"Claude", "claude-code"} and seen["Claude"]["version"] == "1.2" and seen["Claude"]["at"] > 0,
      "each AI app that connects is noted, by its title")
check(isinstance(mcp.read_config(os.path.join(cfg, "missing.yml")), dict), "a missing config.yml isn't an error")
names = [t["name"] for t, _ in mcp.TOOLS]
check(names == ["search_library", "find_similar", "who_is_this", "recommend", "find_duplicates", "status"],
      "friendly tool names")
check(all(t["annotations"]["readOnlyHint"] and not t["annotations"]["destructiveHint"] for t, _ in mcp.TOOLS),
      "every tool is marked read-only")

# ---- over a pipe, as an AI app runs it ----
proc = subprocess.Popen([sys.executable, os.path.join(ROOT, "stashnet", "mcp.py"), "--url", URL, "--api-key", "k1"],
                        stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
def send(msg):
    proc.stdin.write((json.dumps(msg) + "\n").encode()); proc.stdin.flush()
def rpc(method, params=None, mid=[0]):
    mid[0] += 1
    send({"jsonrpc": "2.0", "id": mid[0], "method": method, **({"params": params} if params is not None else {})})
    line = proc.stdout.readline()
    answer = json.loads(line)
    check(answer.get("id") == mid[0], f"{method}: one answer, with its id")
    return answer
def call(name, **args):
    result = rpc("tools/call", {"name": name, "arguments": args})["result"]
    return result["content"][0]["text"], result["isError"]

init = rpc("initialize", {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "t"}})["result"]
check(init["protocolVersion"] == "2025-06-18" and "tools" in init["capabilities"], "initialize: the client's version")
check(init["serverInfo"]["version"] == mcp.plugin_version() != "0", "the server's version is the plugin's")
check(rpc("initialize", {"protocolVersion": "1999-01-01"})["result"]["protocolVersion"] == mcp.PROTOCOLS[0],
      "an unknown version gets the newest")
send({"jsonrpc": "2.0", "method": "notifications/initialized"})  # no answer to a notification
check(rpc("ping")["result"] == {}, "ping (and the notification got no answer)")
listed = [t["name"] for t in rpc("tools/list")["result"]["tools"]]
check(listed == names, "all tools listed when it's on")
check(HEADERS[-1] == "k1", "the API key goes to Stash")

text, failed = call("search_library", text="red dress", limit=3)
check(not failed and CALLS[-1] == {"mode": "search", "text": "red dress", "limit": 3}, "search_library → search")
lines = text.splitlines()
check(lines[0] == 'Looks like "red dress", best first (3):', "results are counted")
check(lines[1].startswith('1. scene:123@312 · "Beach day" · at 5:12 · date 2021-05-02 · studio Sun · with Ann, Bea')
      and "t7 …" in lines[1] and "length 30:30" in lines[1] and "match 0.31" in lines[1]
      and lines[1].endswith(f"{URL}/scenes/123?t=312"), "a scene: title, moment, who, tags capped, link to the second")
check('marker:7 · "Kiss" · in scene:123 "Beach day" at 3:20' in lines[2] and lines[2].endswith("/scenes/123?t=200"),
      "a marker: its tag, its scene and the link to its second")
check('image:45 · "clip45.mp4" · at 0:03' in lines[3] and "length 0:12" in lines[3] and lines[3].endswith("/images/45"),
      "an untitled clip reads as its file name")
text, failed = call("search_library", text="red", types=["marker"], limit=500)
check(CALLS[-1] == {"mode": "search", "text": "red", "limit": 500, "types": ["marker"]}, "types pass, the limit too")
check(all("maximum" not in json.dumps(t["inputSchema"]) for t, _ in mcp.TOOLS), "no tool caps how many it returns")
check(call("search_library", text="nothing") == ('Looks like "nothing": nothing found.', False), "no results")
text, failed = call("search_library", text="broken")
check(failed and "ML server" in text, "a problem becomes a sentence, as a tool error")
text, failed = call("search_library", text="x", types=["performer"])
check(failed and "scene, image or marker" in text, "an unknown kind is explained")
text, failed = call("search_library", text=" ")
check(failed and "text" in text, "empty text is explained")

text, failed = call("find_similar", item="http://localhost:9999/scenes/123?t=312", types=["image"])
check(not failed and CALLS[-1] == {"mode": "similar", "item": {"type": "scene", "id": "123", "at": 312.0},
                                   "limit": 20, "types": ["image"]}, "find_similar → similar, link parsed")
check(text.startswith('Looks like scene:123@312 · "Beach day"'), "says what it's like")
text, failed = call("recommend", seed=4)
check(CALLS[-1] == {"mode": "for_you", "limit": 20, "seed": 4} and "Recommended" in text, "recommend → for_you")

text, failed = call("who_is_this", item="scene:123@312")
check(CALLS[-1] == {"mode": "identify", "item": {"type": "scene", "id": "123", "at": 312.0}, "limit": 3},
      "who_is_this → identify")
check("Read 8 frame(s). 1 face(s)" in text and "Face 1: Ann (performer:12, in your library, 0.61); "
      "Bea (II) (not in your library yet, on stashdb.org, 0.42)" in text, "faces read as names, local or not")
text, failed = call("who_is_this", item="marker:7")
check(failed and "scene:<id>@<seconds>" in text, "a marker is turned away with what to give")

text, failed = call("find_duplicates", item="image:45")
check(CALLS[-1] == {"mode": "duplicates", "item": {"type": "image", "id": "45"}}, "find_duplicates with an item")
check("This is a cut from" in text and 'scene:123@23 · "Beach day" · at 0:23' in text and "Markers of the same moment" in text,
      "how other items relate to it")
text, failed = call("find_duplicates", of=["image"], against=["scene"], limit=2)
check(CALLS[-1] == {"mode": "duplicates", "of": ["image"], "against": ["scene"]}, "of/against pass")
check(text.startswith("3 group(s) of duplicates, the first 2:") and "- cut, starting at 0:12 in the kept one" in text,
      "groups capped and read")

text, failed = call("status")
check(not failed and "StashNet 0.16.0 (API 1)" in text and "4660 people" in text
      and "Nothing is in the search index yet" in text, "status reads health, problems as sentences")
check(rpc("tools/call", {"name": "delete_everything"})["error"]["code"] == -32602, "an unknown tool is an error")
check(rpc("resources/list")["error"]["code"] == -32601, "an unknown method is an error")
proc.stdin.write(b"{not json\n"); proc.stdin.flush()
check(json.loads(proc.stdout.readline())["error"]["code"] == -32700, "a broken line is a parse error")

# lookups an older Stash can't do: items still read, as their ID and link
STATE["lookups"] = False
text, failed = call("search_library", text="red dress")
check(not failed and "1. scene:123@312 · at 5:12 · match 0.31" in text, "without lookups, items read as ID and link")
STATE["lookups"] = True

# capabilities: a tool for a mode StashNet doesn't have isn't listed, nor callable
STATE["capabilities"] = ["search", "health"]
check([t["name"] for t in rpc("tools/list")["result"]["tools"]] == ["search_library", "status"],
      "only the tools this StashNet can answer")
text, failed = call("find_duplicates")
check(failed and "update it" in text, "and the others say to update")
STATE["capabilities"] = ALL
STATE["api"] = 2
text, failed = call("status")
check(failed and "Update StashNet" in text, "another Plugin API is turned away")
STATE["api"] = 1

# the setting: off, or never set, lists only status, which says how to turn it on; nothing reaches StashNet
for settings in ({"mcp": False}, {}):
    SETTINGS.clear(); SETTINGS.update(settings); before = len(CALLS)
    check([t["name"] for t in rpc("tools/list")["result"]["tools"]] == ["status"], f"{settings}: only status")
    text, failed = call("search_library", text="red dress")
    check(failed and "Allow AI apps (MCP)" in text and len(CALLS) == before, f"{settings}: calls refused unasked")
SETTINGS["mcp"] = True
check(not call("search_library", text="red dress")[1], "on again: works without restarting")

# Stash away or locked
STATE["status"] = 401
text, failed = call("search_library", text="red dress")
check(failed and "STASH_API_KEY" in text, "a Stash with a login and no key says how to fix it")
STATE["status"] = 200
proc.stdin.close()
check(proc.wait(timeout=10) == 0, "it ends when the app closes the pipe")
check(proc.stdout.read() == b"", "nothing but answers on stdout")
err = proc.stderr.read().decode()
check(f"Stash at {URL}, with an API key" in err, "logs go to stderr")

down = subprocess.run([sys.executable, os.path.join(ROOT, "stashnet", "mcp.py"), "--url", "http://127.0.0.1:9"],
                      input=(json.dumps({"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                                         "params": {"name": "status", "arguments": {}}}) + "\n").encode(),
                      capture_output=True, timeout=30)
result = json.loads(down.stdout)["result"]
check(result["isError"] and "Can't reach Stash at http://127.0.0.1:9" in result["content"][0]["text"],
      "Stash not running: said plainly")
print("all passed")
