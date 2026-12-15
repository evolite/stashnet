  // Features: what StashNet does, each chosen on Tools → StashNet and saved as a plugin setting. A feature that's
  // off reads nothing and loads no model. A choice's `work` is what its first update reads for this library (frames
  // or pictures), compared between choices; `quality` is measured (Accuracy).
  // Text reading's first Read text against Visual search's High: ~2 s a scene or image, 1.9 pictures a second
  const textTime = (c) => Math.min(1, (2 * (c.scenes + c.images)) / ((81 * c.scenes + 6.3 * c.markers + 5.8 * c.images) / 1.9));
  const FEATURES = [
    {
      id: "faces", setting: "faceLearning", name: "Performers", docs: "features/performers/#speed-or-accuracy",
      accuracy: "reference/accuracy/#speed-or-accuracy", performance: "reference/performance/#first-updates",
      quality: "Right performer", qualityFrom: 70,
      gives: "Performer suggestions: suggests performers for a frame, a scene or an image.",
      note: "Performer model: 1–2 GB of RAM, ~1 GB of GPU memory. A change of level keeps what was learned: a higher one reads only what's missing, and High reads again from your files what was read from previews.",
      options: [
        { value: "off", name: "Off" },
        { value: "databases", name: "Indexes only", tag: "For a NAS", source: "none", good: "Basic", time: "Nothing read", quality: 80,
          reads: "Nothing from your library: suggestions come only from the performer indexes you add, wrong about 2.5 times as often as Low." },
        { value: "one", name: "Low", recommended: true, tag: "For a CPU or NAS", source: "generated", good: "Good", time: "Fast", quality: 91, work: (c) => 6 * c.performers,
          reads: "Each performer's profile picture and one scene where they're alone." },
        { value: "previews", name: "Medium", tag: "Best with a GPU", source: "generated", good: "Better", time: "Slow", quality: 92.9, work: (c) => 53 * c.performers,
          reads: "Each performer's profile picture, up to 8 scenes and 12 images, at 640 px: about 9× the frames of Low." },
        { value: "all", name: "High", tag: "For local files", source: "files", good: "Best", time: "Slow, slower on a NAS", quality: 93.2, work: (c) => 53 * c.performers,
          reads: "Each performer's profile picture, up to 8 scenes and 12 images, at full size: twice the pictures of Medium, about as often right." },
      ],
    },
    {
      id: "search", setting: "visualSearch", name: "Visual search", docs: "features/content-indexing/#speed-or-quality",
      accuracy: "reference/accuracy/#visual-search-levels", performance: "reference/performance/#first-updates",
      quality: "Search quality", qualityFrom: 90,
      gives: "Find scenes and moments by what they look like; similar items, For you and duplicates.",
      // what the index holds, under the choices while the feature is on: at least one type
      pick: {
        setting: "searchTypes", name: "Index", docs: "features/content-indexing/#what-it-indexes",
        options: [{ value: "scene", name: "Scenes" }, { value: "marker", name: "Markers" }, { value: "image", name: "Images" }],
        value: (data) => data.search?.types || ["marker", "image", "scene"],
        sub: (types) => (types.length === 3 ? "Everything. Take a type out to skip reading it."
          : `Only ${types.map((t) => ({ scene: "scenes", marker: "markers", image: "images" })[t]).join(" and ")}: the rest isn't read, searched or compared for duplicates.`),
        short: (types) => types.length < 3 && types.map((t) => ({ scene: "Scenes", marker: "Markers", image: "Images" })[t]).join(", "),
        // the counts the bars are worked out from: only what's indexed
        counts: (counts, types) => counts && { ...counts, scenes: types.includes("scene") ? counts.scenes : 0,
          markers: types.includes("marker") ? counts.markers : 0, images: types.includes("image") ? counts.images : 0 },
      },
      // a switch under the choices while the feature is on
      toggle: {
        setting: "learnTags", name: "Learn your tags", tag: "A few seconds an update", docs: "features/visual-search/#your-tags",
        on: (data) => data.search?.learn_tags !== false,
        sub: (on) => (on
          ? "A search for a tag's name finds what your tagged items look like. Adds a few seconds to an update."
          : "Off: a search for a tag's name looks for what the words mean."),
      },
      forget: {
        name: "Your taste", docs: "features/similar/#how-it-works", button: "Forget my taste",
        sub: (scale) => `Like a net promoter score: rated ${scale.like} or more is a favourite, ${scale.dislike} or less a dislike (the lower, the stronger), in between counts for nothing. O's, hearts and posts watched to the end in StashGifs are favourites too. For you keeps each one's look, so it still counts once deleted.`,
        title: "Forget your taste?", text: "For you forgets the looks it kept. Ratings, O's and hearts on items still in Stash count again on the next For you page.",
      },
      note: "Search model: 1–2 GB of RAM, ~1.1 GB of GPU memory. After the first update, only what's new is read; a change of level reads what the new one adds.",
      options: [
        { value: false, name: "Off" },
        { value: "quick", name: "Low", tag: "For a CPU or NAS", source: "mixed", good: "Good", time: "Fast", work: (c) => 9 * c.scenes + 6.3 * c.markers + 2 * c.images,
          quality: 95, reads: "9 moments of each scene, up to 2 frames of a clip, every marker: the smallest index. A moment is found to within ~4 min." },
        { value: "fewer", name: "Medium", recommended: true, tag: "For a CPU", source: "mixed", good: "Better", time: "Slow", work: (c) => 27 * c.scenes + 6.3 * c.markers + 3 * c.images,
          quality: 97, reads: "27 moments of each scene, up to 3 frames of a clip, every marker: about half the pictures of High. A moment is found to within ~1 min." },
        { value: "all", name: "High", tag: "Needs a GPU", source: "mixed", good: "Best", time: "Slower", work: (c) => 81 * c.scenes + 6.3 * c.markers + 5.8 * c.images,
          quality: 100, reads: "81 moments of each scene, up to 8 frames of a clip, every marker: 3× the pictures of Low. A moment is found to within ~30 s." },
      ],
    },
    {
      id: "text", setting: "readText", name: "Text reading", docs: "features/text-reading/#previews-or-files",
      accuracy: "reference/accuracy/#text-from-previews-or-files", performance: "reference/performance/#text-reading",
      gives: "Reads watermarks, website addresses and handles; suggests studios.",
      quality: "Studio named",
      note: "Read by its own task, Read text. On AMD GPUs the text model needs ~3 GB more GPU memory.",
      searchOffNote: "With Visual search off, studio guesses use watermarks only.",
      // how long a scene or clip may be to have its text read, under the choices while the feature is on
      limit: {
        setting: "textMaxMinutes", name: "Longest scene or clip", docs: "features/text-reading/#longest-scene-or-clip",
        value: (data) => data.text_max_minutes || 0,
        options: [{ value: 0, name: "All" }, { value: 60, name: "1 h" }, { value: 30, name: "30 min" },
          { value: 10, name: "10 min" }, { value: 3, name: "3 min" }],
        short: (minutes) => minutes && `up to ${minutesText(minutes)}`,
        sub: (minutes) => (minutes
          ? "Longer scenes and clips aren't read; text already read from them is kept. Images are always read."
          : "Every scene and clip is read, however long."),
      },
      options: [
        { value: false, name: "Off" },
        // text takes ~2 s a scene or image on 4 CPU cores; its time is drawn against Visual search's High
        // (1.9 pictures a second), so the two features' bars compare. Studio named: 60 scenes with a known studio,
        // from previews 32 right, from the files 38 (Accuracy)
        { value: "previews", name: "Low", tag: "For a NAS", source: "previewsClips", quality: 53,
          good: "Good", time: "~2 s an item", timeShare: textTime,
          reads: "5 frames of each scene and clip, and each image, at 640 px: small watermarks are missed more often." },
        { value: "files", name: "High", recommended: true, source: "files", quality: 63, good: "Better",
          time: "~2 s an item", timeShare: textTime,
          reads: "5 frames of each scene and clip, and each image, at full size: the most studios named." },
      ],
    },
  ];


  async function pluginSettings() {
    const { configuration } = await gql(`{ configuration { plugins(include: ["${PLUGIN}"]) } }`);
    return configuration.plugins?.[PLUGIN] || {};
  }

  // the checks of each column, asked for at once: General's, and those of each feature that's on. The checks that
  // look at every file Stash generated are each asked for on their own: on a big library they take minutes, and the
  // quick counts beside them fill in first.
  const GENERAL_CHECKS = ["ml_models", "scan_options", "library", "stashnet_update"];
  const FILE_CHECKS = new Set(["scene_previews", "clip_previews", "scrubber_sprites", "image_thumbnails", "marker_screenshots"]);
  function checkGroups(features) {
    const column = (ids) => ids.filter((id) => id !== "ml_models" && !FILE_CHECKS.has(id));
    const files = (ids) => ids.filter((id) => FILE_CHECKS.has(id)).map((id) => [id]);
    const faces = features.faces !== "off", search = features.search !== false;
    return [GENERAL_CHECKS, faces && column(FACE_CHECKS), search && column(SEARCH_CHECKS), !!features.text && TEXT_CHECKS,
      ...(faces ? files(FACE_CHECKS) : []), ...(search ? files(SEARCH_CHECKS) : [])].filter(Boolean);
  }

  // `data` with the checks `ids` from a health answer; a model that doesn't run is a problem only checks can find
  function withChecks(data, answer, ids) {
    const next = { ...data, checks: [...(data.checks || []).filter((c) => !ids.includes(c.id)), ...(answer.checks || [])] };
    if (ids.includes("ml_models")) {
      next.faces = { ...next.faces, problem: answer.faces.problem };
      next.search = { ...next.search, problem: answer.search.problem, ocr: answer.search.ocr };
    }
    return next;
  }

  // the checks a setting changes: health makes only these again after it's saved
  const FACE_CHECKS = ["ml_models", "faces_pending", "faces_failed", "scene_covers", "scene_previews", "clip_previews",
    "performer_faces",
    "performer_pictures", "scenes_with_performers", "images_with_performers"];
  const SEARCH_CHECKS = ["ml_models", "scrubber_sprites", "marker_screenshots", "markers_past_end", "image_thumbnails",
    "search_pending", "search_failed", "search_unreadable"];
  const TEXT_CHECKS = ["text_pending", "text_failed"];
  const RECHECK = {
    mlUrl: ["ml_models"], faceLearning: FACE_CHECKS, visualSearch: SEARCH_CHECKS,
    readText: ["ml_models", ...TEXT_CHECKS], textMaxMinutes: TEXT_CHECKS, searchTypes: SEARCH_CHECKS,
  };

  // health as it will be once the saved settings are read, until the next health answer comes
  function showSaved(data, changes) {
    const next = { ...data, features: { ...data.features }, faces: { ...data.faces } };
    if ("faceLearning" in changes) next.features.faces = changes.faceLearning;
    if ("visualSearch" in changes) next.features.search = changes.visualSearch;
    if ("readText" in changes) next.features.text = changes.readText;
    if ("matchThreshold" in changes) next.match_threshold = changes.matchThreshold;
    if ("suggestGenders" in changes) next.suggest_genders = changes.suggestGenders ? changes.suggestGenders.split(",") : [];
    if ("learnTags" in changes) next.search = { ...next.search, learn_tags: changes.learnTags };
    if ("searchTypes" in changes) next.search = { ...next.search, types: changes.searchTypes.split(",") };
    if ("autoUpdate" in changes) next.faces.auto_update = { ...next.faces.auto_update, on: changes.autoUpdate };
    if ("mlUrl" in changes) next.ml_url = changes.mlUrl;
    if ("textMaxMinutes" in changes) next.text_max_minutes = changes.textMaxMinutes;
    return next;
  }

  // saves plugin settings, keeping the others: Stash replaces them all at once
  async function saveSettings(changes) {
    const current = await pluginSettings();
    await gql("mutation($p: ID!, $i: Map!) { configurePlugin(plugin_id: $p, input: $i) }",
      { p: PLUGIN, i: { ...current, ...changes } });
    // Stash's own pages (Settings → Plugins) keep the settings they read: make them read them again
    client?.cache.evict({ id: "ROOT_QUERY", fieldName: "configuration" });
    client?.cache.gc();
  }

  // One feature: its choices while it's not chosen or opened, else one line that opens it again.
  // beside each choice, two bars that flow down the list (a waterfall): how good it is and how long its first update
  // takes (against the slowest choice, for this library). Each bar starts where the choice above ended; the step a
  // choice adds is in colour when it's chosen, what it builds on is faint.
  // what a choice reads: nothing, only what Stash generated (previews, sprites, thumbnails), or your video files
  // what a choice reads, said the same way for every feature: nothing, only what Stash generated, or your files
  const SOURCES = {
    none: { text: "Reads: no files", title: "Nothing is read from your library." },
    generated: { text: "Reads: Stash's previews and thumbnails", title: "Only what Stash generated: covers, marker screenshots, previews and thumbnails. No video file is read." },
    previewsClips: { text: "Reads: Stash's previews and thumbnails; clip files", title: "Scenes from Stash's previews, still images from thumbnails; clips from their video files, as their previews are only 30 s." },
    mixed: { text: "Reads: Stash's sprites and thumbnails; clip files", title: "Scenes from Stash's sprites, still images from thumbnails, markers from their screenshots; clips from their video files." },
    files: { text: "Reads: your video and image files", title: "Frames are decoded from your video and image files: on a NAS, over the network." },
  };
  const TYPICAL = { performers: 1000, scenes: 1000, markers: 3000, images: 10000 };
  function lanes(feature, counts) {
    const rows = feature.options.filter((o) => o.work || o.good);
    if (!rows.length) return null;
    const work = rows.map((o) => (o.work ? o.work(counts || TYPICAL) : 0));
    const most = Math.max(...work) || 1;
    const time = rows.map((o, i) => (o.timeShare ? o.timeShare(counts || TYPICAL) : work[i] / most));
    const from = feature.qualityFrom || 0;
    const good = rows.map((o) => (o.quality == null ? null : (o.quality - from) / (100 - from)));
    const result = new Map();
    rows.forEach((o, i) => result.set(o.value, {
      good: good[i], goodBefore: i && good[i - 1] != null ? good[i - 1] : 0, goodWord: o.good,
      time: time[i], timeBefore: i ? time[i - 1] : 0, timeWord: o.time,
    }));
    return result;
  }

  function Lane({ share, before, word, kind }) {
    const scale = (x) => `${(x * 68).toFixed(1)}%`;
    return h("span", { className: `stashnet-lane stashnet-${kind}` },
      before > 0 && h("span", { className: "stashnet-lane-before", style: { width: scale(before) } }),
      share > before && h("span", { className: "stashnet-lane-step",
        style: { left: scale(before), width: scale(Math.max(share - before, 0.012)) } }),
      h("span", { className: "stashnet-lane-word", style: { left: share > 0 ? `calc(${scale(share)} + 0.4rem)` : 0 } }, word));
  }

  // what a choice reads, under its name
  function choiceReads(choice) {
    if (choice.value === false || choice.value === "off") return "Nothing is read or loaded.";
    return choice.reads;
  }

  function mlDocs(unreachable, broken) {
    if (unreachable) return "reference/troubleshooting/#the-ml-server-isnt-reachable";
    return broken ? "reference/troubleshooting/#a-model-doesnt-load" : null;
  }

  // a handle read in an item, with the performer it belongs to, or the indexed one Stash hasn't got yet
  const handleText = (found) => {
    if (found.performer) return `${found.handle} (${found.performer.name})`;
    if (found.new_performer) return `${found.handle} (${found.new_performer.name}, not in your Stash yet)`;
    return found.handle;
  };


  function FeatureHead({ feature, value, open, onToggle, data }) {
    const chosen = value !== null && value !== undefined;
    const on = chosen && value !== false && value !== "off";
    const option = feature.options.find((o) => o.value === value);
    let badge = h(Badge, { state: "info" }, "Off");
    let choice = "Not used";
    if (!chosen) {
      badge = h(Badge, { state: "warn" }, "Choose");
      choice = "Not chosen yet";
    } else if (on) {
      badge = h(Badge, { state: "ok" }, "On");
      choice = [option?.name, feature.limit?.short(feature.limit.value(data)), feature.pick?.short(feature.pick.value(data))]
        .filter(Boolean).join(" · ");
    }
    return h(FoldHead, { badge, name: feature.name, summary: choice, open, onToggle, attention: !chosen });
  }

  // the open feature's box, under the row: what it gives, its choices and the bars beside them
  function FeaturePanel({ feature, value, searchOff, counts, data, save, onSave, onSaved }) {
    const flow = lanes(feature, feature.pick ? feature.pick.counts(counts, feature.pick.value(data)) : counts);
    const quality = feature.options.some((o) => o.quality != null);
    const toast = useToast();
    const [saving, setSaving] = React.useState(false);
    async function pick(choice) {
      setSaving(true);
      try {
        await onSave(feature, choice.value);
        onSaved();
      } catch (error) {
        failed(toast, error);
      }
      setSaving(false);
    }
    return h("section", { className: "stashnet-feature stashnet-feature-panel" },
      h("div", { className: "stashnet-feature-name h5 mb-0" }, feature.name,
        h(Help, { docs: feature.docs, about: `${feature.name}, its choices` })),
      h("div", { className: "small text-muted" }, feature.gives),
      // each bar's name links to where it's measured: quality in Accuracy, time in Performance
      h("div", { className: "stashnet-flow-legend small" },
        quality && h("span", null, flow && h("i", { className: "stashnet-good", "aria-hidden": true }), feature.quality,
          h(Help, { docs: feature.accuracy, about: `${feature.quality}, measured` })),
        h("span", null, flow && h("i", { className: "stashnet-time", "aria-hidden": true }), "First update",
          h(Help, { docs: feature.performance, about: `${feature.name}, first update times` }))),
      h("div", { className: `stashnet-picker${flow ? " stashnet-flow" : ""}`, role: "radiogroup", "aria-label": feature.name },
        feature.options.map((choice) => {
          const lane = flow?.get(choice.value);
          const button = h("button", {
            key: String(choice.value), type: "button", role: "radio", "aria-checked": value === choice.value,
            disabled: saving,
            className: `stashnet-choice${value === choice.value ? " stashnet-active" : ""}`, onClick: () => pick(choice),
          },
            h("span", { className: "stashnet-dot", "aria-hidden": true }),
            h("span", null,
              h("span", { className: "stashnet-choice-name" }, choice.name,
                choice.recommended && h("span", { className: "badge badge-success ml-2" }, "Recommended"),
                choice.tag && h("span", { className: "badge badge-info ml-2" }, choice.tag)),
              h("span", { className: "small text-muted d-block" },
                choiceReads(choice)),
              choice.source && h("span", { className: `small d-block stashnet-source stashnet-source-${choice.source}`,
                title: SOURCES[choice.source].title }, SOURCES[choice.source].text),
            ));
          if (!flow) return button;
          if (!lane) return h("div", { key: String(choice.value), className: "stashnet-flow-wide" }, button);
          const cls = value === choice.value ? " stashnet-active" : "";
          return h(React.Fragment, { key: String(choice.value) }, button,
            h("span", { className: `stashnet-flow-bars${cls}`, "aria-hidden": true },
              quality && h(Lane, { share: lane.good || 0, before: lane.goodBefore, word: lane.goodWord, kind: "good" }),
              h(Lane, { share: lane.time, before: lane.timeBefore, word: lane.timeWord, kind: "time" })));
        })),
      feature.pick && value !== false && value != null && h(FeaturePick, { pick: feature.pick, data, save }),
      feature.toggle && value !== false && value != null && h(FeatureToggle, { toggle: feature.toggle, data, save }),
      feature.limit && value !== false && value != null && h(FeatureLimit, { limit: feature.limit, data, save }),
      feature.forget && value !== false && value != null && h(FeatureForget, { forget: feature.forget }),
      h("div", { className: "small text-muted" }, feature.note),
      searchOff && feature.searchOffNote && h("div", { className: "small text-muted" }, feature.searchOffNote));
  }

  // a feature's own on/off setting, under its choices (Visual search: Learn your tags)
  // drawn like a choice, under an "Also" line: it's added to the choice above, not one of them
  // a feature's own limit, under its choices (Text reading: Longest scene or clip): a box like a choice's, with
  // its values as one button group
  function FeatureLimit({ limit, data, save }) {
    const toast = useToast();
    const value = limit.value(data);
    const pick = async (next) => { try { await save({ [limit.setting]: next }); } catch (e) { failed(toast, e); } };
    return h("div", { className: "stashnet-feature-toggle" },
      h("div", { className: "stashnet-also small text-muted" }, limit.name, h(Help, { docs: limit.docs, about: limit.name })),
      h("div", { className: "stashnet-choice stashnet-active stashnet-limit" },
        h("span", { className: "small text-muted" }, limit.sub(value)),
        h(Segments, { label: limit.name, options: limit.options, isOn: (v) => v === value, onPick: pick })));
  }

  // what a feature works on, under its choices (Visual search: Index): a box like a limit's, its types as buttons
  // that each go on and off; the last one can't be taken out
  function FeaturePick({ pick, data, save }) {
    const toast = useToast();
    const chosen = pick.value(data);
    const flip = async (type) => {
      const next = chosen.includes(type) ? chosen.filter((t) => t !== type) : [...chosen, type];
      if (!next.length) return;
      try { await save({ [pick.setting]: pick.options.map((o) => o.value).filter((t) => next.includes(t)).join(",") }); } catch (e) { failed(toast, e); }
    };
    return h("div", { className: "stashnet-feature-toggle" },
      h("div", { className: "stashnet-also small text-muted" }, pick.name, h(Help, { docs: pick.docs, about: pick.name })),
      h("div", { className: "stashnet-choice stashnet-active stashnet-limit" },
        h("span", { className: "small text-muted" }, pick.sub(chosen)),
        h(Segments, { label: pick.name, multi: true, options: pick.options.map((o) => ({ ...o,
          disabled: chosen.length === 1 && chosen.includes(o.value), title: chosen.length === 1 && chosen.includes(o.value) ? "At least one" : undefined })),
          isOn: (v) => chosen.includes(v), onPick: flip })));
  }

  // a feature's stored state that can be cleared, under its choices (Visual search: Forget my taste), asked first
  // the like and dislike cut-offs (rating100 90 or more, 60 or less) in the rating system Stash shows
  const ratingScale = (options) => (options?.type === "decimal" ? { like: "9.0", dislike: "6.0" }
    : { like: options?.starPrecision && options.starPrecision !== "full" ? "4.5 stars" : "5 stars", dislike: "3 stars" });

  function FeatureForget({ forget }) {
    const toast = useToast();
    const [asking, setAsking] = React.useState(false);
    const [scale, setScale] = React.useState(() => ratingScale(null));
    React.useEffect(() => {
      gql("{ configuration { ui } }")
        .then(({ configuration }) => setScale(ratingScale(configuration.ui?.ratingSystemOptions)))
        .catch(() => setScale(ratingScale(null)));
    }, []);
    async function clear() {
      setAsking(false);
      try {
        await ask({ mode: "forget_taste" });
        toast.success("For you forgot your taste.");
      } catch (e) {
        failed(toast, e);
      }
    }
    return h("div", { className: "stashnet-feature-toggle" },
      h("div", { className: "stashnet-also small text-muted" }, forget.name, h(Help, { docs: forget.docs, about: forget.name })),
      h("div", { className: "stashnet-choice stashnet-active stashnet-limit" },
        h("span", { className: "small text-muted" }, forget.sub(scale)),
        h(Button, { size: "sm", variant: "danger", onClick: () => setAsking(true) }, forget.button)),
      asking && h(Modal, { show: true, onHide: () => setAsking(false) },
        h(Modal.Header, { closeButton: true }, h(Modal.Title, null, forget.title)),
        h(Modal.Body, null, forget.text),
        h(Modal.Footer, null,
          h(Button, { variant: "secondary", onClick: () => setAsking(false) }, "Cancel"),
          h(Button, { variant: "danger", onClick: clear }, "Forget"))));
  }

  function FeatureToggle({ toggle, data, save }) {
    const on = toggle.on(data);
    const [busy, setBusy] = React.useState(false);
    async function flip() {
      setBusy(true);
      try { await save({ [toggle.setting]: !on }); } finally { setBusy(false); }
    }
    return h("div", { className: "stashnet-feature-toggle" },
      h("div", { className: "stashnet-also small text-muted" }, "Also", h(Help, { docs: toggle.docs, about: toggle.name })),
      h("button", {
        type: "button", role: "checkbox", "aria-checked": on, disabled: busy,
        className: `stashnet-choice${on ? " stashnet-active" : ""}`, onClick: flip,
      },
        h("span", { className: "stashnet-dot", "aria-hidden": true }),
        h("span", null,
          h("span", { className: "stashnet-choice-name" }, toggle.name,
            toggle.tag && h("span", { className: "badge badge-info ml-2" }, toggle.tag)),
          h("span", { className: "small text-muted d-block" }, toggle.sub(on)))));
  }

  function Features({ data, counts, save }) {
    const chosen = data.features || {};
    async function choose(feature, value) {
      await save({ [feature.setting]: value });
    }
    const done = FEATURES.every((f) => chosen[f.id] !== null && chosen[f.id] !== undefined);
    const unchosen = () => FEATURES.find((f) => chosen[f.id] === null || chosen[f.id] === undefined)?.id || null;
    // one box open at a time; a new install opens the first feature without a choice, and the next after each save
    const [open, setOpen] = React.useState(unchosen);
    const panel = FEATURES.find((f) => f.id === open);
    return h("div", { className: "stashnet-features" },
      h("div", { className: "stashnet-features-head" },
        h("h5", { className: "mb-0" }, done ? "Features" : "What should StashNet do?",
          h(Help, { docs: "features/stashnet-page/#features", about: "Features" })),
        h("span", { className: "small text-muted" },
          "Each feature reads your library and loads its model only when it's on.")),
      h("div", { className: "stashnet-features-grid" },
        FEATURES.map((feature) => h(FeatureHead, {
          key: feature.id, feature, value: chosen[feature.id], open: open === feature.id, data,
          onToggle: () => setOpen(open === feature.id ? null : feature.id),
        }))),
      panel && h(FeaturePanel, {
        key: panel.id, feature: panel, value: chosen[panel.id], counts, data, save, onSave: choose,
        searchOff: chosen.search === false, onSaved: () => setOpen(unchosen()),
      }),
      !done && counts && h("div", { className: "small text-muted" },
        `Times are for your library: ${number(counts.performers)} performers, ${number(counts.scenes)} scenes, `
        + `${number(counts.images)} images. A choice is saved when you click it; click a feature to change it.`));
  }

