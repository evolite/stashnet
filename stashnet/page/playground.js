  // The playground: one button per capability to choose it, and Run. Until you choose an input, the page picks one.
  const PLAYGROUND = `${PATH}-playground`; // not under PATH: Stash would show both pages
  const ALL = "all clips"; // duplicates of everything rather than of one item
  const DEFAULT_TEXT = "outdoors"; // what Search looks for until you type
  // types: what can be picked as the item
  const TESTS = {
    Identify: { mode: "identify", types: ["scene", "image", "performer"], docs: "features/performers/#how-suggestions-work" },
    "Same Type": { mode: "performer", types: ["performer", "scene", "image"], docs: "features/performers/#same-type" },
    Facts: { mode: "performer", facts: true, types: ["performer"], docs: "developers/plugin-api/#performer" },
    Search: { mode: "search", docs: "features/visual-search/" },
    Similar: { mode: "similar", types: ["scene", "image", "marker"], docs: "features/similar/#similar" },
    Duplicates: { mode: "duplicates", types: ["scene", "image", ALL], docs: "features/duplicate-clips/" },
    Markers: { mode: "suggest_markers", types: ["scene"], docs: "developers/plugin-api/#suggest_markers" },
    "For you": { mode: "for_you", docs: "features/similar/#for-you" },
    Reversed: { mode: "for_you", reverse: true, docs: "features/similar/#reversed" },
    Studio: { mode: "studio", types: ["scene", "image"], docs: "features/text-reading/#studios" },
    Text: { mode: "text", types: ["scene", "image"], docs: "features/text-reading/" },
  };
  // one tab per feature; a feature that answers more than one way gets a choice of what to ask, first the main one
  const AREAS = {
    Identify: ["Identify"], Performer: ["Same Type", "Facts"], Search: ["Search"],
    Similar: ["Similar", "For you", "Reversed"], Duplicates: ["Duplicates"], Markers: ["Markers"], Text: ["Text", "Studio"],
  };
  const areaOf = (test) => Object.keys(AREAS).find((feature) => AREAS[feature].includes(test));
  const PROBLEMS = {
    needs_numpy: "numpy couldn't be installed",
    ml_unreachable: "The ML server isn't reachable",
    faces_model: "The ML server can't run the performer model",
    search_model: "The ML server can't run the search model",
    gallery_empty: "No performers learned yet: run Update performer gallery, or add a performer index",
    not_learned: "This performer's face isn't known yet: give them a clear profile picture, then run Update performer gallery",
    index_empty: "Nothing is indexed yet: run Update search index",
    unreadable: "No picture can be read from this item",
    not_indexed: "Added since the last index update: run Update search index",
    not_video: "Not a video: a still image, or a scene without a file",
    has_markers: "This scene already has markers",
    no_examples: "No tag has enough markers to learn from",
    type_not_indexed: "That kind isn't in the search index",
    nothing_liked: "Nothing rated or O-counted is in the search index yet",
    ocr_off: "Text reading is off: turn it on under Features on Tools → StashNet",
    faces_off: "Performers is off: turn it on under Features on Tools → StashNet",
    search_off: "Visual search is off: turn it on under Features on Tools → StashNet",
    nothing_read: "No text read yet: run Read text",
    not_read: "Added or changed since text was last read: run Read text",
    too_long: "Longer than Text reading's longest scene or clip (Features on Tools → StashNet): its text isn't read",
    ocr_model: "The ML server can't run the OCR model",
  };
  const explain = (problem) => PROBLEMS[problem] || problem;

  // {type, id, title, picture} of a library item, as the pickers return it
  function named(type, item) {
    const file = (item.files || item.visual_files || [])[0] || {};
    const title = item.title || item.name || file.basename || item.primary_tag?.name;
    const paths = item.paths || {};
    return {
      type, id: item.id, title: title || `${type[0].toUpperCase()}${type.slice(1)} ${item.id}`,
      picture: paths.screenshot || paths.thumbnail || item.screenshot || item.image_path,
    };
  }

  const FIND = {
    scene: ["findScenes", "scenes"], image: ["findImages", "images"],
    marker: ["findSceneMarkers", "scene_markers"], performer: ["findPerformers", "performers"],
  };

  // up to 8 items of a type matching the words; with an id, that one
  async function find(type, q, id) {
    if (id) {
      const found = first(type, Object.values(await gql(`{ ${one(type, id)} }`))[0]);
      return found ? [named(type, found)] : [];
    }
    const [query, list] = FIND[type];
    const data = await gql(`query($q: String) { ${query}(filter: { q: $q, per_page: 8 }) { ${list} { ${FIELDS[type]} } } }`,
      { q });
    return data[query][list].map((item) => named(type, item));
  }

  // what a test starts with: the newest item of a type. A clip is an image that's a video, which duplicates needs
  async function newest(type) {
    const [query, list] = FIND[type === "clip" ? "image" : type];
    const only = {
      performer: ', performer_filter: { NOT: { is_missing: "image" } }',
      clip: String.raw`, image_filter: { path: { value: "(?i)\\.(mp4|webm|m4v|mov)$", modifier: MATCHES_REGEX } }`,
    }[type] || "";
    const data = await gql(`{ ${query}(filter: { per_page: 1, sort: "created_at", direction: DESC }${only})
      { ${list} { ${FIELDS[type === "clip" ? "image" : type]} } } }`);
    const item = data[query][list][0];
    if (!item) return null;
    return named(type === "clip" ? "image" : type, item);
  }

  // a pasted Stash link: {type, id, at}
  function parseLink(text) {
    const link = /\/(scene|image|performer)s\/(\d+)/.exec(text);
    if (!link) return null;
    const time = /[?&]t=(\d+(?:\.\d+)?)/.exec(text);
    return { type: link[1], id: link[2], at: time ? Number(time[1]) : undefined };
  }

  // a performer's picture as the base64 JPEG identify takes
  async function pictureData(url) {
    const bitmap = await createImageBitmap(await (await fetch(url)).blob());
    const scale = Math.min(1, 1280 / Math.max(bitmap.width, bitmap.height));
    const canvas = document.createElement("canvas");
    canvas.width = Math.round(bitmap.width * scale);
    canvas.height = Math.round(bitmap.height * scale);
    canvas.getContext("2d").drawImage(bitmap, 0, 0, canvas.width, canvas.height);
    return canvas.toDataURL("image/jpeg", 0.9).split(",")[1];
  }

  const SEARCHED = [["scene", "Scenes"], ["image", "Images"], ["marker", "Markers"]];

  // the call a button makes with what was picked; `picked` is what it runs on
  async function prepare({ mode, reverse, facts }, picked, text, types) {
    if (mode === "search") {
      return { call: {
        mode, text: text.trim() || DEFAULT_TEXT, ...(types.length < SEARCHED.length && { types }), limit: 12,
      } };
    }
    if (mode === "for_you") return { call: { mode, ...(reverse && { reverse }), limit: 12 } };
    if (picked === ALL) return { call: { mode } };
    if (!picked) throw new Error("Choose an item to test with");
    if (mode === "duplicates") {
      return { call: { mode, item: { type: picked.type, id: picked.id }, against: ["image", "scene", "marker"] } };
    }
    if (picked.type === "performer" && mode !== "performer") {
      if (!picked.picture || picked.picture.includes("default=true")) throw new Error("This performer has no picture");
      return { call: { mode, image: await pictureData(picked.picture) } };
    }
    return { call: itemCall(mode, picked, facts) };
  }

  // the call for one item: its own limits and what it names
  function itemCall(mode, picked, facts) {
    const item = { type: picked.type, id: picked.id, ...(picked.at !== undefined && { at: picked.at }) };
    const extra = { similar: { limit: 12 }, performer: { limit: facts ? 0 : 12 }, text: { names: ["studio", "performer"] } };
    return { mode, item, ...extra[mode] };
  }

  // what a picker and a result need of an item
  const FIELDS = {
    scene: "id title files { basename } paths { screenshot }",
    image: "id title visual_files { ... on ImageFile { basename } ... on VideoFile { basename } } paths { thumbnail }",
    marker: "id title screenshot seconds scene { id } primary_tag { name }",
    performer: "id name image_path",
  };
  const one = (type, id) => type === "marker"
    ? `findSceneMarkers(ids: [${id}]) { scene_markers { ${FIELDS.marker} } }`
    : `find${type[0].toUpperCase()}${type.slice(1)}(id: ${id}) { ${FIELDS[type]} }`;
  const first = (type, data) => (type === "marker" ? data?.scene_markers[0] : data);

  // {"scene:1": {title, picture, to}} for what the results name, in one query
  async function lookUp(refs) {
    const wanted = refs.filter((ref) => FIELDS[ref.type] && /^\d+$/.test(ref.id));
    if (!wanted.length) return {};
    const fields = wanted.map((ref, i) => `r${i}: ${one(ref.type, ref.id)}`).join(" ");
    const data = await gql(`{ ${fields} }`);
    return Object.fromEntries(wanted.flatMap((ref, i) => {
      const item = first(ref.type, data[`r${i}`]);
      if (!item) return [];
      let to = `/${PATHS[ref.type]}/${ref.id}`;
      if (ref.type === "marker") to = item.scene && `/scenes/${item.scene.id}?t=${Math.floor(item.seconds)}`;
      return [[`${ref.type}:${ref.id}`, { ...named(ref.type, item), to }]];
    }));
  }

  // what a result names, to look up
  function refs(result) {
    const own = (result.results || []).slice();
    [result, ...(result.groups || [])].forEach((group) => {
      if (group.keep) own.push(group.keep);
      ["copies", "cut_of", "cuts", "markers"].forEach((key) => own.push(...(group[key] || [])));
    });
    (result.faces || []).forEach((face) => face.matches.forEach((match) => {
      if (match.local) own.push({ type: "performer", id: match.id });
    }));
    if (result.others) own.push(...result.matches.map(({ id }) => ({ type: "performer", id })));
    return own;
  }

  const clock = (seconds) => `${Math.floor(seconds / 60)}:${String(Math.floor(seconds % 60)).padStart(2, "0")}`;

  function Tile({ type, id, found, at, note, score, of }) {
    const name = found?.title || `${type[0].toUpperCase()}${type.slice(1)} ${id}`;
    const picture = h("div", { className: "stashnet-thumb" },
      found?.picture && h("img", { src: found.picture, alt: "", loading: "lazy" }),
      at !== undefined && h(BS.Badge, { variant: "secondary" }, clock(at)));
    const shown = h(React.Fragment, null, picture, h("div", { className: "stashnet-name" }, name));
    return h("div", null,
      found?.to ? h(Link, { to: found.to }, shown) : shown,
      // the kit's thin bar, as the task queue's
      score !== undefined && h(ProgressBar, { now: Math.min(1, Math.max(0, score / of)) * 100, className: "stashnet-progress" }),
      h("div", { className: "small text-muted" }, score !== undefined ? score.toFixed(2) : note));
  }

  const nothing = (text) => h(Row, { state: "info", name: text });
  const studioUrl = (studio) => studio.endpoint.replace(/\/graphql\/?$/, `/studios/${studio.stash_id}`);
  const tileOf = (ref, found, extra) => h(Tile, { key: `${ref.type}${ref.id}`, ...ref, found: found[`${ref.type}:${ref.id}`], ...extra });

  const outside = (url, text, title) => h("a", { href: url, target: "_blank", rel: "noopener noreferrer", title: title || url }, text);

  // a handle read in an item: a link to its profile when its site has profile pages, and the performer it belongs to
  const handleLink = (found) => h(React.Fragment, { key: `${found.host}${found.handle}` },
    found.host ? `${found.host} ` : "@",
    found.url ? outside(found.url, handleText(found)) : handleText(found));
  const joined = (parts) => parts.flatMap((part, i) => (i ? [", ", part] : [part]));

  // the links an item's text gives: profiles, communities (a subreddit) and studio sites
  const LINK_KINDS = { profile: "profile", community: "community", studio: "studio site" };
  const linksLine = (links) => links?.length > 0 && h("p", { className: "small" }, "Links: ",
    joined(links.map((link) => h(React.Fragment, { key: link.url },
      outside(link.url, link.name), h("span", { className: "text-muted" }, ` (${LINK_KINDS[link.kind] || link.kind})`)))));
  const camLine = (cam) => cam && h("p", { className: "small" }, "A cam recording: a cam site's overlay is on screen");

  // text mode: what was read, and the studios and performers it names
  function textPreview(entry) {
    const named = entry.found.map((found) => `${found.kind} ${found.name}`);
    return h("div", null,
      h("p", null, entry.text.length ? entry.text.join(" · ") : "No text read"),
      named.length > 0 && h("p", { className: "small text-muted" }, `Names: ${named.join(", ")}`),
      entry.handles.length > 0 && h("p", { className: "small" }, "Handles: ", joined(entry.handles.map(handleLink))),
      linksLine(entry.links), camLine(entry.cam));
  }

  function guessSource(guess) {
    if (guess.how === "watermark") return "its watermark";
    return `the look: ${Math.round(guess.share * 100)} % of similar items`;
  }

  // studio mode: the guess, what Stash has, the handles and the text read
  function studioPreview(entry) {
    if (!entry) return nothing("Nothing read from this item");
    const guess = entry.guess;
    return h("div", null,
      h("p", null, guess ? h("strong", null, guess.name) : "No guess",
        guess && ` · from ${guessSource(guess)}${guess.sure ? " · sure" : ""}`),
      entry.new_studio && h("p", null, "Its watermark is ",
        outside(studioUrl(entry.new_studio), entry.new_studio.name), entry.new_studio.parent ? ` (${entry.new_studio.parent})` : "", ", not in your Stash yet"),
      entry.studio && h("p", { className: "small text-muted" },
        `In Stash: ${entry.studio.name}${entry.studio.host ? " (a host, not a studio)" : ""}`),
      entry.watermark?.length > 1 && h("p", { className: "small text-muted" },
        `Watermarks read: ${entry.watermark.map((studio) => studio.name).join(", ")}`),
      entry.handles.length > 0 && h("p", { className: "small" }, "Handles: ", joined(entry.handles.map(handleLink))),
      linksLine(entry.links),
      h("p", { className: "small text-muted" }, entry.text.length ? `Text read: ${entry.text.join(" · ")}` : "No text read"));
  }

  // duplicates of one item: its copies and cuts, and the markers that are the same moment
  function copiesPreview(result, found) {
    const related = [["copies", "Copy"], ["cut_of", "This is a cut of it"], ["cuts", "Cut"], ["markers", "Marker"]]
      .flatMap(([key, note]) => result[key].map((ref) => ({ ...ref, note })));
    if (!related.length) return nothing("No duplicates of this item");
    return h("div", { className: "stashnet-grid" }, related.map((ref) => tileOf(ref, found)));
  }

  function resultsPreview(results, found) {
    if (!results.length) return nothing("No results");
    const best = Math.max(0, ...results.map((r) => r.score)) || 1; // a poor match scores below 0
    return h("div", { className: "stashnet-grid" }, results.map((r) => tileOf(r, found, { of: best })));
  }

  function groupsPreview(groups, found) {
    if (!groups.length) return nothing("No duplicate clips");
    return groups.slice(0, 10).map((group, n) => h("div", { key: n, className: "stashnet-grid" },
      [["keep", "Keep"], ["copies", "Copy"], ["cuts", "Cut"], ["markers", "Marker"]]
        .flatMap(([key, note]) => [group[key] || []].flat().map((ref) => ({ ...ref, note })))
        .map((ref) => tileOf(ref, found))));
  }

  function facesPreview(result, found) {
    const faces = (result.faces || []).filter((face) => face.matches.length);
    if (!faces.length) return nothing("No performers found");
    return faces.map((face, n) => h("div", { key: n, className: "stashnet-grid" }, face.matches.map((match) => {
      const local = match.local && found[`performer:${match.id}`];
      return h(Tile, {
        key: match.id, type: "performer", id: match.id, score: match.score, of: 1,
        found: { title: match.handle ? `${match.name} · @${match.handle} on screen` : match.name, to: local?.to,
          picture: local ? local.picture : match.image_url },
      });
    })));
  }

  // who matches: yours, then people from the performer indexes
  function matchesPreview({ matches, others }, found) {
    if (!matches.length && !others.length) return nothing("Nobody matches that well");
    return h(React.Fragment, null,
      h("div", { className: "stashnet-grid" },
        matches.map(({ id, score }) => tileOf({ type: "performer", id }, found, { score, of: 1 }))),
      others.length > 0 && h("p", { className: "small text-muted" }, "Not in your library"),
      h("div", { className: "stashnet-grid" }, others.map((match) => h(Tile, {
        key: match.id, type: "performer", id: match.id, score: match.score, of: 1,
        found: { title: match.name, picture: match.image_url },
      }))));
  }

  // what is known of them, in one line
  function factsLine(facts) {
    const { bust, body, ...plain } = facts;
    const words = Object.entries(plain).map(([name, value]) => `${name} ${value}`);
    if (body) words.push(`body ${body.join("-")}`);
    const pictures = bust?.pictures === 1 ? "1 picture" : `${bust?.pictures} pictures`;
    const from = bust?.pictures ? ` from ${pictures}` : "";
    if (bust) words.push(bust.guessed ? `bust about ${bust.us} (${bust.eu} EU, guessed${from})` : `bust ${bust.us} (${bust.eu} EU)`);
    return words.length ? h("p", null, words.join(" · ")) : nothing("Nothing is known of them");
  }

  // performer: what is known of them, then who matches them (none asked for with limit 0)
  function performerPreview(result, found, call) {
    return h(React.Fragment, null, factsLine(result.facts), call.limit !== 0 && matchesPreview(result, found));
  }

  // suggested markers: when each starts, its tag and how sure it is, linked to that moment
  function suggestedPreview({ markers }, item) {
    if (!markers.length) return nothing("Nothing found to mark");
    return h("ul", { className: "small" }, markers.map(({ start, tag, tags, score }) => h("li", { key: `${start}${tag.name}` },
      h(Link, { to: `/${PATHS.scene}/${item.id}?t=${Math.floor(start)}` }, clock(start)), ` ${[tag, ...tags].map((t) => t.name).join(" + ")} · ${score.toFixed(2)}`)));
  }

  function Preview({ result, found, mode, call }) {
    if (result.problem) return h(Row, { state: "warn", name: explain(result.problem) });
    if (mode === "performer") return performerPreview(result, found, call);
    if (mode === "text") return result.items[0] ? textPreview(result.items[0]) : nothing("Nothing read from this item");
    if (mode === "studio") return studioPreview(result.items[0]);
    if (mode === "suggest_markers") return suggestedPreview(result, call.item);
    if (result.copies) return copiesPreview(result, found);
    if (result.results) return resultsPreview(result.results, found);
    if (result.groups) return groupsPreview(result.groups, found);
    return facesPreview(result, found);
  }

  const snippet = (args) => `await fetch('/graphql', {
  method: 'POST',
  headers: { 'Content-Type': 'application/json' },
  body: JSON.stringify({
    query: 'mutation($a: Map) { runPluginOperation(plugin_id: "stashnet", args: $a) }',
    variables: { a: ${JSON.stringify(args.image ? { ...args, image: "<base64 JPEG>" } : args)} },
  }),
});`;

  function Code({ text }) {
    const [label, setLabel] = React.useState("Copy");
    const copy = () => Promise.resolve().then(() => navigator.clipboard.writeText(text))
      .then(() => setLabel("Copied"), () => setLabel("Select the code to copy")); // no clipboard over plain http
    return h(React.Fragment, null,
      h(Button, { size: "sm", variant: "secondary", className: "mb-2", onClick: copy }, label),
      h("pre", { className: "stashnet-code" }, text));
  }

  // choose a type, then search the library or paste a link
  function Picker({ types, type, onType, onPick }) {
    const [text, setText] = React.useState("");
    const [matches, setMatches] = React.useState([]);
    const [note, setNote] = React.useState(null);
    React.useEffect(() => {
      let stale = false;
      const link = parseLink(text);
      setNote(null);
      if (!text.trim() || type === ALL) return setMatches([]);
      const timer = setTimeout(() => {
        const usable = link && types.includes(link.type);
        if (link && !usable) return setNote(`This test doesn't take a ${link.type}`);
        (usable ? find(link.type, "", link.id) : find(type, text.trim())).then((items) => {
          if (stale) return;
          if (usable && items.length) {
            setText("");
            return onPick({ ...items[0], at: link.at });
          }
          setMatches(items);
          setNote(items.length ? null : "Nothing found");
        }, (error) => !stale && setNote(error.message));
      }, 300);
      return () => { stale = true; clearTimeout(timer); };
    }, [text, type]);

    const choose = (item) => { setText(""); setMatches([]); onPick(item); };
    return h("div", { className: "stashnet-picker" },
      h("div", { className: "stashnet-field" },
        types.length > 1 && h(Form.Control, {
          as: "select", size: "sm", value: type, "aria-label": "Type",
          onChange: (event) => { setText(""); onType(event.target.value); },
        }, types.map((name) => h("option", { key: name, value: name }, name))),
        type !== ALL && h(Form.Control, {
          size: "sm", value: text, "aria-label": "Search or paste a link",
          placeholder: "Search or paste a link", onChange: (event) => setText(event.target.value),
        })),
      matches.map((item) => h("button", {
        key: item.id, type: "button", className: "stashnet-match", onClick: () => choose(item),
      }, item.picture && h("img", { src: item.picture, alt: "" }), h("span", null, item.title))),
      note && h("div", { className: "small text-muted" }, note));
  }

  // what's wrong according to health, so a failing test isn't a surprise
  function Health({ data }) {
    const issues = [];
    [["faces", "Performers", "Update performer gallery"], ["search", "Visual search", "Update search index"]]
      .forEach(([feature, name, task]) => {
        const { problem, task_error: error } = data[feature];
        if (problem) issues.push([name, explain(problem)]);
        if (error) issues.push([task, `Last run failed: ${error}`]);
      });
    if (data.search.ocr?.task_error) issues.push(["Read text", `Last run failed: ${data.search.ocr.task_error}`]);
    return h(Card, null,
      issues.length
        ? issues.map(([name, sub]) => h(Row, { key: name, state: "warn", name, sub, docs: "reference/troubleshooting/" },
          h(Button, { as: Link, to: PATH, size: "sm", variant: "secondary" }, "Open StashNet")))
        : h(Row, { state: "ok", name: "Health", value: "No issues" }));
  }

  function playgroundTop(state) {
    if (!state) return h(Card, null, h(Row, { busy: true, name: "Checking StashNet…" }));
    if (state.failed) return h(Card, null, h(Row, { state: "warn", name: "StashNet can't run", sub: state.failed }));
    return h(Health, { data: state });
  }

  function runOutput(run, tab) {
    if (run?.busy) return h(Row, { busy: true, name: "Running…" });
    if (run?.error) return h(Card, null, h(Row, { state: "warn", name: "The call failed", sub: run.error }));
    if (run?.result && tab === "Preview") return h(Preview, { result: run.result, found: run.found, mode: run.call.mode, call: run.call });
    if (run?.result && tab === "JSON") {
      return h("pre", { className: "stashnet-code" }, JSON.stringify(run.result, null, 2));
    }
    if (run?.result && tab === "Code") return h(Code, { key: run.call.mode, text: snippet(run.call) });
    return nothing("Press Run to test it");
  }

  function searchInput(text, within, submit, typed, toggle) {
    return h(React.Fragment, null,
      h("form", { onSubmit: (event) => { event.preventDefault(); submit(); } },
        h(Form.Control, {
          size: "sm", value: text, "aria-label": "Search words",
          onChange: (event) => typed(event.target.value),
        })),
      // Stash's switches, as on the StashNet page
      h("div", { className: "stashnet-within" }, h(Segments, { label: "Search in", multi: true,
        options: SEARCHED.map(([value, name]) => ({ value, name })), isOn: (type) => within.includes(type), onPick: toggle })));
  }

  function pickedItem(item, clearable, clear) {
    const title = PATHS[item.type]
      ? h(Link, { to: `/${PATHS[item.type]}/${item.id}`, className: "stashnet-name" }, item.title)
      : h("div", { className: "stashnet-name" }, item.title);
    return h("div", { className: "stashnet-picked" },
      h("div", { className: "stashnet-thumb" }, item.picture && h("img", { src: item.picture, alt: "" })),
      title,
      clearable && h(Button, { size: "sm", variant: "secondary", onClick: clear }, "Clear"));
  }

  function Playground() {
    const [state, setState] = React.useState(null); // health
    const [name, setName] = React.useState("Search");
    const [picked, setPicked] = React.useState({}); // per test
    const [kinds, setKinds] = React.useState({}); // the type chosen, per test
    const [starts, setStarts] = React.useState({}); // per type, what to test until something is chosen
    const [text, setText] = React.useState(DEFAULT_TEXT);
    const [within, setWithin] = React.useState(SEARCHED.map(([type]) => type)); // what Search looks in
    const [run, setRun] = React.useState(null);
    const [tab, setTab] = React.useState("Preview");
    const latest = React.useRef(0);

    // a new test or input: the old answer isn't about it
    const reset = () => { latest.current += 1; setRun(null); };

    async function test() {
      const id = ++latest.current;
      const show = (result) => { if (latest.current === id) setRun(result); };
      show({ busy: true });
      try {
        const { call } = await prepare(TESTS[name], kind === ALL ? ALL : item, text, within);
        const started = performance.now();
        const result = await ask(call);
        const seconds = (performance.now() - started) / 1000;
        const found = await lookUp(refs(result)).catch(() => ({})); // without pictures the answer still shows
        show({ call, result, found, seconds });
      } catch (error) {
        show({ error: error.message });
      }
    }

    React.useEffect(() => {
      ask({ mode: "health" }).then(setState, (error) => setState({ failed: error.message }));
      return () => { latest.current += 1; };
    }, []);

    const pick = (item) => {
      reset();
      setPicked((all) => ({ ...all, [name]: item }));
      if (item) setKinds((all) => ({ ...all, [name]: item.type }));
    };
    const choose = (type) => {
      pick(undefined);
      setKinds((all) => ({ ...all, [name]: type }));
    };

    const top = playgroundTop(state);
    const feature = areaOf(name);
    const open = (test) => { if (name !== test) { reset(); setName(test); } };
    const unusable = !state || state.failed || state.faces.problem === "needs_numpy";

    const { mode, types, docs } = TESTS[name];
    const kind = types && (kinds[name] || types[0]);
    const start = mode === "duplicates" && kind === "image" ? "clip" : kind !== ALL && kind;
    const item = start ? picked[name] || starts[start] : undefined;
    const loading = Boolean(start) && !picked[name] && starts[start] === undefined;

    React.useEffect(() => {
      if (unusable || !start || starts[start] !== undefined) return;
      void newest(start).catch(() => null).then((found) => setStarts((all) => ({ ...all, [start]: found })));
    }, [unusable, start]);

    const output = runOutput(run, tab);

    const noWithin = mode === "search" && !within.length;
    const blocked = unusable || noWithin || loading || Boolean(run?.busy);

    let input = h("div", { className: "stashnet-query" }, "Your ratings");
    if (mode === "search") {
      const toggle = (type) => {
        reset();
        setWithin((all) => SEARCHED.map(([each]) => each).filter((each) => (each === type) !== all.includes(each)));
      };
      const submit = () => { if (!blocked) void test(); };
      const typed = (value) => { reset(); setText(value); };
      input = searchInput(text, within, submit, typed, toggle);
    } else if (types) {
      input = h(React.Fragment, null,
        !unusable && h(Picker, { key: name, types, type: kind, onType: choose, onPick: pick }),
        item && pickedItem(item, Boolean(picked[name]), () => pick(undefined)));
    }

    return h("div", { className: "container-fluid stashnet-page", ref: (el) => readTheme(el, "sn") },
      h(Title, { text: "StashNet Playground", docs: `${DOCS}developers/playground/`, to: PATH, toLabel: "← StashNet",
        version: state?.version, repo: "evolite/stashnet" }), top,
      // the same small button groups as the StashNet page's choices
      h("div", { className: "stashnet-tests" }, h(Segments, { label: "Feature",
        options: Object.keys(AREAS).map((each) => ({ value: each, name: each, disabled: unusable })),
        isOn: (each) => feature === each, onPick: (each) => { if (feature !== each) open(AREAS[each][0]); } })),
      h("div", { className: "stashnet-panels" },
        h("section", { className: "card" },
          h("h6", { className: "text-muted" }, "Input", h(Help, { docs, about: name })),
          AREAS[feature].length > 1 && h("div", { className: "stashnet-ask" }, h(Segments, { label: "Ask",
            options: AREAS[feature].map((each) => ({ value: each, name: each, disabled: unusable })),
            isOn: (each) => name === each, onPick: open })),
          input,
          h(Button, { size: "sm", variant: "secondary", className: "mt-3", disabled: blocked, onClick: test }, "Run")),
        h("section", { className: "card", "aria-live": "polite" },
          h("div", { className: "stashnet-tabs" },
            h(Segments, { label: "Show", options: ["Preview", "JSON", "Code"].map((each) => ({ value: each, name: each })),
              isOn: (each) => tab === each, onPick: setTab }),
            h("span", { className: "small text-muted ml-auto" },
              run?.seconds !== undefined && `${run.seconds.toFixed(1)} s`,
              h(Help, { docs: `developers/plugin-api/#${mode}`, about: `the ${mode} mode in the Plugin API` }))),
          output)));
  }

