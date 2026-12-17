  // Rows of the Tools page, from its checks. `page`: {checks, off (Scan options that are off), jobs, checking,
  // pending (the ids of the checks being made), reload}. Each returns nothing when its check wasn't made, so a card with nothing to show is left out.

  // a picture Stash generates: how many there are, whether Scan makes it for new files, and the two buttons.
  // StashNet reads what Stash already made; the button runs Stash's own Generate task, for the missing ones only
  function generatedRow(page, id, name, input, option) {
    const check = page.checks[id];
    if (!check) return page.pending.has(id) ? h(Row, { busy: true, state: "info", name, value: "Checking…" }) : null;
    const scanOff = option && page.off.includes(option);
    return h(Row, {
      state: missing(check) || scanOff ? "warn" : "ok", name, busy: page.pending.has(id),
      sub: option && page.checks.scan_options && `On scan: ${scanOff ? "off" : "on"}`,
      value: `${number(check.ok)} / ${number(check.total)}`,
    },
      scanOff && h(Button, {
        size: "sm", variant: "secondary",
        onClick: () => turnOnScanOption(option).then(page.reload),
      }, "Turn on"),
      missing(check) > 0 && h(TaskButton, {
        label: "Generate missing", run: () => generate(input), done: page.reload,
        title: "Runs Stash's own Generate task for the ones that are missing. Ones Stash already made are kept and used as they are.",
      }));
  }

  function countState(check) {
    if (!check.total) return "warn";
    return missing(check) ? "info" : "ok";
  }

  function countRow(page, id, name, none) {
    const check = page.checks[id];
    if (!check) return page.pending.has(id) && h(Row, { busy: true, state: "info", name, value: "Checking…" });
    return h(Row, {
      state: countState(check), name, sub: !check.total && none, busy: page.pending.has(id),
      value: `${number(check.ok)} / ${number(check.total)}`,
    });
  }

  // the performer gallery's faces, and where they come from
  function facesLearnedRow(faces) {
    const from = faces.faces_from;
    const parts = from && [["profile pictures", from.pictures], ["scenes", from.scenes], ["images", from.images],
      ["your faces folder", from.folder]].filter(([, n]) => n).map(([what, n]) => `${what} ${number(n)}`);
    return h(Row, { state: "info", name: "Faces learned", value: number(faces.learned),
      sub: parts?.length ? `From ${parts.join(" · ")}` : null });
  }

  function problemsRow(page, id, name) {
    const check = page.checks[id];
    return check && missing(check) > 0 && h(ItemList, { state: "warn", name, check, busy: page.pending.has(id) });
  }

  // a StashNet update: how much is left to read, how the last run went, and its button
  function updateRow(page, { id, name, task, error, label, value, empty, waiting }) {
    const pending = page.checks[id] ? missing(page.checks[id]) : 0;
    const lastFailed = !page.jobs[task] && error;
    let state = "ok";
    if (waiting) state = "info";
    else if (lastFailed) state = "warn";
    else if (pending || empty) state = "run";
    let sub = pending > 0 && `${number(pending)} to read`;
    const busy = page.pending.has(id);
    if (!page.checks[id] && busy && !lastFailed) { state = "info"; sub = "Checking…"; }
    if (waiting) sub = waiting;
    else if (lastFailed) sub = `Last run failed: ${lastFailed}`;
    return h(Row, { state, name, value, sub, busy: busy && !waiting && !lastFailed }, h(TaskButton, {
      label, job: page.jobs[task], run: () => runTask(task), done: page.reload, disabled: !!waiting,
    }));
  }

  // Text reading's line: "Scenes 788 / 790 · Images 5,616 / 13,226", or how many are read before the checks answer
  function textSummary(page, ocr) {
    const counts = page.checks.text_pending?.counts;
    if (!counts) return `${number(ocr?.read)} read`;
    return [["Scenes", "scene"], ["Images", "image"]].filter(([, kind]) => counts[kind])
      .map(([name, kind]) => `${name} ${number(counts[kind].read)} / ${number(counts[kind].total)}`).join(" · ");
  }

  // text read from one kind (scenes, images), out of how many there are: OK when all are read
  function textReadRow(page, name, kind) {
    const count = page.checks.text_pending?.counts?.[kind];
    return count && h(Row, { state: count.read >= count.total ? "ok" : "info", name, busy: page.pending.has("text_pending"),
      value: `${number(count.read)} / ${number(count.total)}` });
  }

  // what the index holds against what it would hold when full: OK when full, info while an update has more to do
  function indexedRow(page, name, n, kind, docs) {
    const total = page.checks.search_pending?.counts?.[kind];
    const busy = page.pending.has("search_pending");
    if (total == null) return h(Row, { state: "info", name, docs, busy, value: number(n) });
    return h(Row, { state: n >= total ? "ok" : "info", name, docs, busy, value: `${number(n)} / ${number(total)}` });
  }

  // StashNet's own tasks, the same as in Settings → Tasks → Plugin Tasks: the updates of the features that are on,
  // and Back up, which needs none
  function taskButtons({ facesOn, searchOn, textOn }, jobs, reload) {
    const button = (on, task, label = task) => on && h(TaskButton, { label, job: jobs[task], run: () => runTask(task), done: reload });
    return h(Row, { name: "StashNet tasks", sub: "The same tasks as in Settings → Tasks → Plugin Tasks." },
      button(facesOn, "Update performer gallery"), button(searchOn, "Update search index"), button(textOn, "Read text"),
      button(true, BACKUP_TASK, "Back up"));
  }

  function FacesSection({ page, data, save }) {
    const { checks } = page;
    const learning = data.features?.faces;
    const learnsNothing = learning === "databases";
    const readsPreviews = learning === "one" || learning === "previews";  // faces from what Stash generated
    return h(Section, { title: "Performers", docs: "features/performers/" },
      h(Indexes, { data, reload: page.reload }),
      h(FoldCard, { title: "Steps", checking: page.checking, summary: learnsNothing ? "Performer indexes only"
        : `Performer gallery ${number(data.faces.performers)} performers` },
        !learnsNothing && generatedRow(page, "scene_covers", "Scene covers", { covers: true }, "scanGenerateCovers"),
        readsPreviews && generatedRow(page, "scene_previews", "Scene previews", { previews: true }, "scanGeneratePreviews"),
        readsPreviews && checks.clip_previews?.total > 0 &&
          generatedRow(page, "clip_previews", "Image clip previews", { clipPreviews: true }, "scanGenerateClipPreviews"),
        updateRow(page, { id: "faces_pending", name: "Performer gallery", task: "Update performer gallery",
          error: data.faces.task_error, label: "Update performers",
          value: learnsNothing ? "Performer indexes only" : `${number(data.faces.performers)} performers`,
          empty: !data.faces.performers && !learnsNothing })),
      h(Suggestions, { data, save }),
      h(FoldCard, { title: "Info", checking: page.checking },
        !learnsNothing && facesLearnedRow(data.faces),
        countRow(page, "performer_pictures", "Performers with a picture", "No performers yet"),
        !learnsNothing && countRow(page, "scenes_with_performers", "Scenes with a performer tagged"),
        checks.images_with_performers?.total > 0 && countRow(page, "images_with_performers", "Images with a performer tagged"),
        checks.performer_faces && missing(checks.performer_faces) > 0 &&
          h(ItemList, { state: "info", name: "Performers not learned yet", check: checks.performer_faces })),
      h(Card, { title: "Items to fix", docs: "reference/troubleshooting/#performer-gallery-is-empty" },
        problemsRow(page, "faces_failed", "Items the performer gallery couldn't read")));
  }

  function SearchSection({ page, data }) {
    const search = data.search;
    return h(Section, { title: "Visual search", docs: "features/content-indexing/" },
      // the same boxes as Performers: Indexes (just your library's for now; shared ones may follow), Steps, Info
      h(FoldCard, { title: "Indexes", summary: "Your library" },
        h(Row, { state: search.scene || search.marker || search.image ? "ok" : "run", name: "Your library",
          value: `${number((search.scene || 0) + (search.marker || 0) + (search.image || 0))} items` })),
      h(FoldCard, { title: "Steps", checking: page.checking },
        generatedRow(page, "scrubber_sprites", "Scrubber sprites", { sprites: true }, "scanGenerateSprites"),
        generatedRow(page, "image_thumbnails", "Image thumbnails", { imageThumbnails: true }, "scanGenerateThumbnails"),
        generatedRow(page, "marker_screenshots", "Marker screenshots", { markers: true, markerScreenshots: true }),
        updateRow(page, { id: "search_pending", name: "Search index", task: "Update search index",
          error: search.task_error, label: "Update index" })),
      h(FoldCard, { title: "Info", checking: page.checking },
        indexedRow(page, "Indexed scenes", search.scene, "scene"),
        indexedRow(page, "Indexed markers", search.marker, "marker"),
        indexedRow(page, "Indexed images", search.image, "image"),
        search.learn_tags !== false &&
          indexedRow(page, "Indexed tags", search.learned_tags, "tags", "features/visual-search/#your-tags")),
      h(Card, { title: "Items to fix", docs: "reference/troubleshooting/#visual-search-finds-nothing" },
        problemsRow(page, "markers_past_end", "Markers starting after their video ends"),
        problemsRow(page, "search_unreadable", "Items that can't be read"),
        problemsRow(page, "search_failed", "Items that failed to index")));
  }

  function TextSection({ page, data }) {
    const ocr = data.search.ocr;
    return h(Section, { title: "Text reading", docs: "features/text-reading/" },
      h(FoldCard, { title: "Steps", checking: page.checking },
        updateRow(page, { id: "text_pending", name: "Read text", task: "Read text", error: ocr?.task_error,
          label: "Read text" })),
      h(FoldCard, { title: "Info", checking: page.checking, summary: textSummary(page, ocr) },
        textReadRow(page, "Scenes with text read", "scene"),
        textReadRow(page, "Images with text read", "image")),
      h(Card, { title: "Items to fix", docs: "reference/troubleshooting/#text-search-finds-nothing" },
        problemsRow(page, "text_failed", "Items whose text couldn't be read")));
  }

  // Auto-update's modes: [setting, button, what it does]
  const AUTO_MODES = [
    ["off", "Off", "The updates run only when you start them."],
    ["on", "On", "Updates the features that are on a minute after you add, edit or delete something, and once a day."],
    ["relaxed", "Relaxed", "Updates in a few big rounds a day: once nothing has changed for 30 minutes, at most every 6 hours, and once a day."],
  ];
  const autoMode = (data) => data.faces.auto_update.mode || (data.faces.auto_update.on ? "on" : "off");

  // whether a newer StashNet is released (StashNet asks GitHub itself); no row when it can't tell. A Row
  // element itself, not a component, as the fold reads its rows' state.
  function stashNetRow(check) {
    if (!check) return null;
    const newer = check.items[0];
    return h(Row, {
      state: newer ? "warn" : "ok", name: "StashNet", docs: "features/stashnet-page/#general",
      sub: newer && `${newer.installed} is installed; ${newer.id} is out. In Settings → Plugins, click Check for updates, then update.`,
      value: newer ? h(Link, { to: "/settings?tab=plugins" }, "Update in Settings → Plugins") : "Up to date",
    });
  }

  // the programs StashNet reads videos and pictures with, named as in Stash's Settings → System: the paths Stash says
  // it uses, as StashNet uses the same. No rows when Stash doesn't answer.
  const PROGRAMS = { ffmpeg: "FFmpeg", ffprobe: "FFprobe" };
  const stashPrograms = () => gql("{ systemStatus { ffmpegPath ffprobePath } }").then(
    ({ systemStatus }) => ({ ffmpeg: systemStatus.ffmpegPath, ffprobe: systemStatus.ffprobePath }), () => null);
  const missingPrograms = (data) => Object.keys(PROGRAMS).filter((id) => data.programs && !data.programs[id]);
  const programRows = (data) => (data.programs ? Object.keys(PROGRAMS) : []).map((id) => {
    const path = data.programs[id];
    return h(Row, {
      key: id, state: path ? "ok" : "warn", name: PROGRAMS[id],
      docs: !path && "reference/troubleshooting/#ffmpeg-wasnt-found",
      sub: path || `StashNet needs it to read videos and pictures. Set the ${PROGRAMS[id]} executable path in Stash.`,
      value: path ? "Found" : h(Link, { to: "/settings?tab=system" }, "Set it in Settings → System"),
    });
  });

  function Page({ data, settings, jobs, reload, save, pending }) {
    // checks that couldn't be made are left out
    const checks = {};
    (data.checks || []).forEach((check) => { if (check.status !== "unknown") checks[check.id] = check; });
    const off = checks.scan_options ? checks.scan_options.items.map((item) => item.id) : [];
    const page = { checks, off, jobs, checking: pending.size > 0, pending, reload };
    const noNumpy = data.faces.problem === "needs_numpy";
    const newer = checks.stashnet_update?.items[0];  // the newer version, when the plugin source has one
    const features = data.features || {};
    const on = { facesOn: !!features.faces && features.faces !== "off", searchOn: !!features.search, textOn: !!features.text };

    return h(React.Fragment, null,
      h(Features, { data, counts: checks.library?.counts, save }),
      h(StashTasks, { onFinished: reload, actions: taskButtons(on, jobs, reload), docs: "features/stashnet-page/#tasks" }),
      h(Section, { title: "General", docs: "getting-started/configuration/" }, h(FoldCard, {
        title: "Settings", summary: [newer && `StashNet ${newer.id} available`, mlStatus(data, checks.ml_models),
          noNumpy && "numpy not installed",
          ...missingPrograms(data).map((id) => `${PROGRAMS[id]} not found`),
          `Auto-update ${autoMode(data)}`,
          `${workersText(settings, data)} workers`].filter(Boolean).join(" · ") },
        stashNetRow(checks.stashnet_update),
        h(MlServer, { data, models: checks.ml_models, save }),
        h(Row, { state: noNumpy ? "warn" : "ok", name: "numpy", value: noNumpy ? "Not installed" : "Installed",
          docs: noNumpy && "reference/troubleshooting/#numpy-couldnt-be-installed" }),
        ...programRows(data),
        h(Row, {
          state: "info", name: "Auto-update", docs: "features/performers/#auto-update",
          sub: AUTO_MODES.find(([mode]) => mode === autoMode(data))[2],
        }, h(Segments, { label: "Auto-update", options: AUTO_MODES.map(([value, name]) => ({ value, name })),
          isOn: (mode) => mode === autoMode(data), onPick: (mode) => save({ autoUpdate: mode }) })),
        h(Workers, { data, settings, save }))),
      !noNumpy && h(React.Fragment, null,
        on.facesOn && h(FacesSection, { page, data, save }),
        on.searchOn && h(SearchSection, { page, data }),
        on.textOn && h(TextSection, { page, data })),
      h(BackupSection, { jobs, reload }));
  }

  // one group of the Tools page's checks, filled in when it answers; `current()`: whether the page still wants it
  function loadChecks(ids, current, setData, setPending) {
    const fill = (answer) => { if (current()) setData((data) => withChecks(data, answer, ids)); };
    const done = () => { if (current()) setPending((pending) => without(pending, ids)); };
    return health(ids).then(fill, () => {}).finally(done);
  }
  const without = (set, ids) => new Set([...set].filter((id) => !ids.includes(id)));

  // the page's last answer, kept in the browser: drawn at once next time, its rows marked as being checked
  const LAST_ANSWER = "stashnet-tools-page";
  function lastAnswer() {
    try { return JSON.parse(window.localStorage.getItem(LAST_ANSWER)) || null; } catch (e) { return null; }
  }
  function keepAnswer(data) {
    try { window.localStorage.setItem(LAST_ANSWER, JSON.stringify(data)); } catch (e) { /* full or private mode: not kept */ }
  }

  function StashNetPage() {
    const [data, setData] = React.useState(lastAnswer);
    const [error, setError] = React.useState(null);
    const [jobs, setJobs] = React.useState({});
    const [settings, setSettings] = React.useState({});
    const latest = React.useRef(0);
    const [pending, setPending] = React.useState(() => new Set(data ? checkGroups(data.features || {}).flat() : []));
    React.useEffect(() => { if (data && !pending.size) keepAnswer(data); }, [data, pending]);
    // the last answer is drawn at once, its rows marked as being checked; health without checks redraws it in about
    // a second, then the checks, which read the library, come one request per column (and per file check) at once,
    // each filling its rows when it answers
    const reload = React.useCallback(() => {
      const asked = ++latest.current;  // an answer to an older reload, still under way, is dropped
      setPending((current) => new Set([...current, ...checkGroups(lastAnswer()?.features || {}).flat()]));
      return Promise.all([health(), runningTasks().catch(() => ({})), pluginSettings().catch(() => ({})), stashPrograms()]).then(
        ([result, running, saved, programs]) => {
          if (asked !== latest.current) return null;
          setData((current) => ({ ...result, programs, checks: current?.checks || [] }));
          setJobs(running); setSettings(saved); setError(null);
          const groups = checkGroups(result.features || {});
          setPending(new Set(groups.flat()));
          const current = () => asked === latest.current;
          return Promise.all(groups.map((ids) => loadChecks(ids, current, setData, setPending)));
        },
        (e) => { if (asked === latest.current) { setError(e.message); setPending(new Set()); } });
    }, []);
    React.useEffect(() => { reload(); }, [reload]);
    // a setting shows as saved at once; only the checks it changes are made again, in the background
    const save = React.useCallback(async (changes) => {
      await saveSettings(changes);
      setSettings((current) => ({ ...current, ...changes }));
      setData((current) => showSaved(current, changes));
      const ids = [...new Set(Object.keys(changes).flatMap((key) => RECHECK[key] || []))];
      if (!ids.length) return;
      const asked = ++latest.current;
      setPending((current) => new Set([...current, ...ids]));
      health(ids).then((result) => {
        if (asked === latest.current) setData((current) => withChecks({ ...result, programs: current.programs, checks: current.checks }, result, ids));
      }, () => {}).finally(() => { if (asked === latest.current) setPending((current) => without(current, ids)); });
    }, []);

    let body = Loading ? h(Loading, { message: "Checking your library…" }) : h("p", { className: "text-muted" }, "Checking your library…");
    if (data) body = h(Page, { data, settings, jobs, reload, save, pending });
    if (error) {
      // the plugin itself didn't answer: usually Stash can't run python3
      body = h(Card, null, h(Row, { state: "warn", name: "StashNet can't run", sub: error }));
    }
    return h("div", { className: "container-fluid stashnet-page", ref: (el) => readTheme(el, "sn") }, h(Title, { text: "StashNet", docs: `${DOCS}features/stashnet-page/`, to: PLAYGROUND, toLabel: "Playground", version: data?.version, repo: "evolite/stashnet" }), body);
  }

