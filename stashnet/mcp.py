"""StashNet for AI apps: an MCP server that lets Claude Desktop, Claude Code or a local model's app use StashNet.

The AI app starts this file and talks to it over stdin/stdout (MCP's stdio transport: JSON-RPC, one message per
line; logs go to stderr, nothing else may reach stdout). Standard library only, so it runs on the Python that Stash
already has:
  docker exec -i stash python3 /root/.stash/plugins/stashnet/mcp.py   (Stash in Docker; the container's name)
  python3 <Stash's plugins folder>/stashnet/mcp.py                     (Stash installed directly)

It calls StashNet through Stash's GraphQL (runPluginOperation), as any plugin does, then looks up each result's
title, date, studio, performers and tags, so the model gets something it can talk about, with a link to the second.
It only reads. It's off until the "Allow AI apps (MCP)" plugin setting is on, and checks that on every call.

Where Stash is: --url or STASH_URL, else the host and port in Stash's config.yml, else http://localhost:9999.
The API key: --api-key or STASH_API_KEY, else api_key in config.yml (from --config or STASH_CONFIG, else the folders
above this file, where Stash keeps its plugins, else ~/.stash). A Stash without a login needs none.
"""

import argparse
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request

PLUGIN_ID = "stashnet"
HERE = os.path.dirname(os.path.abspath(__file__))
PROTOCOLS = ("2025-11-25", "2025-06-18", "2025-03-26", "2024-11-05")  # newest first; all of them work alike here
TYPES = ("scene", "image", "marker")
DEFAULT_LIMIT = 20  # the model chooses more when the task needs it; there is no cap
TAGS_SHOWN = 8

OFF = ("StashNet's access for AI apps is off. Turn on \"Allow AI apps (MCP)\" in Stash → Settings → Plugins → "
       "StashNet, then reconnect StashNet in this app.")
PROBLEMS = {
    "needs_numpy": "StashNet couldn't install numpy, which it needs (see Troubleshooting in StashNet's documentation).",
    "ml_unreachable": "The ML server (Immich ML or stashnet-ml) isn't running or can't be reached, so StashNet can't "
                      "read new pictures or words. Recommendations, duplicates and similar for indexed items still "
                      "work.",
    "faces_model": "The ML server can't run the face model; Tools → StashNet in Stash says why.",
    "search_model": "The ML server can't run the search model; Tools → StashNet in Stash says why.",
    "gallery_empty": "StashNet hasn't learned any faces yet. Run \"Update face gallery\" in Stash → Settings → Tasks.",
    "index_empty": "Nothing is in the search index yet. Run \"Update search index\" in Stash → Settings → Tasks.",
    "nothing_liked": "Recommendations need scenes or images you've rated or O-counted in the search index, and there "
                     "are none yet.",
    "unreadable": "No picture could be read from that item: it doesn't exist, or its file is missing or broken.",
    "not_indexed": "That item was added after the last search index update. Run \"Update search index\".",
    "not_video": "That item isn't a video (or has no file), so it has no duplicates.",
}

TYPES_SCHEMA = {"type": "array", "items": {"type": "string", "enum": list(TYPES)},
                "description": "Kinds of result: scene (a moment in a scene), image (a picture or a short clip), "
                               "marker. Default: all."}
LIMIT_SCHEMA = {"type": "integer", "minimum": 1, "default": DEFAULT_LIMIT,
                "description": "Most results to return, best first; no upper limit. Ask for as many as the task "
                               "needs (thousands to go through a whole library), knowing each result is a line "
                               "of text the model has to read."}
ITEM_SCHEMA = {"type": "string",
               "description": "A Stash link such as http://localhost:9999/scenes/123?t=312, or scene:123, image:45 "
                              "or marker:7, optionally with @seconds (scene:123@312). Results show items this way."}
TOOLS = [  # (MCP tool, StashNet mode it needs)
    ({"name": "search_library", "title": "Search the library",
      "description": "Find scenes, images, clips and markers that look like a description, from what's on screen "
                     "(no tags needed): \"red dress on a beach\", \"snowboarding\", \"cap and glasses\". Best match "
                     "first; scenes come with the second that matches best.",
      "inputSchema": {"type": "object", "required": ["text"], "properties": {
          "text": {"type": "string", "description": "What to look for, in plain words."},
          "types": TYPES_SCHEMA, "limit": LIMIT_SCHEMA}}}, "search"),
    ({"name": "find_similar", "title": "Find similar",
      "description": "Find scenes, images, clips and markers that look like an item (\"more like this\"). For a "
                     "scene, give the second to compare that moment, else the whole scene. Leaves out the item and "
                     "the rest of its scene.",
      "inputSchema": {"type": "object", "required": ["item"], "properties": {
          "item": ITEM_SCHEMA, "types": TYPES_SCHEMA, "limit": LIMIT_SCHEMA}}}, "similar"),
    ({"name": "who_is_this", "title": "Who's on screen",
      "description": "Who the faces in a scene or image are, from performers' learned faces and any face "
                     "databases added (StashDB, FansDB). For a scene, give the second to read the 12 seconds around "
                     "it, else the whole scene. Suggestions, best first, per face; people not in the library yet "
                     "are marked.",
      "inputSchema": {"type": "object", "required": ["item"], "properties": {
          "item": ITEM_SCHEMA,
          "limit": {"type": "integer", "minimum": 1, "default": 3,
                    "description": "Most suggestions per face."}}}}, "identify"),
    ({"name": "recommend", "title": "Recommend",
      "description": "Scenes, images, clips and markers that look like what the user has rated or O-counted, "
                     "leaving those out. A new sample each call; the same seed gives the same list again.",
      "inputSchema": {"type": "object", "properties": {
          "types": TYPES_SCHEMA, "limit": LIMIT_SCHEMA,
          "seed": {"type": "integer", "description": "Any integer, to get the same list again."}}}}, "for_you"),
    ({"name": "find_duplicates", "title": "Find duplicates",
      "description": "Videos in the library more than once: copies, shorter cuts (with where they start in the "
                     "longer one) and markers of the same moment. With an item: how other items relate to it "
                     "(\"do I have a longer version of this clip?\", \"which scene is this cut from?\"). Without "
                     "one: groups across the library, the best copy first. Images here are clips.",
      "inputSchema": {"type": "object", "properties": {
          "item": ITEM_SCHEMA,
          "of": {**TYPES_SCHEMA, "description": "Without an item: kinds to look for duplicates of (default: "
                                                "image, i.e. clips)."},
          "against": {**TYPES_SCHEMA, "description": "Kinds to compare with (default: the same as `of`, or the "
                                                     "item's own kind)."},
          "limit": {"type": "integer", "minimum": 1, "default": 10,
                    "description": "Without an item: most groups to return; no upper limit."}}}}, "duplicates"),
    ({"name": "status", "title": "StashNet status",
      "description": "Whether StashNet works and what it knows: the ML server, how many faces it has learned, "
                     "what's in the search index, and what's wrong if something isn't working.",
      "inputSchema": {"type": "object", "properties": {}}}, "health"),
]
for _tool, _mode in TOOLS:
    _tool["annotations"] = {"title": _tool["title"], "readOnlyHint": True, "destructiveHint": False,
                            "idempotentHint": _mode != "for_you", "openWorldHint": False}


class ToolError(Exception):
    """A message for the model: the call can't be answered, and why."""


def log(message):
    print(f"stashnet-mcp: {message}", file=sys.stderr, flush=True)


def plugin_version():
    try:
        with open(os.path.join(HERE, "stashnet.yml"), encoding="utf-8") as f:
            return (re.search(r"^version:\s*(\S+)", f.read(), re.M) or [None, "0"])[1]
    except OSError:
        return "0"


def read_config(path=None):
    """Stash's config.yml as {api_key, host, port} (only those keys, read without a YAML library) and `dir`, the
    folder it's in; {} if not found."""
    candidates = [path, os.environ.get("STASH_CONFIG")]
    folder = HERE
    for _ in range(4):  # <config>/plugins/stashnet/mcp.py, or one level deeper for plugins installed from a source
        folder = os.path.dirname(folder)
        candidates.append(os.path.join(folder, "config.yml"))
    candidates.append(os.path.join(os.path.expanduser("~"), ".stash", "config.yml"))
    for candidate in candidates:
        if candidate and os.path.isfile(os.path.expanduser(candidate)):
            with open(os.path.expanduser(candidate), encoding="utf-8") as f:
                text = f.read()
            found = {k: re.search(rf"^{k}:\s*[\"']?([^\"'\s#]+)", text, re.M) for k in ("api_key", "host", "port")}
            return {**{k: m.group(1) for k, m in found.items() if m},
                    "dir": os.path.dirname(os.path.abspath(os.path.expanduser(candidate)))}
    return {}


def remember_client(data_dir, info):
    """Note the AI app that connected in <data>/mcp.json, for Tools → StashNet ("Connected: Claude, 2 min ago").
    Best effort: a folder it can't write to only loses the note."""
    if not data_dir or not os.path.isdir(data_dir):
        return
    info = info if isinstance(info, dict) else {}
    name = str(info.get("title") or info.get("name") or "An AI app")[:80]
    path = os.path.join(data_dir, "mcp.json")
    try:
        try:
            with open(path, encoding="utf-8") as f:
                clients = json.load(f).get("clients") or {}
        except (OSError, ValueError, AttributeError):
            clients = {}
        clients[name] = {"version": str(info.get("version") or "")[:40], "at": int(time.time())}
        clients = dict(sorted(clients.items(), key=lambda c: -c[1].get("at", 0))[:10])
        with open(path + ".tmp", "w", encoding="utf-8") as f:
            json.dump({"clients": clients}, f)
        os.replace(path + ".tmp", path)
    except OSError as e:
        log(f"couldn't note the connection in {path}: {e}")


class Stash:
    def __init__(self, url, api_key=""):
        self.url = url.rstrip("/")
        self.headers = {"Content-Type": "application/json", **({"ApiKey": api_key} if api_key else {})}

    def query(self, query, variables=None, timeout=300):
        req = urllib.request.Request(f"{self.url}/graphql", headers=self.headers,
                                     data=json.dumps({"query": query, "variables": variables or {}}).encode())
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                body = json.load(resp)
        except urllib.error.HTTPError as e:
            if e.code in (401, 403):
                raise ToolError("Stash refused the connection: it has a login, and no API key was found. Set "
                                "STASH_API_KEY (Stash → Settings → Security → API Key) in this app's StashNet "
                                "settings.") from e
            raise ToolError(f"Stash answered with an error ({e.code}).") from e
        except (urllib.error.URLError, OSError) as e:
            raise ToolError(f"Can't reach Stash at {self.url}. Is it running? Set STASH_URL if it's elsewhere.") \
                from e
        if body.get("errors"):
            raise ToolError(body["errors"][0].get("message") or "Stash couldn't answer.")
        return body["data"]

    def settings(self):
        data = self.query(f'{{ configuration {{ plugins(include: ["{PLUGIN_ID}"]) }} }}', timeout=30)
        return ((data["configuration"]["plugins"] or {}).get(PLUGIN_ID)) or {}

    def ask(self, args):
        """One StashNet Plugin API call."""
        return self.query('mutation($a: Map) { runPluginOperation(plugin_id: "stashnet", args: $a) }',
                          {"a": args})["runPluginOperation"] or {}


# ---- items and how they read ----

def parse_item(value):
    """{type, id, at?} from a Stash link, "scene:123@312", or {type, id, at}."""
    if isinstance(value, dict):
        item = {k: value[k] for k in ("type", "id", "at") if value.get(k) is not None}
        if item.get("type") in TYPES and str(item.get("id", "")).isdigit():
            return {**item, "id": str(item["id"])}
        value = ""
    text = str(value or "")
    m = re.search(r"\b(scene|image|marker)s?\b\W{0,3}(\d+)", text, re.I)
    if not m:
        raise ToolError("Give the item as a Stash link (…/scenes/123?t=312) or as scene:123, image:45 or marker:7, "
                        "optionally with @seconds.")
    item = {"type": m.group(1).lower(), "id": m.group(2)}
    t = re.search(r"(?:[?&]t=|@)(\d+(?:\.\d+)?)", text)
    if t:
        item["at"] = float(t.group(1))
    return item


def clock(seconds):
    s = int(float(seconds))  # down, like the ?t= in links
    h, rest = divmod(s, 3600)
    return f"{h}:{rest // 60:02d}:{rest % 60:02d}" if h else f"{rest // 60}:{rest % 60:02d}"


def names(things):
    return [t["name"] for t in things or [] if t and t.get("name")]


LOOKUPS = {
    "scene": ("findScenes", "scenes", "id title date studio { name } performers { name } tags { name } "
                                      "files { basename duration }"),
    "image": ("findImages", "images", "id title date studio { name } performers { name } tags { name } "
                                      "visual_files { ... on ImageFile { basename } ... on VideoFile { basename "
                                      "duration } }"),
    "marker": ("findSceneMarkers", "scene_markers", "id title seconds primary_tag { name } tags { name } "
                                                    "scene { id title date studio { name } performers { name } "
                                                    "files { basename } }"),
}


def look_up(stash, items):
    """{(type, id): Stash's details} for the items, one query per kind. An older Stash that can't look items up by
    ID leaves them out, and items then read as their ID."""
    details = {}
    for kind, (field, key, fields) in LOOKUPS.items():
        ids = sorted({str(i["id"]) for i in items if i and i.get("type") == kind and i.get("id") is not None})
        if not ids:
            continue
        try:
            found = stash.query(f"query($ids: [ID!]) {{ {field}(ids: $ids, filter: {{per_page: -1}}) {{ {key} "
                                f"{{ {fields} }} }} }}", {"ids": ids}, timeout=60)[field][key]
        except ToolError as e:
            log(f"couldn't look up {kind}s: {e}")
            continue
        details.update({(kind, str(d["id"])): d for d in found or []})
    return details


def title_of(d):
    files = d.get("files") or d.get("visual_files") or []
    return d.get("title") or (files[0].get("basename") if files and files[0] else "") or ""


def describe(stash, item, d, score=None):
    """One line about an item: what it is, when, who, tags, where it matches, and its link."""
    kind, item_id, at = item.get("type"), str(item.get("id")), item.get("at")
    d = d or {}
    ref = f"{kind}:{item_id}" + (f"@{int(at)}" if at is not None and kind == "scene" else "")
    parts = [ref]
    if kind == "marker":
        scene = d.get("scene") or {}
        name = d.get("title") or (d.get("primary_tag") or {}).get("name") or ""
        if name:
            parts.append(f'"{name}"')
        at = d.get("seconds") if d.get("seconds") is not None else at
        if scene:
            parts.append(f'in scene:{scene["id"]} "{title_of(scene)}"' + (f" at {clock(at)}" if at is not None
                                                                           else ""))
        context = scene
    else:
        if title_of(d):
            parts.append(f'"{title_of(d)}"')
        if at is not None:
            parts.append(f"at {clock(at)}")
        context = d
    for label, value in (("date", context.get("date")), ("studio", (context.get("studio") or {}).get("name")),
                         ("with", ", ".join(names(context.get("performers"))))):
        if value:
            parts.append(f"{label} {value}")
    tags = names(d.get("tags"))
    primary = (d.get("primary_tag") or {}).get("name")
    tags = ([primary] if primary and primary not in tags and primary != d.get("title") else []) + tags
    if tags:
        parts.append("tags " + ", ".join(tags[:TAGS_SHOWN]) + (" …" if len(tags) > TAGS_SHOWN else ""))
    durations = [f.get("duration") for f in (d.get("files") or d.get("visual_files") or []) if f and f.get("duration")]
    if durations:
        parts.append(f"length {clock(durations[0])}")
    if score is not None:
        parts.append(f"match {score:.2f}")
    if kind == "marker" and (d.get("scene") or {}).get("id"):
        link = f"{stash.url}/scenes/{d['scene']['id']}" + (f"?t={int(at)}" if at is not None else "")
    elif kind == "scene":
        link = f"{stash.url}/scenes/{item_id}" + (f"?t={int(at)}" if at is not None else "")
    elif kind == "image":
        link = f"{stash.url}/images/{item_id}"
    else:  # a marker that couldn't be looked up has no page of its own
        link = ""
    return " · ".join(parts + ([link] if link else []))


def problem_text(problem):
    return PROBLEMS.get(problem) or f"StashNet couldn't answer ({problem})."


# ---- tools ----

def limit_of(args, default=DEFAULT_LIMIT):
    try:
        return max(1, int(args.get("limit") or default))
    except (TypeError, ValueError):
        return default


def types_of(args, key="types"):
    kinds = args.get(key)
    if kinds is None:
        return None
    kinds = [kinds] if isinstance(kinds, str) else list(kinds)
    wrong = [k for k in kinds if k not in TYPES]
    if wrong:
        raise ToolError(f"Unknown kind {wrong[0]!r}: use scene, image or marker.")
    return kinds or None


def results_text(stash, answer, heading, limit):
    if answer.get("problem"):
        raise ToolError(problem_text(answer["problem"]))
    results = (answer.get("results") or [])[:limit]
    if not results:
        return f"{heading}: nothing found."
    details = look_up(stash, results)
    lines = [f"{heading}, best first ({len(results)}):"]
    lines += [f"{n}. " + describe(stash, r, details.get((r.get("type"), str(r.get("id")))), r.get("score"))
              for n, r in enumerate(results, 1)]
    return "\n".join(lines)


def tool_search(stash, args):
    text = str(args.get("text") or "").strip()
    if not text:
        raise ToolError("Say what to look for in `text`.")
    limit = limit_of(args)
    answer = stash.ask({"mode": "search", "text": text, "limit": limit,
                        **({"types": types_of(args)} if types_of(args) else {})})
    return results_text(stash, answer, f'Looks like "{text}"', limit)


def tool_similar(stash, args):
    item, limit = parse_item(args.get("item")), limit_of(args)
    answer = stash.ask({"mode": "similar", "item": item, "limit": limit,
                        **({"types": types_of(args)} if types_of(args) else {})})
    source = describe(stash, item, look_up(stash, [item]).get((item["type"], item["id"])))
    return results_text(stash, answer, f"Looks like {source}", limit)


def tool_recommend(stash, args):
    limit = limit_of(args)
    request = {"mode": "for_you", "limit": limit, **({"types": types_of(args)} if types_of(args) else {})}
    if args.get("seed") is not None:
        request["seed"] = int(args["seed"])
    return results_text(stash, stash.ask(request), "Recommended from what you like", limit)


def tool_who(stash, args):
    item = parse_item(args.get("item"))
    if item["type"] == "marker":
        raise ToolError("Give the marker's scene with the second instead, as scene:<id>@<seconds>.")
    per_face = limit_of(args, 3)
    answer = stash.ask({"mode": "identify", "item": item, "limit": per_face})
    if answer.get("problem"):
        raise ToolError(problem_text(answer["problem"]))
    header = describe(stash, item, look_up(stash, [item]).get((item["type"], item["id"])))
    faces = answer.get("faces") or []
    if not any(f.get("matches") for f in faces):
        return f"{header}\nNo one recognised in {answer.get('frames') or 0} frame(s)."
    whole = len(faces) == 1 and not faces[0].get("box")
    lines = [header, f"Read {answer.get('frames') or 0} frame(s). " + (
        "Across all of them:" if whole else f"{len(faces)} face(s), largest first:")]
    for n, f in enumerate(faces, 1):
        suggestions = []
        for m in f.get("matches") or []:
            name = m.get("name") or "?"
            if m.get("disambiguation"):
                name += f" ({m['disambiguation']})"
            if m.get("local"):
                where = f"performer:{m['id']}, in your library"
            else:
                sites = sorted({re.sub(r"^https?://([^/]+).*$", r"\1", s.get("endpoint") or "")
                                for s in m.get("stash_ids") or [] if s.get("endpoint")})
                where = "not in your library yet" + (f", on {', '.join(sites)}" if sites else "")
            suggestions.append(f"{name} ({where}, {float(m.get('score') or 0):.2f})")
        lines.append(("" if whole else f"Face {n}: ") + ("; ".join(suggestions) or "no suggestion"))
    return "\n".join(lines)


def tool_duplicates(stash, args):
    request = {"mode": "duplicates"}
    for key in ("of", "against"):
        if types_of(args, key):
            request[key] = types_of(args, key)
    if args.get("item"):
        item = parse_item(args["item"])
        request["item"] = item
        request.pop("of", None)
        answer = stash.ask(request)
        if answer.get("problem"):
            raise ToolError(problem_text(answer["problem"]))
        everything = [item] + [x for k in ("copies", "cut_of", "cuts", "markers") for x in answer.get(k) or []]
        details = look_up(stash, everything)
        line = lambda x: describe(stash, x, details.get((x.get("type"), str(x.get("id")))))  # noqa: E731
        lines = [line(item)]
        for key, label in (("copies", "Copies (about the same length)"),
                           ("cut_of", "This is a cut from (starting at the time shown)"),
                           ("cuts", "Cuts of this (starting at the time shown)"),
                           ("markers", "Markers of the same moment")):
            if answer.get(key):
                lines.append(f"{label}:")
                lines += [f"- {line(x)}" for x in answer[key]]
        return "\n".join(lines) if len(lines) > 1 else lines[0] + "\nNo duplicates found."
    answer = stash.ask(request)
    if answer.get("problem"):
        raise ToolError(problem_text(answer["problem"]))
    groups = answer.get("groups") or []
    if not groups:
        return "No duplicates found."
    shown = groups[:limit_of(args, 10)]
    everything = [x for g in shown for x in [g.get("keep")] + [y for k in ("copies", "cuts", "markers")
                                                               for y in g.get(k) or []] if x]
    details = look_up(stash, everything)
    line = lambda x: describe(stash, x, details.get((x.get("type"), str(x.get("id")))))  # noqa: E731
    lines = [f"{len(groups)} group(s) of duplicates" + (f", the first {len(shown)}:" if len(shown) < len(groups)
                                                       else ":")]
    for n, g in enumerate(shown, 1):
        lines.append(f"Group {n}:")
        if g.get("keep"):
            lines.append(f"- keep: {line(g['keep'])}")
        lines += [f"- copy: {line(x)}" for x in g.get("copies") or []]
        lines += [f"- cut, starting at {clock(x.get('at') or 0)} in the kept one: {line(x)}"
                  for x in g.get("cuts") or []]
        lines += [f"- marker of the same moment: {line(x)}" for x in g.get("markers") or []]
    return "\n".join(lines)


def when(unix):
    return time.strftime("%Y-%m-%d %H:%M", time.localtime(unix)) if unix else "never"


def tool_status(stash, args, health=None):
    h = health or stash.ask({"mode": "health"})
    faces, search = h.get("faces") or {}, h.get("search") or {}
    lines = [f"StashNet {h.get('version', '?')} (API {h.get('api', '?')}), ML server {h.get('ml_url') or '?'}."]
    lines.append(f"Faces: {faces.get('performers', 0)} performers with {faces.get('learned', 0)} learned faces; "
                 f"{faces.get('people', 0)} people can be recognised, face databases included; last update "
                 f"{when(faces.get('built_at'))}.")
    for d in faces.get("external") or []:
        lines.append(f"- face database {d.get('name') or d.get('site')}: {d.get('performers', 0)} people")
    if faces.get("problem"):
        lines.append(f"Faces problem: {problem_text(faces['problem'])}")
    if faces.get("task_error"):
        lines.append(f"Last face update failed: {faces['task_error']}")
    lines.append(f"Search index: {search.get('pictures', 0)} pictures of {search.get('scene', 0)} scenes, "
                 f"{search.get('image', 0)} images and clips and {search.get('marker', 0)} markers; model "
                 f"{search.get('model') or '?'}; last update {when(search.get('built_at'))}.")
    if search.get("problem"):
        lines.append(f"Search problem: {problem_text(search['problem'])}")
    if search.get("task_error"):
        lines.append(f"Last index update failed: {search['task_error']}")
    return "\n".join(lines)


HANDLERS = {"search_library": tool_search, "find_similar": tool_similar, "who_is_this": tool_who,
            "recommend": tool_recommend, "find_duplicates": tool_duplicates, "status": tool_status}


# ---- MCP ----

class Server:
    def __init__(self, stash, data_dir=None):
        self.stash, self.data_dir = stash, data_dir

    def state(self):
        """(on, health or None, why not) for listing tools and checking a call."""
        try:
            if self.stash.settings().get("mcp") is not True:
                return False, None, OFF
            health = self.stash.ask({"mode": "health"})
        except ToolError as e:
            return False, None, str(e)
        if health.get("api") != 1:
            return False, health, ("This StashNet speaks a different Plugin API than this mcp.py. Update StashNet "
                                   "in Stash → Settings → Plugins.")
        return True, health, None

    def tools(self, health):
        available = set((health or {}).get("capabilities") or [])
        return [tool for tool, mode in TOOLS if mode in available or tool["name"] == "status"]

    def list_tools(self):
        on, health, _ = self.state()
        return [tool for tool, _ in TOOLS if tool["name"] == "status"] if not on else self.tools(health)

    def call(self, name, args):
        on, health, why = self.state()
        if not on:
            return why, True
        if name not in {t["name"] for t in self.tools(health)}:
            return f"This StashNet doesn't offer {name}; update it in Stash → Settings → Plugins.", True
        try:
            text = tool_status(self.stash, args, health) if name == "status" else HANDLERS[name](self.stash, args)
            return text, False
        except ToolError as e:
            return str(e), True
        except (TypeError, ValueError, KeyError) as e:
            return f"StashNet couldn't use those arguments: {e}", True

    def handle(self, msg):
        """The answer to one JSON-RPC message, or None for a notification or a client's reply."""
        if not isinstance(msg, dict) or msg.get("jsonrpc") != "2.0" or not isinstance(msg.get("method"), str):
            if isinstance(msg, dict) and "method" not in msg and ("result" in msg or "error" in msg):
                return None
            return error(msg.get("id") if isinstance(msg, dict) else None, -32600, "Invalid request")
        if "id" not in msg:
            return None
        mid, method, params = msg["id"], msg["method"], msg.get("params") or {}
        if method == "initialize":
            remember_client(self.data_dir, params.get("clientInfo"))
            asked = params.get("protocolVersion")
            return reply(mid, {
                "protocolVersion": asked if asked in PROTOCOLS else PROTOCOLS[0],
                "capabilities": {"tools": {"listChanged": False}},
                "serverInfo": {"name": "stashnet", "title": "StashNet", "version": plugin_version()},
                "instructions": "StashNet reads the user's Stash library (scenes, images and clips, markers): what's "
                                "on screen, who's in it, what looks alike, what's duplicated. Results name items as "
                                "scene:123, image:45 or marker:7 with a link; pass those back to other tools. It "
                                "never changes the library. If tools fail, call status."})
        if method == "ping":
            return reply(mid, {})
        if method == "tools/list":
            return reply(mid, {"tools": self.list_tools()})
        if method == "tools/call":
            name, args = params.get("name"), params.get("arguments") or {}
            if name not in HANDLERS:
                return error(mid, -32602, f"Unknown tool: {name}")
            text, failed = self.call(name, args if isinstance(args, dict) else {})
            return reply(mid, {"content": [{"type": "text", "text": text}], "isError": failed})
        return error(mid, -32601, f"Method not found: {method}")


def reply(mid, result):
    return {"jsonrpc": "2.0", "id": mid, "result": result}


def error(mid, code, message):
    return {"jsonrpc": "2.0", "id": mid, "error": {"code": code, "message": message}}


def serve(server, stdin, stdout):
    """Answer each line of stdin on stdout until stdin closes."""
    for raw in stdin:
        line = raw.decode("utf-8", "replace").strip() if isinstance(raw, bytes) else raw.strip()
        if not line:
            continue
        try:
            msg = json.loads(line)
        except ValueError:
            answers = [error(None, -32700, "Parse error")]
        else:
            batch = msg if isinstance(msg, list) else [msg]
            answers = []
            for m in batch:
                try:
                    a = server.handle(m)
                except Exception as e:  # a bug: say so to the client, keep serving
                    log(f"error: {e!r}")
                    a = error(m.get("id") if isinstance(m, dict) else None, -32603, f"Internal error: {e}")
                if a is not None:
                    answers.append(a)
            if isinstance(msg, list):
                answers = [answers] if answers else []
        for a in answers:
            out = (json.dumps(a, ensure_ascii=False) + "\n").encode("utf-8")
            stdout.write(out)
            stdout.flush()


def main(argv=None):
    parser = argparse.ArgumentParser(description="StashNet for AI apps (MCP over stdio).")
    parser.add_argument("--url", help="Stash's address (default: STASH_URL, config.yml, http://localhost:9999)")
    parser.add_argument("--api-key", help="Stash's API key (default: STASH_API_KEY, then config.yml)")
    parser.add_argument("--config", help="Stash's config.yml (default: STASH_CONFIG, then found by itself)")
    opts = parser.parse_args(argv)
    config = read_config(opts.config)
    host = config.get("host") or "localhost"
    url = (opts.url or os.environ.get("STASH_URL")
           or f"http://{'localhost' if host in ('0.0.0.0', '::', '') else host}:{config.get('port') or 9999}")
    key = opts.api_key or os.environ.get("STASH_API_KEY") or config.get("api_key") or ""
    log(f"Stash at {url}" + (", with an API key" if key else ""))
    data_dir = os.path.join(config["dir"], PLUGIN_ID) if config.get("dir") else None
    serve(Server(Stash(url, key), data_dir), sys.stdin.buffer, sys.stdout.buffer)


if __name__ == "__main__":
    main()
