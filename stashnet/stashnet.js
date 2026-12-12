// StashNet's page in Stash: what health {checks: true} reports, in the order a new user sets things up.
// It draws with Stash's own classes, so it follows the user's theme.
(function () {
  const api = window.PluginApi;
  if (!api) return;
  const React = api.React;
  const h = React.createElement;
  const { Link } = api.libraries.ReactRouterDOM;

  const PLUGIN = "stashnet";
  const PATH = "/plugins/stashnet";
  const GUIDE = "https://evolite.github.io/stashnet/getting-started/tldr/";

  async function gql(query, variables) {
    const response = await fetch(new URL("graphql", document.baseURI), {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ query, variables }),
    });
    const body = await response.json();
    if (body.errors) throw new Error(body.errors[0].message);
    return body.data;
  }

  const health = () =>
    gql("mutation($a: Map) { runPluginOperation(plugin_id: \"stashnet\", args: $a) }", {
      a: { mode: "health", checks: true },
    }).then((data) => data.runPluginOperation);

  // the jobs of StashNet's own tasks that are queued or running, by task name
  const runningTasks = () => gql("{ jobQueue { id description } }").then(({ jobQueue }) => Object.fromEntries(
    (jobQueue || []).map((job) => [String(job.description).replace("Running plugin task: ", ""), job.id])));

  const runTask = (name) =>
    gql("mutation($p: ID!, $t: String!) { runPluginTask(plugin_id: $p, task_name: $t) }", { p: PLUGIN, t: name })
      .then((data) => data.runPluginTask);

  const generate = (input) =>
    gql("mutation($i: GenerateMetadataInput!) { metadataGenerate(input: $i) }", { i: input })
      .then((data) => data.metadataGenerate);

  async function turnOnScanOption(option) {
    const { configuration } = await gql("{ configuration { ui } }");
    const defaults = (configuration.ui || {}).taskDefaults || {};
    await gql("mutation($v: Any) { configureUISetting(key: \"taskDefaults\", value: $v) }", {
      v: { ...defaults, scan: { ...defaults.scan, [option]: true } },
    });
  }

  async function addDatabase(url) {
    const { configuration } = await gql("{ configuration { plugins } }");
    const settings = (configuration.plugins || {})[PLUGIN] || {};
    const urls = String(settings.databaseUrls || "").split(/\s+/).filter(Boolean);
    if (!urls.includes(url)) urls.push(url);
    await gql("mutation($i: Map!) { configurePlugin(plugin_id: \"stashnet\", input: $i) }", {
      i: { ...settings, databaseUrls: urls.join("\n") },
    });
  }

  async function waitForJob(id, alive) {
    while (alive.current) {
      await new Promise((resolve) => setTimeout(resolve, 3000));
      const { jobQueue } = await gql("{ jobQueue { id } }");
      if (!(jobQueue || []).some((job) => job.id === id)) return;
    }
  }

  const number = (value) => Number(value || 0).toLocaleString("en-US");
  const missing = (check) => check.total - check.ok;
  const BADGES = { ok: ["success", "OK"], warn: ["warning", "Fix"], run: ["warning", "Run"], info: ["info", "Info"] };

  function Badge({ state }) {
    const [variant, label] = BADGES[state];
    return h("span", { className: `badge badge-${variant}` }, label);
  }

  function Row({ state, name, sub, value, children }) {
    return h("div", { className: "stashnet-row" },
      h("div", null, state && h(Badge, { state })),
      h("div", null, name, sub && h("div", { className: "small text-muted" }, sub)),
      h("div", { className: "stashnet-value" }, value),
      h("div", { className: "stashnet-actions" }, children));
  }

  function Card({ title, children }) {
    const rows = React.Children.toArray(children);
    if (!rows.length) return null;
    return h(React.Fragment, null,
      title && h("h6", { className: "text-muted mt-3" }, title),
      h("div", { className: "card stashnet-card" }, rows));
  }

  // A button for work Stash queues: it stays "Queued" until the job is done and the page has been checked again.
  function TaskButton({ label, run, primary, done, job }) {
    const [state, setState] = React.useState(null);
    const alive = React.useRef(true);
    React.useEffect(() => () => { alive.current = false; }, []);
    React.useEffect(() => { if (job) follow(() => job, "Running"); }, [job]);
    async function follow(start, label = "Queued") {
      setState(label);
      try {
        await waitForJob(await start(), alive);
        if (alive.current) await done();
        if (alive.current) setState(null);
      } catch (error) {
        if (alive.current) setState(error.message);
      }
    }
    return h("button", {
      type: "button",
      className: `btn btn-sm ${primary ? "btn-primary" : "btn-secondary"}`,
      disabled: state === "Queued" || state === "Running",
      onClick: () => follow(run),
    }, state || label);
  }

  const PATHS = { scene: "scenes", image: "images", performer: "performers" };

  function itemLink(item) {
    if (item.type === "marker") {
      const marker = item.name ? `Marker ${item.id}: ${item.name}` : `Marker ${item.id}`;
      return item.scene ? h(Link, { to: `/scenes/${item.scene}` }, marker) : marker;
    }
    const label = item.name || `${item.type[0].toUpperCase()}${item.type.slice(1)} ${item.id}`;
    return PATHS[item.type] ? h(Link, { to: `/${PATHS[item.type]}/${item.id}` }, label) : label;
  }

  // One line with a count; the items (health sends at most 50) open under it.
  function ItemList({ state, name, check }) {
    const count = missing(check);
    return h("details", { className: "stashnet-list" },
      h("summary", null,
        h(Row, { state, name, value: number(count) }, h("span", { className: "btn btn-sm btn-secondary" }, "List"))),
      check.items.map((item) =>
        h(Row, { key: `${item.type}${item.id}`, name: itemLink(item), sub: item.error })),
      count > check.items.length && h(Row, { name: `${number(count - check.items.length)} more` }));
  }

  function Databases({ data, reload }) {
    const [url, setUrl] = React.useState("");
    const [note, setNote] = React.useState(null);
    async function add(event) {
      event.preventDefault();
      try {
        await addDatabase(url.trim());
        setUrl("");
        setNote("Added. Update faces downloads it.");
        await reload();
      } catch (error) {
        setNote(error.message);
      }
    }
    const rows = [{ site: "Your library", performers: data.performers }, ...(data.external || [])];
    return h(Card, { title: "Face databases" },
      rows.map((db) => h(Row, {
        key: db.site, state: db.performers ? "ok" : "run", name: db.site,
        value: `${number(db.performers)} performers`,
      })),
      h("form", { className: "stashnet-add", onSubmit: add },
        h("input", {
          className: "form-control form-control-sm", type: "url", required: true, value: url,
          "aria-label": "Database link", placeholder: "Link to a database .zip",
          onChange: (event) => setUrl(event.target.value),
        }),
        h("button", { className: "btn btn-sm btn-secondary", type: "submit" }, "Add database")),
      note && h("div", { className: "small text-muted pb-2" }, note));
  }

  function Page({ data, jobs, reload }) {
    // checks that couldn't be made are left out
    const checks = {};
    (data.checks || []).forEach((check) => { if (check.status !== "unknown") checks[check.id] = check; });
    const off = checks.scan_options ? checks.scan_options.items.map((item) => item.id) : [];

    // a picture Stash generates: how many there are, whether Scan makes it for new files, and the two buttons
    function generated(id, name, input, option) {
      const check = checks[id];
      if (!check) return null;
      const scanOff = option && off.includes(option);
      return h(Row, {
        state: missing(check) || scanOff ? "warn" : "ok", name,
        sub: option && checks.scan_options && `On scan: ${scanOff ? "off" : "on"}`,
        value: `${number(check.ok)} / ${number(check.total)}`,
      },
        scanOff && h("button", {
          type: "button", className: "btn btn-sm btn-primary",
          onClick: () => turnOnScanOption(option).then(reload),
        }, "Turn on"),
        h(TaskButton, { label: "Generate", run: () => generate(input), done: reload }));
    }

    const count = (id, name, none) => checks[id] && h(Row, {
      state: checks[id].total && !missing(checks[id]) ? "ok" : checks[id].total ? "info" : "warn", name,
      sub: !checks[id].total && none,
      value: `${number(checks[id].ok)} / ${number(checks[id].total)}`,
    });
    const problems = (id, name) => checks[id] && missing(checks[id]) > 0 &&
      h(ItemList, { state: "warn", name, check: checks[id] });

    function update(id, name, task, mode, label, value, empty) {
      const pending = checks[id] ? missing(checks[id]) : 0;
      const failed = !jobs[task] && (data.task_errors || {})[mode];
      return h(Row, {
        state: failed ? "warn" : pending || empty ? "run" : "ok", name, value,
        sub: failed ? `Last run failed: ${failed}` : pending > 0 && `${number(pending)} to read`,
      }, h(TaskButton, { label, primary: pending > 0, job: jobs[task], run: () => runTask(task), done: reload }));
    }

    const models = checks.ml_models;
    let immich = h(Row, { state: "ok", name: "Immich ML", value: models ? "Both models load" : "Reachable" });
    if (data.problem === "ml_unreachable") {
      immich = h(Row, {
        state: "warn", name: "Immich ML", value: "Not reachable",
        sub: h(React.Fragment, null, `${data.ml_url} · the container that runs the models · `,
          h("a", { href: GUIDE, target: "_blank", rel: "noopener" }, "Setup guide")),
      });
    } else if (models && missing(models)) {
      immich = h(Row, {
        state: "warn", name: "Immich ML", value: "A model doesn't load",
        sub: models.items.map((item) => `${item.id}: ${item.error}`).join(" · "),
      });
    }
    const noNumpy = data.problem === "needs_numpy";
    const hours = (data.auto_update || {}).hours;
    const search = data.search || {};

    return h(React.Fragment, null,
      h("h5", { className: "mt-3" }, "Requirements"),
      h(Card, null, immich,
        h(Row, { state: noNumpy ? "warn" : "ok", name: "numpy", value: noNumpy ? "Not installed" : "Installed" })),
      !noNumpy && h("div", { className: "stashnet-columns" },
        h("section", null,
          h("h5", { className: "mt-4" }, "Faces"),
          h(Databases, { data, reload }),
          h(Card, { title: "Steps" },
            generated("scene_covers", "Scene covers", { covers: true }, "scanGenerateCovers"),
            count("performer_pictures", "Performers with a picture", "No performers yet"),
            count("scenes_with_performers", "Scenes with performers"),
            update("faces_pending", "Face gallery", "Update face gallery", "refresh", "Update faces",
              `${number(data.performers)} performers`, !data.performers)),
          h(Card, { title: "Info" },
            checks.performer_faces && missing(checks.performer_faces) > 0 &&
              h(ItemList, { state: "info", name: "Performers without a face", check: checks.performer_faces }),
            checks.images_with_performers && checks.images_with_performers.total > 0 &&
              count("images_with_performers", "Images with performers"),
            h(Row, { state: "info", name: "Auto-update", value: hours > 0 ? `Every ${hours} h` : "Off" })),
          h(Card, { title: "Items to fix" }, problems("faces_failed", "Items the face gallery couldn't read"))),
        h("section", null,
          h("h5", { className: "mt-4" }, "Visual search"),
          h(Card, { title: "Steps" },
            generated("scrubber_sprites", "Scrubber sprites", { sprites: true }, "scanGenerateSprites"),
            generated("image_thumbnails", "Image thumbnails", { imageThumbnails: true }, "scanGenerateThumbnails"),
            generated("marker_screenshots", "Marker screenshots", { markers: true, markerScreenshots: true }),
            update("search_pending", "Search index", "Update search index", "index", "Update index")),
          h(Card, { title: "Info" },
            h(Row, { state: "info", name: "Indexed scenes", value: number(search.scene) }),
            h(Row, { state: "info", name: "Indexed markers", value: number(search.marker) }),
            h(Row, { state: "info", name: "Indexed images", value: number(search.image) })),
          h(Card, { title: "Items to fix" },
            problems("markers_past_end", "Markers starting after their video ends"),
            problems("search_unreadable", "Items that can't be read"),
            problems("search_failed", "Items that failed to index")))));
  }

  function StashNetPage() {
    const [data, setData] = React.useState(null);
    const [error, setError] = React.useState(null);
    const [jobs, setJobs] = React.useState({});
    const reload = React.useCallback(
      () => Promise.all([health(), runningTasks().catch(() => ({}))]).then(
        ([result, running]) => { setData(result); setJobs(running); setError(null); }, (e) => setError(e.message)), []);
    React.useEffect(() => { reload(); }, [reload]);

    let body = h("p", { className: "text-muted" }, "Checking your library…");
    if (data) body = h(Page, { data, jobs, reload });
    if (error) {
      // the plugin itself didn't answer: usually Stash can't run python3
      body = h(Card, null, h(Row, { state: "warn", name: "StashNet can't run", sub: error }));
    }
    return h("div", { className: "container-fluid stashnet-page" }, h("h3", null, "StashNet"), body);
  }

  api.register.route(PATH, StashNetPage);

  // the first section of Settings > Tools holds the playground link; Stash draws Scene Tools with the same one
  const isTools = (node) => React.Children.toArray(node).some((child) => child.props &&
    (child.props.heading?.props?.href === "/playground" || isTools(child.props.children)));

  // under Settings > Tools, drawn like Stash's own entries there; a plugin can't add to the settings sidebar
  api.patch.before("SettingsToolsSection", function (props) {
    if (!isTools(props.children)) return [props];
    const entry = h("div", { key: PLUGIN, className: "setting" },
      h("div", null, h("h3", null, h(Link, { to: PATH }, h("button", { type: "button", className: "btn btn-primary" },
        "StashNet")))),
      h("div"));
    return [{ ...props, children: h(React.Fragment, null, props.children, entry) }];
  });
})();
