// Built by StashNet's kit/build_page.py from the parts in page/ (page/parts.txt): edit them, not this file.
// StashNet's page in Stash: what health {checks: true} reports, in the order a new user sets things up.
// It draws with Stash's own classes, so it follows the user's theme.
(function () {
  const api = window.PluginApi;
  if (!api) return;
  const PLUGIN = "stashnet";
  const PATH = "/plugins/stashnet";
  const DOCS = "https://evolite.github.io/stashnet/";
  const GUIDE = `${DOCS}getting-started/tldr/`;

  // stash-tool-kit: start (kit/tool-kit.js of the StashNet repo, copied by kit/sync.py: edit it there, not here)
  const React = api.React;
  const h = React.createElement;
  const { Link } = api.libraries.ReactRouterDOM;
  // Stash's own react-bootstrap (v1) for buttons, badges, cards, inputs and switches, so they look and behave like
  // Stash's; only the fold boxes are the page's own
  const BS = api.libraries.Bootstrap;
  const { Button, ButtonGroup, Card: BsCard, Dropdown, Form, Modal, ProgressBar } = BS;
  // Stash's toasts for what a click did ("Added …", or what went wrong)
  const NO_TOAST = { success: () => {}, error: (e) => console.error(e) };
  const useToast = () => (api.hooks?.useToast ? api.hooks.useToast() : NO_TOAST);
  const failed = (toast, message) => toast.error(message instanceof Error ? message : new Error(message));

  // Stash's own GraphQL client (PluginApi.utils.StashService), so calls go the way Stash's do; without it (an older
  // Stash), fetch. Nothing is cached: plugins' answers change between calls.
  const STASH = api.utils?.StashService;
  const client = STASH?.getClient && api.libraries.Apollo?.gql ? STASH.getClient() : null;
  const parsed = new Map();
  const document_ = (text) => parsed.get(text) || parsed.set(text, api.libraries.Apollo.gql(text)).get(text);

  async function gql(query, variables) {
    if (client) {
      const mutation = /^\s*mutation\b/.test(query);
      const result = mutation
        ? await client.mutate({ mutation: document_(query), variables, fetchPolicy: "no-cache" })
        : await client.query({ query: document_(query), variables, fetchPolicy: "no-cache" });
      return result.data;
    }
    const response = await fetch(new URL("graphql", document.baseURI), {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ query, variables }),
    });
    const body = await response.json();
    if (body.errors) throw new Error(body.errors[0].message);
    return body.data;
  }

  // Stash's job queue as it changes: every listener gets the whole list on each change. jobsSubscribe sends each
  // job's changes as they happen, as on Settings → Tasks; without it, jobQueue is asked every few seconds.
  const JOB_FIELDS = "id status description progress subTasks";
  const jobFeed = (() => {
    const listeners = new Set();
    let jobs = null, stop = null;
    const gone = new Set();  // jobs that ended while jobQueue was being asked: its answer may still list them
    const emit = (next) => { jobs = next; listeners.forEach((listener) => listener(jobs)); };
    const load = () => {
      gone.clear();
      return gql(`{ jobQueue { ${JOB_FIELDS} } }`).then(({ jobQueue }) => emit((jobQueue || []).filter((j) => !gone.has(j.id))));
    };
    function subscribe() {
      const watch = client.subscribe({ query: document_(`subscription { jobsSubscribe { type job { ${JOB_FIELDS} } } }`) })
        .subscribe({
          next: ({ data }) => {
            const { type, job } = data.jobsSubscribe;
            const others = (jobs || []).filter((j) => j.id !== job.id);
            if (type === "REMOVE") { gone.add(job.id); emit(others); }
            else if (type === "ADD" || (jobs || []).some((j) => j.id === job.id)) emit(type === "ADD" ? [...others, job]
              : (jobs || []).map((j) => (j.id === job.id ? job : j)));
          },
          error: () => { stop = null; if (listeners.size) start(); },  // the socket dropped: pick it up again
        });
      void load().catch(() => {});  // after subscribing, so no change falls between the two
      return () => watch.unsubscribe();
    }
    function poll() {
      let timer, alive = true;
      const next = () => load().catch(() => {}).finally(() => {
        if (alive) timer = setTimeout(next, jobs?.length ? 2000 : 5000);
      });
      void next();
      return () => { alive = false; clearTimeout(timer); };
    }
    const start = () => { stop = client?.subscribe ? subscribe() : poll(); };
    return {
      listen(listener) {
        listeners.add(listener);
        if (!stop) start();
        else if (jobs) listener(jobs);
        return () => {
          listeners.delete(listener);
          if (!listeners.size && stop) { stop(); stop = null; jobs = null; }
        };
      },
      // a job was started here: without the subscription, look at once instead of at the next poll
      started: () => { if (!client?.subscribe) void load().catch(() => {}); },
    };
  })();

  const runTask = (name) =>
    gql("mutation($p: ID!, $t: String!) { runPluginTask(plugin_id: $p, task_name: $t) }", { p: PLUGIN, t: name })
      .then((data) => data.runPluginTask);

  // until job `id` has left Stash's queue (done, stopped or failed), or `alive.current` turns false. A job that's
  // queued is listed (as READY), so one not listed within 5 s has already ended.
  function waitForJob(id, alive) {
    jobFeed.started();
    return new Promise((resolve) => {
      let seen = false, done = false, ticks = 0, stop = null;
      const end = () => {
        if (done) return;
        done = true;
        clearInterval(timer);
        stop?.();
        resolve();
      };
      const timer = setInterval(() => {
        if (!alive.current || (!seen && ++ticks >= 5)) end();
      }, 1000);
      stop = jobFeed.listen((jobs) => {
        const queued = jobs.some((job) => job.id === String(id));
        seen ||= queued;
        if (seen && !queued) end();
      });
      if (done) stop();
    });
  }

  const number = (value) => Number(value || 0).toLocaleString("en-US");
  const missing = (check) => check.total - check.ok;
  const BADGES = { ok: ["success", "OK"], warn: ["warning", "Fix"], run: ["warning", "Run"], info: ["info", "Info"] };

  // a row's state as Stash's own icons: OK its green check (SuccessIcon), Fix the exclamation of a failed job, Run a
  // play button, Info the info circle; badges with their own word (On, Off, Choose) stay words
  function Badge({ state, children }) {
    const [variant, label] = BADGES[state];
    const icon = !children && STATE_ICONS[state]?.();
    if (icon && Icon) return h("span", { className: "stashnet-state", title: label, role: "img", "aria-label": label }, icon);
    return h(BS.Badge, { variant }, children || label);
  }
  const stateIcon = (icon, colour) => icon && h(Icon, { icon, fixedWidth: true, ...colour });
  const STATE_ICONS = {
    ok: () => stateIcon(REGULAR.faCircleCheck || REGULAR.faCheckCircle, { color: "#0f9960" }),
    warn: () => stateIcon(SOLID.faCircleExclamation || SOLID.faExclamationCircle, { className: "text-warning" }),
    run: () => stateIcon(SOLID.faCirclePlay || SOLID.faPlayCircle, { className: "text-warning" }),
    info: () => stateIcon(SOLID.faCircleInfo || SOLID.faInfoCircle, { className: "text-info" }),
  };

  // the page's name, a link to the plugin's other page, and its docs
  // the version comes from the plugin's own answer (health), so a screenshot shows what actually runs. With `repo`
  // (its GitHub repo, "owner/name"), once after an update What's new shows the release's Highlights; that asks GitHub,
  // so the plugin's .yml needs `ui: csp: connect-src: [https://api.github.com]`. A newer version in the plugin's
  // source says so beside the version, linking to Settings → Plugins, where Stash installs it.
  function Title({ text, docs, to, toLabel, version, repo }) {
    const update = useUpdate();
    return h("div", { className: "stashnet-title" },
      h("h3", null, text, version && h("small", { className: "text-muted stashnet-version" }, ` ${version}`),
        update && h("small", { className: "stashnet-version" }, " · ",
          h(Link, { to: "/settings?tab=plugins", title: "Stash installs it: in Settings → Plugins, press Check for updates, then Update" }, `${update} is available`))),
      h("div", { className: "stashnet-links" },
        h(Link, { to }, toLabel),
        h("a", { href: docs, target: "_blank", rel: "noopener noreferrer" }, "Docs")),
      repo && h(WhatsNew, { repo, name: text }));
  }

  // whether version a is newer than b ("0.4.1" > "0.3.0")
  function newer(a, b) {
    const pa = String(a).replace(/^v/, "").split(".").map(Number), pb = String(b).replace(/^v/, "").split(".").map(Number);
    for (let i = 0; i < Math.max(pa.length, pb.length); i++) if ((pa[i] || 0) !== (pb[i] || 0)) return (pa[i] || 0) > (pb[i] || 0);
    return false;
  }

  // GitHub is asked rarely and briefly, only for What's new: a request that takes over 3 seconds is given up, and
  // nothing is shown when it fails.
  const GITHUB_WAIT_MS = 3000;
  const github = (path) => {
    const stop = new AbortController(), timer = setTimeout(() => stop.abort(), GITHUB_WAIT_MS);
    return fetch(`https://api.github.com/repos/${path}`, { signal: stop.signal }).finally(() => clearTimeout(timer));
  };

  // the version the plugin's source (its plugin index) has, when it's newer than the one running; null otherwise.
  // Asking Stash for source_package makes it check the index there and then (its plugins page only asks once you
  // press Check for updates).
  function useUpdate() {
    const running = usePluginVersion();
    const [latest, setLatest] = React.useState(null);
    React.useEffect(() => {
      let alive = true;
      gql("{ installedPackages(type: Plugin) { package_id source_package { version } } }").then(({ installedPackages }) => {
        if (alive) setLatest((installedPackages || []).find((p) => p.package_id === PLUGIN)?.source_package?.version || null);
      }).catch(() => {});
      return () => { alive = false; };
    }, []);
    return latest && running && newer(latest, running) ? latest : null;
  }

  // the bullets under "### Highlights" in a release's notes
  const highlights = (body) => {
    const section = /^#{2,3}\s*Highlights\s*$([\s\S]*?)(?=^#{1,3}\s|^\*\*Full Changelog|(?![\s\S]))/m.exec(body || "");
    return section ? section[1].split("\n").map((line) => /^\s*[-*]\s+(.+)/.exec(line)?.[1]).filter(Boolean) : [];
  };
  const SEEN = "stashnet-seen-version";  // the version whose What's new was shown (or that was installed first)

  // What's new, once after an update: the Highlights of the release the plugin now runs, from its GitHub release, in
  // Stash's own dialog. Nothing on a first install, or when the release has none.
  function WhatsNew({ repo, name }) {
    const installed = usePluginVersion();
    const [notes, setNotes] = React.useState(null);
    const remember = () => { try { window.localStorage.setItem(SEEN, installed); } catch (e) { /* private mode */ } };
    React.useEffect(() => {
      if (!installed) return undefined;
      let seen = null, alive = true;
      try { seen = window.localStorage.getItem(SEEN); } catch (e) { return undefined; }
      if (!seen) { remember(); return undefined; }
      if (!newer(installed, seen)) return undefined;
      // a release without Highlights counts as seen; one GitHub didn't answer for is asked again next time
      github(`${repo}/releases/tags/v${installed}`)
        .then((r) => (r.status === 404 ? {} : r.ok ? r.json() : Promise.reject(new Error(`GitHub answered ${r.status}`))))
        .then((release) => {
          const list = highlights(release.body);
          if (!alive) return;
          if (list.length) setNotes({ list, url: release.html_url });
          else remember();
        }).catch(() => {});
      return () => { alive = false; };
    }, [installed]);
    if (!notes) return null;
    const done = () => { remember(); setNotes(null); };
    return h(Modal, { show: true, onHide: done, className: "ModalComponent" },
      h(Modal.Header, null, h("span", null, `What's new in ${name} ${installed}`)),
      h(Modal.Body, null,
        h("ul", { className: "mb-2" }, notes.list.map((line, i) => h("li", { key: i }, line))),
        h("a", { href: notes.url, target: "_blank", rel: "noopener noreferrer" }, "All release notes")),
      h(Modal.Footer, null, h(Button, { variant: "secondary", onClick: done }, "Got it")));
  }

  // a row's check is being made: Stash's own LoadingIndicator, where the badge goes
  const Loading = api.components?.LoadingIndicator;
  // in the box a state icon takes, so a name doesn't move when its check is done
  function Busy() {
    if (!Loading && !BS.Spinner) return h(Badge, { state: "info" }, "…");
    return h("span", { className: "stashnet-state" }, Loading ? h(Loading, { inline: true, small: true, message: "" })
      : h(BS.Spinner, { animation: "border", size: "sm", role: "status" }));
  }

  // One line of a card: badge, name with its description under it, value, buttons. The ? to its docs ends the
  // description, as on Stash's settings (after the name when there's none). `below`: a full-width line under it.
  // Every row has the same columns: state (empty when it has none), name, value, actions.
  function Row({ state, name, sub, value, docs, below, busy, children }) {
    const help = docs && h(Help, { docs, about: typeof name === "string" ? name : "this row" });
    return h("div", { className: "stashnet-row" },
      h("div", null, busy ? h(Busy) : state && h(Badge, { state })),
      h("div", null, name, !sub && help, sub && h("div", { className: "small text-muted" }, sub, help)),
      h("div", { className: "stashnet-value" }, value),
      h("div", { className: "stashnet-actions" }, children),
      below && h("div", { className: "stashnet-below" }, below));
  }

  // The user's theme as Stash draws it: read from hidden elements with Stash's own classes, and kept as variables
  // on the page, so every colour, line and corner here follows the theme (a theme styles .btn-primary and .card,
  // often not Bootstrap's --primary variable). After a hard reload the page can draw before the theme's stylesheet
  // has loaded, so it's read again when the page has loaded and whenever a stylesheet is added or loads.
  function readTheme(el, prefix) {
    if (!el || el.dataset.theme) return;
    el.dataset.theme = "read";
    const read = () => { if (el.isConnected) readThemeNow(el, prefix); else watch.disconnect(); };
    const again = () => requestAnimationFrame(read);
    const listen = (node) => { if (node.tagName === "LINK") node.addEventListener("load", again, { once: true }); };
    const watch = new MutationObserver((changes) => {
      changes.forEach((change) => change.addedNodes.forEach(listen));
      again();
    });
    watch.observe(document.head, { childList: true });
    document.querySelectorAll("link[rel='stylesheet']").forEach(listen);
    if (document.readyState !== "complete") window.addEventListener("load", again, { once: true });
    read();
  }

  function readThemeNow(el, prefix) {
    const probe = (tag, className) => {
      const e = document.createElement(tag);
      e.className = className;
      e.style.cssText = "position:absolute;visibility:hidden;pointer-events:none";
      el.appendChild(e);
      const s = getComputedStyle(e);
      const out = { bg: s.backgroundColor, color: s.color, border: s.borderTopColor, radius: s.borderTopLeftRadius };
      e.remove();
      return out;
    };
    const button = probe("button", "btn btn-primary"), card = probe("div", "card");
    const vars = {
      accent: button.bg, "accent-text": button.color, card: card.bg, line: card.border, radius: card.radius,
      muted: probe("span", "text-muted").color, success: probe("span", "text-success").color,
      warning: probe("span", "text-warning").color, danger: probe("span", "text-danger").color,
    };
    for (const [name, value] of Object.entries(vars)) if (value) el.style.setProperty(`--${prefix}-${name}`, value);
  }

  // Only one of the kit's dropdowns is open at a time: opening one closes the one that was open. A click outside closes
  // it too (Stash's own Dropdown does that), so every dropdown on a page closes the others.
  let closeOpenMenu = null;
  function useOneOpen() {
    const [show, setShow] = React.useState(false);
    const close = React.useCallback(() => setShow(false), []);
    React.useEffect(() => () => { if (closeOpenMenu === close) closeOpenMenu = null; }, [close]);
    const toggle = (next) => {
      if (next && closeOpenMenu && closeOpenMenu !== close) closeOpenMenu();
      if (next) closeOpenMenu = close;
      else if (closeOpenMenu === close) closeOpenMenu = null;
      setShow(next);
    };
    return [show, toggle];
  }

  // Several on/off choices: Stash's dropdown with one of Stash's switches per line (never two on a line), grouped
  // under small headers by each option's `group`. The button says what's on, by each option's `text` (or name).
  function Toggles({ label, options, isOn, onPick }) {
    const [show, toggle] = useOneOpen();
    const on = options.filter((option) => isOn(option.value));
    const said = on.length === options.length && options.length > 2 ? "All" : on.length ? on.map((o) => o.text || o.name).join(", ") : "None";
    let group;
    const lines = [];
    for (const option of options) {
      if (option.group && option.group !== group) lines.push(h(Dropdown.Header, { key: `group-${option.group}` }, option.group));
      group = option.group;
      // the reason a choice is greyed out goes on its line: a disabled switch can't show a tooltip
      lines.push(h("div", { key: String(option.value), className: "stashnet-toggle", title: option.title },
        h(Form.Check, {
          type: "switch", id: `stashnet-${label}-${option.value}`.replace(/\W+/g, "-"),
          label: option.name, checked: isOn(option.value), disabled: option.disabled,
          onChange: () => onPick(option.value),
        })));
    }
    return h(Dropdown, { className: "stashnet-toggles", show, onToggle: (next) => toggle(next) },
      h(Dropdown.Toggle, { size: "sm", variant: "secondary", "aria-label": `${label}: ${said}` }, said),
      // fixed, so a card that hides what overflows it doesn't cut the menu off
      h(Dropdown.Menu, { alignRight: true, popperConfig: { strategy: "fixed" }, role: "group", "aria-label": label }, lines));
  }

  // Buttons side by side for a setting's choices: one is on (radio), or with `multi` any of them (Toggles).
  function Segments({ label, options, isOn, onPick, multi }) {
    if (multi) return h(Toggles, { label, options, isOn, onPick });
    return h(ButtonGroup, { size: "sm", className: "stashnet-segments", role: "radiogroup", "aria-label": label },
      options.map((option) => h(Button, {
        key: String(option.value), title: option.title, role: "radio", "aria-checked": isOn(option.value),
        disabled: option.disabled, variant: isOn(option.value) ? "primary" : "secondary",
        onClick: () => onPick(option.value),
      }, option.name)));
  }

  // A "?" that opens the docs about what's next to it, with Stash's own question-mark icon.
  const Icon = api.components?.Icon || api.libraries?.ReactFontAwesome?.FontAwesomeIcon;
  const SOLID = api.libraries?.FontAwesomeSolid || {}, REGULAR = api.libraries?.FontAwesomeRegular || {};
  const { faCircleQuestion, faQuestionCircle } = SOLID;
  const QUESTION = faCircleQuestion || faQuestionCircle;
  function Help({ docs, about }) {
    if (!docs) return null;
    return h("a", {
      href: `${DOCS}${docs}`, target: "_blank", rel: "noopener noreferrer",
      title: `Docs: ${about}`, "aria-label": `Docs: ${about}`,
    }, Icon && QUESTION ? h(Icon, { icon: QUESTION }) : "?");
  }
  const Heading = ({ text, docs, className }) => h("h5", { className }, text, h(Help, { docs, about: text }));
  // the section a fold is in, so "Steps" of Performers and of Visual search remember their state apart
  const SectionName = React.createContext("");
  // one part of the page: a heading, then its cards (each with an h6 title)
  const Section = ({ title, docs, children }) => h("section", { className: "stashnet-section" },
    h(Heading, { text: title, docs }), h(SectionName.Provider, { value: title }, children));

  // whether a fold was last left open, kept in the browser (localStorage) across reloads
  function useRemembered(key) {
    const [open, setOpen] = React.useState(() => {
      try { return window.localStorage.getItem(key) === "open"; } catch (e) { return false; }
    });
    const remember = (next) => {
      setOpen(next);
      try { window.localStorage.setItem(key, next ? "open" : "closed"); } catch (e) { /* private mode: not kept */ }
    };
    return [open, remember];
  }

  function Card({ title, docs, children }) {
    const rows = React.Children.toArray(children);
    if (!rows.length) return null;
    return h(React.Fragment, null,
      title && h("h6", { className: "text-muted mt-3" }, title, h(Help, { docs, about: title })),
      h(BsCard, { className: "stashnet-card" }, rows));
  }

  // the state that needs the most: Fix, then Run, then Info, then OK
  const worstState = (states) => ["warn", "run", "info", "ok"].find((state) => states.includes(state)) || "ok";
  const needsYou = (state) => state === "warn" || state === "run";

  // a box that folds open: badge, name, what's chosen or in it, and ▾
  function FoldHead({ badge, name, summary, open, onToggle, attention, disabled }) {
    return h("button", {
      type: "button", className: `stashnet-feature stashnet-feature-closed${open ? " stashnet-open" : ""}${attention ? " stashnet-feature-choose" : ""}`,
      "aria-expanded": open, onClick: onToggle, disabled,
    }, badge, h("span", { className: "stashnet-feature-name" }, name),
      h("span", { className: "text-muted stashnet-feature-choice" }, summary),
      h(Icon, { icon: open ? SOLID.faChevronUp : SOLID.faChevronDown, className: "text-muted", fixedWidth: true }));
  }

  // A card folded to one line, like a feature's box: the worst state in it, its name and a summary. It opens and
  // closes on a click and stays as you last left it; it's also open while you work in it (`attention`: adding or
  // removing an index). One whose rows say Fix or Run is only marked, never opened by itself: checks answer
  // seconds after the page draws, and opening then would move the page.
  // `badge`: another badge than the state's (a gear for settings); `remember: false` for folds that come and go (one
  // per result), which start closed and aren't kept in the browser.
  function Fold({ name, state, summary, attention, busy, badge, remember = true, children }) {
    const section = React.useContext(SectionName);
    const [kept, keep] = useRemembered(`stashnet-fold:${section}/${name}`);
    const [now, setNow] = React.useState(false);
    const [open, setOpen] = remember ? [kept, keep] : [now, setNow];
    const shown = open || attention;
    return h("div", { className: "stashnet-fold" },
      // closed, Info rows (fine, only telling) count as OK: the badge says Fix or Run, or OK
      h(FoldHead, { badge: badge || (busy ? h(Busy) : h(Badge, { state: needsYou(state) ? state : "ok" })), name, summary,
        open: shown, attention: needsYou(state), onToggle: () => setOpen(!shown) }),
      shown && h(BsCard, { className: "stashnet-card" }, children));
  }

  // what a row says in a fold's summary: its name and value, when both are text
  function rowSummary(row) {
    const { name, value, check } = row.props || {};
    let shown = value ?? (check ? number(missing(check)) : null);
    if (row.props?.busy && value == null) shown = "…";
    return typeof name === "string" && (typeof shown === "string" || typeof shown === "number") ? `${name} ${shown}` : null;
  }

  // Card's rows in a Fold; the summary, unless given, is each row's name and value. While its checks are still
  // being made (`checking`) and it has no rows yet, its line is there already, so the page doesn't move when they come.
  function FoldCard({ title, summary, checking, children }) {
    const rows = React.Children.toArray(children);
    if (!rows.length) {
      return checking ? h("div", { className: "stashnet-fold", role: "status" }, h(FoldHead, {
        badge: h(Busy), name: title, summary: "Checking…", open: false, disabled: true,
      })) : null;
    }
    return h(Fold, {
      name: title, busy: rows.some((row) => row.props?.busy),
      state: worstState(rows.map((row) => row.props?.state).filter(Boolean)),
      summary: summary || rows.map(rowSummary).filter(Boolean).join(" · "),
    }, rows);
  }

  // A button for work Stash queues: it stays "Queued" until the job is done and the page has been checked again.
  function TaskButton({ label, run, done, job, title, disabled, variant = "secondary" }) {
    const [state, setState] = React.useState(null);
    const alive = React.useRef(true);
    React.useEffect(() => () => { alive.current = false; }, []);
    React.useEffect(() => { if (job) void follow(() => job, "Running"); }, [job]);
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
    return h(Button, {
      size: "sm", variant: variant,  // an action, as Stash's task buttons; danger for one that replaces something
      disabled: disabled || state === "Queued" || state === "Running",
      title,
      onClick: () => follow(run),
    }, state || label);
  }

  // Asks before something that can't be undone easily, in Stash's own dialog: Cancel, and the action (danger by default)
  function Confirm({ title, text, action, variant = "danger", onCancel, onConfirm }) {
    return h(Modal, { show: true, onHide: onCancel },
      h(Modal.Header, { closeButton: true }, h(Modal.Title, null, title)),
      h(Modal.Body, null, text),
      h(Modal.Footer, null,
        h(Button, { variant: "secondary", onClick: onCancel }, "Cancel"),
        h(Button, { variant: variant, onClick: onConfirm }, action)));
  }

  // Stash's own task queue, as Settings → Tasks shows it: only while something is queued or running. `onFinished`
  // hears the descriptions of the tasks that ended (a page checks again, as they may have changed what it counts).
  function StashTasks({ onFinished, actions, docs = "features/stashnet-page/#tasks" }) {
    const [jobs, setJobs] = React.useState([]);
    const seen = React.useRef(new Map());
    const heard = React.useRef(onFinished);
    heard.current = onFinished;
    React.useEffect(() => jobFeed.listen((now) => {
      const ids = new Set(now.map((job) => job.id));
      const ended = [...seen.current].filter(([id]) => !ids.has(id)).map(([, description]) => description);
      if (ended.length) heard.current(ended);
      seen.current = new Map(now.map((job) => [job.id, String(job.description)]));
      setJobs(now);
    }), []);
    if (!jobs.length && !actions) return null;
    return h(Section, { title: "Tasks", docs: docs }, h(Card, null,
      actions,
      jobs.map((job) => {
        const percent = job.progress == null ? null : Math.round(job.progress * 100);
        const name = String(job.description).replace("Running plugin task: ", "");
        return h(Row, {
          key: job.id, state: job.status === "RUNNING" ? "run" : "info", name,
          sub: h(React.Fragment, null,
            percent != null && h(ProgressBar, { now: percent, className: "stashnet-progress", "aria-hidden": true }),
            (job.subTasks || []).slice(-1).join("") || (job.status === "READY" ? "Waiting" : null)),
          value: jobValue(job, percent),
        }, h(Button, {  // Stash's own Stop in its task list: an icon, off while stopping
          className: "minimal stop", size: "sm", title: "Stop", "aria-label": "Stop", disabled: job.status === "STOPPING",
          onClick: () => gql("mutation($id: ID!) { stopJob(job_id: $id) }", { id: job.id }).catch(() => {}),
        }, h(Icon, { icon: SOLID.faTimes })));
      }),
      h("div", { className: "small text-muted stashnet-tasks-link" },
        h(Link, { to: "/settings?tab=tasks" }, "All tasks and their log in Settings → Tasks"))));
  }

  // the plugin's installed version, as Stash lists it, for the title (null until known)
  function usePluginVersion() {
    const [version, setVersion] = React.useState(null);
    React.useEffect(() => {
      let alive = true;
      gql("{ plugins { id version } }").then(({ plugins }) => {
        if (alive) setVersion((plugins || []).find((p) => p.id === PLUGIN)?.version || null);
      }).catch(() => {});
      return () => { alive = false; };
    }, []);
    return version;
  }

  // a Stash task's state, for its row
  function jobValue(job, percent) {
    if (job.status === "STOPPING") return "Stopping…";
    if (percent != null) return `${percent}%`;
    return job.status === "READY" ? "Queued" : "Running";
  }

  // A switch that saves one setting when it's clicked; greyed out while it saves.
  function Switch({ id, label, on, onChange }) {
    const [busy, setBusy] = React.useState(false);
    return h(Form.Check, {
      type: "switch", id, label: "", "aria-label": label, checked: on, disabled: busy,
      onChange: async () => { setBusy(true); try { await onChange(!on); } finally { setBusy(false); } },
    });
  }

  // entries under Settings > Tools, drawn like Stash's own there ([path, label] each); a plugin can't add to the
  // settings sidebar. The first section there holds the playground link; Stash draws Scene Tools with the same one.
  const isTools = (node) => React.Children.toArray(node).some((child) => child.props &&
    (child.props.heading?.props?.href === "/playground" || isTools(child.props.children)));
  function addToolsEntries(entries) {
    api.patch.before("SettingsToolsSection", function (props) {
      if (!isTools(props.children)) return [props];
      const entry = (to, label) => h("div", { key: to, className: "setting" },
        h("div", null, h("h3", null, h(Link, { to }, h("button", { type: "button", className: "btn btn-primary" },
          label)))),
        h("div"));
      return [{ ...props, children: h(React.Fragment, null, props.children, ...entries.map(([to, label]) => entry(to, label))) }];
    });
  }
  // stash-tool-kit: end

  const { InputGroup } = BS;

  // stashnet-client: start (kit/stashnet-client.js of the StashNet repo, copied by kit/sync.py: edit it there, not here)
  const STASHNET_PATH = "/plugins/stashnet";  // StashNet's page, for a link to it
  const STASHNET_DOCS = "https://evolite.github.io/stashnet/";
  const STASHNET_ASK = 'mutation StashNetAsk($args: Map) { runPluginOperation(plugin_id: "stashnet", args: $args) }';

  // { ask(args), health(), can(capability, minApi) } over `run(query, variables)`, which returns the mutation's
  // data (the tool-page kit's gql, or Apollo's client.mutate(...).then((r) => r.data)). health() is asked once and
  // shared until refresh is true; a failed ask isn't kept.
  function stashNetClient(run) {
    const ask = (args) => run(STASHNET_ASK, { args }).then((data) => data.runPluginOperation);
    let asked = null;
    const health = (refresh = false) => {
      if (refresh || !asked) asked = ask({ mode: "health" }).catch((e) => { asked = null; throw e; });
      return asked;
    };
    // whether StashNet's health answer offers a capability (a mode or a feature): detect features from the answer,
    // and only raise minApi for a change that breaks
    const can = (answer, capability, minApi = 2) =>
      (answer?.api ?? 0) >= minApi && (answer?.capabilities || []).includes(capability);
    return { ask, health, can };
  }

  // Every problem StashNet answers with (docs: developers/plugin-api-troubleshooting), in plain words with where to
  // fix it. The words name StashNet's own pages, so any plugin can show them.
  const STASHNET_PROBLEMS = {
    needs_numpy: ["StashNet couldn't install numpy, which it needs. It installs it once, with internet.", "getting-started/installation/"],
    ml_unreachable: ["StashNet can't reach the ML server. Is it running? Its address is in StashNet's plugin settings.", "getting-started/configuration/"],
    faces_model: ["The ML server can't run the performer model.", "getting-started/configuration/"],
    search_model: ["The ML server can't run the search model.", "getting-started/configuration/"],
    ocr_model: ["The ML server can't run the text reading model. Update it.", "features/text-reading/"],
    gallery_empty: ["StashNet has learned no performers yet. Run Update performer gallery on the StashNet page, or add a performer index.", "features/performers/"],
    not_learned: ["StashNet doesn't know this performer's face yet. Give them a clear profile picture or add them to scenes, then run Update performer gallery on the StashNet page.", "features/performers/"],
    no_face: ["No face is clear enough in this picture.", "features/performers/"],
    index_empty: ["StashNet has indexed nothing yet. Run Update search index on the StashNet page.", "features/similar/"],
    nothing_liked: ["Nothing rated, O-counted or hearted is in StashNet's search index yet.", "features/similar/#for-you"],
    unknown_tag: ["Stash has no tag by that name or alias. Check the spelling.", "features/tag-review/"],
    too_few: ["Fewer than 10 scenes, markers and images with this tag are in StashNet's search index: too little to learn from. Pick a tag with more, or run Update search index on the StashNet page.", "features/tag-review/"],
    has_markers: ["This scene already has markers. Suggestions are only made for scenes without.", null],
    no_examples: ["Nothing with this tag is in StashNet's search index, so there is nothing to learn from. Tag some scenes or add markers, then run Update search index on the StashNet page.", "features/tag-review/"],
    unreadable: ["No picture can be read from this item: its file is gone or broken.", null],
    not_indexed: ["This was added since StashNet's last index update. Run Update search index on the StashNet page.", "features/similar/"],
    not_video: ["This is a still image, or a scene without a file.", null],
    ocr_off: ["Text reading is off. Turn it on under Features on the StashNet page.", "features/text-reading/"],
    faces_off: ["Performers is off. Turn it on under Features on the StashNet page.", "features/performers/"],
    search_off: ["Visual search is off. Turn it on under Features on the StashNet page.", "features/similar/"],
    nothing_read: ["StashNet hasn't read any text yet. Run Read text on the StashNet page.", "features/text-reading/"],
    not_read: ["This was added or changed since StashNet last read text. Run Read text on the StashNet page.", "features/text-reading/"],
    too_long: ["This is longer than Text reading's longest scene or clip, so its text isn't read.", "features/text-reading/"],
    type_not_indexed: ["That kind isn't in StashNet's search index. Add it under Features → Visual search → Index.", "features/similar/"],
    index_unreachable: ["Couldn't download the index. Check the link.", "developers/index-format/"],
    not_an_index: ["That file isn't a performer index or a catalog.", "developers/index-format/"],
    wrong_model: ["That index was made with another model, so StashNet can't use it.", "developers/index-format/"],
    index_damaged: ["The download was damaged: it doesn't match the catalog. Try again later.", "developers/index-format/"],
    site_taken: ["Another performer index already uses that site.", "developers/index-format/"],
    catalog_unreachable: ["That catalog can't be reached right now, or isn't a catalog. Try again later.", "developers/index-format/"],
    not_removable: ["StashNet didn't add that folder, so it leaves it alone. Remove it by hand.", "developers/index-format/"],
    not_a_url: ["That isn't a web address: it starts with http:// or https://.", null],
  };

  // { text, docs } for a problem StashNet answered with; one it doesn't know yet (a newer StashNet) gets a general
  // sentence and the troubleshooting page, never the code itself
  function stashNetProblem(problem) {
    const [text, docs] = STASHNET_PROBLEMS[problem] || ["StashNet can't answer this right now. Its page says why.", "developers/plugin-api-troubleshooting/"];
    return { text, docs: docs && `${STASHNET_DOCS}${docs}` };
  }
  // stashnet-client: end
  const { ask, can } = stashNetClient(gql);
  const health = (checks) => ask(checks ? { mode: "health", checks } : { mode: "health" });

  // the jobs of StashNet's own tasks that are queued or running, by task name
  const runningTasks = () => gql("{ jobQueue { id description } }").then(({ jobQueue }) => Object.fromEntries(
    (jobQueue || []).map((job) => [String(job.description).replace("Running plugin task: ", ""), job.id])));

  const generate = (input) =>
    gql("mutation($i: GenerateMetadataInput!) { metadataGenerate(input: $i) }", { i: input })
      .then((data) => data.metadataGenerate);

  async function turnOnScanOption(option) {
    const { configuration } = await gql("{ configuration { ui } }");
    const defaults = configuration.ui?.taskDefaults || {};
    await gql("mutation($v: Any) { configureUISetting(key: \"taskDefaults\", value: $v) }", {
      v: { ...defaults, scan: { ...defaults.scan, [option]: true } },
    });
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
  function ItemList({ state, name, check, busy }) {
    const count = missing(check);
    return h("details", { className: "stashnet-list" },
      h("summary", null,
        h(Row, { state, name, busy, value: number(count) }, h("span", { className: "btn btn-sm btn-secondary" }, "List"))),
      check.items.map((item) =>
        h(Row, { key: `${item.type}${item.id}`, name: itemLink(item), sub: item.error })),
      count > check.items.length && h(Row, { name: `${number(count - check.items.length)} more` }));
  }

  const day = (seconds) => new Date(seconds * 1000).toLocaleDateString(undefined, { dateStyle: "medium" });
  // "Version 2 · Dec 12, 2026": what an index's publisher says about it
  const versionLine = (db) => [db.version && `Version ${db.version}`, db.updated_at && day(db.updated_at)]
    .filter(Boolean).join(" · ") || null;
  const megabytes = (bytes) => `${Math.max(1, Math.round(bytes / 1e6))} MB`;

  // What removing an index does, said before it happens.
  function removeMessage(db) {
    const people = `${number(db.performers)} people`;
    if (db.catalog) {
      return [`Remove the catalog ${db.name}?`,
        "It's removed with every index you added from it, and their people are deleted."];
    }
    if (db.source === "catalog") {
      return [`Remove ${db.name}?`, `Its ${people} are deleted. Add it again under Indexes to get it back.`];
    }
    return [`Remove ${db.name}?`, `Its ${people} are deleted. Add the link again to get them back.`];
  }

  function ConfirmRemove({ db, onCancel, onConfirm }) {
    const [title, text] = removeMessage(db);
    return h(Confirm, { title, text, action: "Remove", onCancel, onConfirm });
  }

  const minutesText = (minutes) => (minutes >= 60 ? `${minutes / 60} h` : `${minutes} min`);
  // the Workers setting as the Settings summary shows it: the number, or Auto with what it comes to
  const workersText = (settings, data) => Number(settings.workers) || `Auto (${autoWorkers(data)})`;
  // Workers' Auto: half the CPU cores Stash can use
  const autoWorkers = (data) => Math.max(1, Math.floor(data.cpus / 2));

  function Indexes({ data, reload }) {
    const [url, setUrl] = React.useState("");
    const toast = useToast();
    const [busy, setBusy] = React.useState(null);
    const [removing, setRemoving] = React.useState(null);
    const [sources, setSources] = React.useState([]);
    const [catalogs, setCatalogs] = React.useState([]);
    const loadSources = () => ask({ mode: "sources" })
      .then((result) => { setSources(result.sources || []); setCatalogs(result.catalogs || []); })
      .catch(() => { setSources([]); setCatalogs([]); });
    React.useEffect(() => { void loadSources(); }, []);

    async function run(key, args, done) {
      setBusy(key);
      try {
        const result = await ask(args);
        if (result.problem) {
          failed(toast, stashNetProblem(result.problem).text);
        } else {
          done(result);
          await Promise.all([reload(), loadSources()]);
        }
      } catch (error) {
        failed(toast, error);
      }
      setBusy(null);
    }
    function addLink(event) {
      event.preventDefault();
      void run("link", { mode: "add_index", url: url.trim() }, (result) => {
        setUrl("");
        toast.success(result.catalog
          ? `Added the catalog ${result.catalog.name}: ${number(result.catalog.indexes)} indexes to choose from.`
          : `Added ${result.site}: ${number(result.performers)} people.`);
      });
    }
    function addSource(source) {
      void run(sourceKey(source), { mode: "add_index", source: source.site, catalog: source.catalog || undefined }, (result) =>
        toast.success(`Added ${source.name}: ${number(result.performers)} people.`));
    }
    async function remove(db) {
      setRemoving(null);
      try {
        const result = await ask(db.catalog ? { mode: "remove_index", catalog: db.catalog }
          : { mode: "remove_index", site: db.site });
        if (result.problem) failed(toast, `${db.name} can't be removed here.`);
        else toast.success(`Removed ${db.name}.`);
        await Promise.all([reload(), loadSources()]);
      } catch (error) {
        failed(toast, error);
      }
    }

    const rows = [{ site: "Your library", name: "Your library", performers: data.faces.performers, local: true },
      ...data.faces.external];
    const notLearned = (db) => db.local && !db.performers && ["databases", null].includes(data.faces.learning);
    const dbState = (db) => {
      if (db.performers) return "ok";
      return notLearned(db) ? "info" : "run";
    };
    const available = sources.filter((source) => !source.added);
    const sourceKey = (source) => `${source.catalog || ""}|${source.site}`;
    const catalogName = (url) => catalogs.find((catalog) => catalog.url === url)?.name || url;
    function dbRow(db, name) {
      return h(Row, {
        key: db.site, state: dbState(db), name: name || db.name || db.site,
        sub: versionLine(db), value: notLearned(db) ? "Not learned" : `${number(db.performers)} performers`,
      }, ["catalog", "link"].includes(db.source) && h(Button, {
        size: "sm", variant: "danger", onClick: () => setRemoving(db),
      }, "Remove"));
    }
    function addRow(source, name) {
      return h(Row, {
        key: `add-${sourceKey(source)}`, state: "info", name: name || source.name,
        sub: [source.catalog && `From ${catalogName(source.catalog)}`, source.bytes && `${megabytes(source.bytes)} download`,
            source.version && `Version ${source.version}`].filter(Boolean).join(" · "),
        value: `${number(source.performers)} performers`,
      }, h(Button, {
        size: "sm", variant: "secondary", disabled: busy !== null,
        onClick: () => addSource(source),
      }, busy === sourceKey(source) ? "Adding…" : "Add"));
    }
    // your library, then the indexes added, then those a catalog offers
    const local = rows.filter((db) => db.local);
    const added = rows.filter((db) => !db.local);
    // closed: the worst state of its rows, and the indexes in it
    const states = rows.map(dbState).concat(catalogs.map((catalog) => (catalog.problem ? "warn" : "ok")));
    return h(Fold, {
      name: "Indexes", state: worstState(states), attention: !!busy || !!removing,
      summary: rows.filter((db) => db.performers).map((db) => db.name || db.site).join(", ") || "None yet",
    },
      local.map((db) => dbRow(db)),
      added.map((db) => dbRow(db)),
      available.map((source) => addRow(source)),
      catalogs.map((catalog) => h(Row, {
        key: `catalog-${catalog.url}`, state: catalog.problem ? "warn" : "info", name: `Catalog: ${catalog.name}`,
        sub: catalog.problem ? `${catalog.url} · can't be reached right now` : catalog.url,
      }, h(Button, {
        size: "sm", variant: "danger", onClick: () => setRemoving({ ...catalog, catalog: catalog.url }),
      }, "Remove"))),
      h(Form, { className: "stashnet-add", onSubmit: addLink },
        h(InputGroup, { size: "sm" },
          h(Form.Control, {
            type: "url", required: true, value: url,
            "aria-label": "Index or catalog web address", placeholder: "Web address of an index .zip or catalog (https://…)",
            onChange: (event) => setUrl(event.target.value),
          }),
          h(InputGroup.Append, null, h(Button, { variant: "secondary", type: "submit", disabled: busy !== null },
            busy === "link" ? "Adding…" : "Add"))),
        h(Help, { docs: "developers/index-format/#add-an-index", about: "Adding an index" })),
      h("div", { className: "small text-muted pb-2" },
        "Local .zip: unzip into <Stash config>/stashnet/external/<name>/, then press Reload plugins in ",
        h(Link, { to: "/settings?tab=plugins" }, "Settings → Plugins"), "."),
      removing && h(ConfirmRemove, {
        db: removing, onCancel: () => setRemoving(null), onConfirm: () => remove(removing),
      }));
  }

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
        sub: "Judged against how you rate: your top quarter of ratings is a favourite, your bottom tenth a dislike, in between counts for nothing. O's, hearts and posts watched to the end in StashGifs are favourites too. For you keeps each one's look, so it still counts once deleted.",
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
    if ("autoUpdate" in changes) next.faces.auto_update = { ...next.faces.auto_update, on: changes.autoUpdate !== "off", mode: changes.autoUpdate };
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

  // what a choice reads, said the same way for every feature: nothing, only what Stash generated, or your files
  const SOURCES = {
    none: { text: "Reads: no files", title: "Nothing is read from your library." },
    generated: { text: "Reads: Stash's previews and thumbnails", title: "Only what Stash generated: covers, marker screenshots, previews and thumbnails. No video file is read." },
    previewsClips: { text: "Reads: Stash's previews and thumbnails; clip files", title: "Scenes from Stash's previews, still images from thumbnails; clips from their video files, as their previews are only 30 s." },
    mixed: { text: "Reads: Stash's sprites and thumbnails; clip files", title: "Scenes from Stash's sprites, still images from thumbnails, markers from their screenshots; clips from their video files." },
    files: { text: "Reads: your video and image files", title: "Frames are decoded from your video and image files: on a NAS, over the network." },
  };
  const TYPICAL = { performers: 1000, scenes: 1000, markers: 3000, images: 10000 };
  // Beside each choice, two bars that flow down the list (a waterfall): how good it is and how long its first update
  // takes (against the slowest choice, for this library). Each bar starts where the choice above ended; the step a
  // choice adds is in colour when it's chosen, what it builds on is faint.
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
                choice.recommended && h(BS.Badge, { variant: "success", className: "ml-2" }, "Recommended"),
                choice.tag && h(BS.Badge, { variant: "info", className: "ml-2" }, choice.tag)),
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
  function FeatureForget({ forget }) {
    const toast = useToast();
    const [asking, setAsking] = React.useState(false);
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
        h("span", { className: "small text-muted" }, forget.sub),
        h(Button, { size: "sm", variant: "danger", onClick: () => setAsking(true) }, forget.button)),
      asking && h(Confirm, { title: forget.title, text: forget.text, action: "Forget",
        onCancel: () => setAsking(false), onConfirm: clear }));
  }

  // a feature's own on/off setting, under its choices (Visual search: Learn your tags)
  // Stash's switch in a box, under an "Also" line: it's added to the choice above, not one of them
  function FeatureToggle({ toggle, data, save }) {
    const on = toggle.on(data);
    return h("div", { className: "stashnet-feature-toggle" },
      h("div", { className: "stashnet-also small text-muted" }, "Also", h(Help, { docs: toggle.docs, about: toggle.name })),
      // the same box as Index and Your taste beside it: what it does, then Stash's switch
      h("div", { className: "stashnet-choice stashnet-active stashnet-limit" },
        h("span", null,
          h("span", { className: "stashnet-choice-name" }, toggle.name,
            toggle.tag && h(BS.Badge, { variant: "info", className: "ml-2" }, toggle.tag)),
          h("span", { className: "small text-muted d-block" }, toggle.sub(on))),
        h(Switch, { id: `stashnet-${toggle.setting}`, label: toggle.name, on, onChange: (next) => save({ [toggle.setting]: next }) })));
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
        h(Heading, { text: done ? "Features" : "What should StashNet do?", docs: "features/stashnet-page/#features", className: "mb-0" }),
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

  // what the ML server row says: whether it answers and its models load
  function mlStatus(data, models) {
    if (data.faces.problem === "ml_unreachable") return "Not reachable";
    if (models && missing(models) > 0) return "A model doesn't load";
    return models ? "Models load" : "Reachable";
  }

  // The ML server address: Test asks the plugin whether an ML server answers there, Save keeps it.
  function MlServer({ data, models, save: saveSetting }) {
    const [url, setUrl] = React.useState(data.ml_url);
    const toast = useToast();
    const [busy, setBusy] = React.useState(null);
    const unreachable = data.faces.problem === "ml_unreachable";
    const broken = models && missing(models) > 0;
    const value = mlStatus(data, models);
    async function test() {
      setBusy("test");
      const result = await ask({ mode: "check_ml", url }).catch((e) => ({ problem: e.message }));
      setBusy(null);
      if (result.problem === "not_a_url") failed(toast, stashNetProblem(result.problem).text);
      else if (result.problem) failed(toast, result.problem);
      else if (result.reachable) toast.success("An ML server answers there.");
      else failed(toast, "Nothing answers there.");
    }
    async function save() {
      setBusy("save");
      try {
        await saveSetting({ mlUrl: url.trim() });
      } catch (error) {
        failed(toast, error);
      }
      setBusy(null);
    }
    const changed = url.trim() !== data.ml_url;
    return h(Row, {
      state: unreachable || broken ? "warn" : "ok", value,
      docs: mlDocs(unreachable, broken),
      name: h("label", { htmlFor: "stashnet-ml-url", className: "mb-0" }, "ML server address"),
      below: h(React.Fragment, null,
        h(InputGroup, { size: "sm", className: "stashnet-inline-form" },
          h(Form.Control, { id: "stashnet-ml-url", className: "text-input", value: url, onChange: (e) => setUrl(e.target.value) }),
          h(InputGroup.Append, null,
            h(Button, { variant: "secondary", onClick: test, disabled: !url.trim() || busy !== null },
              busy === "test" ? "Testing…" : "Test"),
            h(Button, { variant: changed ? "primary" : "secondary", onClick: save, disabled: !changed || busy !== null },
              busy === "save" ? "Saving…" : "Save"))),
        h("span", { className: "d-block small text-muted" }, (broken
          ? models.items.map((item) => `${item.id}: ${item.error}`).join(" · ")
          : h(React.Fragment, null, "Immich ML or stashnet-ml · ",
            h("a", { href: GUIDE, target: "_blank", rel: "noopener noreferrer" }, "Setup guide"))))),
    });
  }

  // Items read at once during updates: Auto is half the cores Stash can use.
  function Workers({ data, settings, save }) {
    const saved = Number(settings.workers) || 0;
    const auto = autoWorkers(data);
    const set = (count) => save({ workers: count <= 0 ? "" : String(count) });
    return h(Row, {
      state: "info", name: "Workers", docs: "getting-started/configuration/#settings",
      sub: `Items read at once during updates. Stash can use ${number(data.cpus)} CPU cores.`,
    }, h(InputGroup, { size: "sm", className: "stashnet-stepper" },
      h(InputGroup.Prepend, null, h(Button, { variant: "secondary", "aria-label": "Fewer workers",
        disabled: saved === 0, onClick: () => set(saved - 1 < 1 ? 0 : saved - 1) }, "−")),
      h(Form.Control, { readOnly: true, tabIndex: -1, className: "text-input stashnet-stepper-value", "aria-label": "Workers",
        value: saved ? number(saved) : `Auto (${auto})` }),
      h(InputGroup.Append, null, h(Button, { variant: "secondary", "aria-label": "More workers",
        disabled: (saved || auto) >= data.cpus, onClick: () => set((saved || auto) + 1) }, "+"))));
  }

  // Match threshold: the two measured choices, and the saved value when it's another one.
  const THRESHOLDS = [
    { value: 0.25, name: "More names", text: "91.5% of performers found, 7.9% of suggestions wrong" },
    { value: 0.35, name: "Surer names", text: "84.7% found, 3.2% wrong" },
  ];
  const GENDER_NAMES = [["FEMALE", "Female"], ["TRANSGENDER_FEMALE", "Trans female"], ["MALE", "Male"],
    ["TRANSGENDER_MALE", "Trans male"], ["NON_BINARY", "Non-binary"], ["INTERSEX", "Intersex"]];

  function Suggestions({ data, save: saveSetting }) {
    const toast = useToast();
    const save = async (changes) => {
      try { await saveSetting(changes); } catch (e) { failed(toast, e); }
    };
    const threshold = data.match_threshold;
    const choices = THRESHOLDS.some((t) => Math.abs(t.value - threshold) < 1e-6) ? THRESHOLDS
      : [...THRESHOLDS, { value: threshold, name: `Custom ${threshold}`, text: "Set by hand" }];
    const everyone = !data.suggest_genders.length;
    const picked = new Set(everyone ? GENDER_NAMES.map(([id]) => id) : data.suggest_genders);
    function toggle(id) {
      const next = new Set(picked);
      if (next.has(id)) next.delete(id); else next.add(id);
      if (!next.size) return;
      void save({ suggestGenders: next.size === GENDER_NAMES.length ? "" : [...next].join(",") });
    }
    const isThreshold = (value) => Math.abs(value - threshold) < 1e-6;
    const genders = everyone ? "All genders" : GENDER_NAMES.filter(([id]) => picked.has(id)).map(([, name]) => name).join(", ");
    return h(FoldCard, { title: "Suggestions", summary: `${choices.find((t) => isThreshold(t.value))?.name || threshold} · ${genders}` },
      h(Row, {
        state: "info", name: "Match threshold", docs: "getting-started/configuration/#choosing-a-match-threshold",
        sub: choices.find((t) => isThreshold(t.value))?.text,
      }, h(Segments, { label: "Match threshold", options: choices.map((t) => ({ ...t, title: t.text })),
        isOn: isThreshold, onPick: (value) => save({ matchThreshold: value }) })),
      h(Row, {
        state: "info", name: "Suggest genders", docs: "getting-started/configuration/#settings",
        sub: "People whose gender isn't known are always suggested.",
      }, h(Segments, { label: "Suggest genders", multi: true,
        options: GENDER_NAMES.map(([id, name]) => ({ value: id, name, disabled: picked.has(id) && picked.size === 1 })),
        isOn: (id) => picked.has(id), onPick: toggle })));
  }

  // Backup: back up StashNet's data to a file, and restore one into this Stash (re-keyed to its scenes, images and
  // performers, so the updates after it read only what's new).
  const BACKUP_TASK = "Back up StashNet";
  const RESTORE_TASK = "Restore StashNet";
  const when = (seconds) => new Date(seconds * 1000).toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" });
  const KINDS = [["scene", "scenes"], ["image", "images"], ["marker", "markers"], ["performer", "performers"]];
  // "1,200 scenes · 300 images": a backup's counts, or a restore's matched of totals
  const countsText = (counts, of) => KINDS.filter(([kind]) => (of || counts)[kind])
    .map(([kind, plural]) => (of ? `${number(counts[kind])} of ${number(of[kind])} ${plural}` : `${number(counts[kind])} ${plural}`))
    .join(" · ");

  const restoreTask = (backup) =>
    gql("mutation($p: ID!, $d: String, $a: Map) { runPluginTask(plugin_id: $p, description: $d, args_map: $a) }",
      { p: PLUGIN, d: RESTORE_TASK, a: { mode: "restore", backup } }).then((data) => data.runPluginTask);

  function ConfirmRestore({ backup, onCancel, onConfirm }) {
    return h(Confirm, {
      title: "Restore StashNet from this backup?", action: "Restore", onCancel, onConfirm,
      text: `StashNet's data on this Stash is replaced by the backup from ${when(backup.created)}, matched to this Stash's `
        + "scenes, images and performers, and its settings are restored (not the ML server or Workers). "
        + "What StashNet has now is kept beside it, in a stashnet.before-restore folder.",
    });
  }

  // the last restore: how much of the backup this Stash has
  function restoredRow(report) {
    if (!report) return null;
    return h(Row, {
      state: report.enough ? "ok" : "warn", name: "Last restore", docs: "features/backup/#restore",
      sub: report.enough
        ? `${when(report.at)} from ${report.backup}. The next updates read only what's new.`
        : `${when(report.at)}: fewer than half of the backup's scenes and images are in this Stash. Let Scan finish, then restore again from the same backup.`,
      value: countsText(report.matched, report.totals),
    });
  }

  function BackupSection({ jobs, reload }) {
    const [found, setFound] = React.useState(null);
    const [confirming, setConfirming] = React.useState(null);
    const [restoring, setRestoring] = React.useState(null);
    const toast = useToast();
    const load = () => ask({ mode: "backups" }).then(setFound, () => setFound({ backups: [] }));
    // listed again whenever a backup ends, here or from StashNet tasks
    React.useEffect(() => { if (!jobs[BACKUP_TASK]) void load(); }, [jobs[BACKUP_TASK]]);
    const done = () => Promise.all([load(), reload()]);
    const list = found?.backups || [];
    let summary = "Checking…";
    if (list.length) summary = `Last backup ${when(list[0].created)}`;
    else if (found) summary = "No backups yet";
    const where = found ? `, in ${found.folder}` : "";
    return h(Section, { title: "Backup", docs: "features/backup/" },
      h(Fold, { name: "Backups", state: found?.restored && !found.restored.enough ? "warn" : "ok", busy: !found, summary },
        h(Row, {
          state: list.length ? "ok" : "info", name: "Back up", docs: "features/backup/#back-up",
          sub: `StashNet's indexes, learned performers, likes and settings in one file${where}. `
            + "It holds file paths and performer names: keep it private.",
        }, h(TaskButton, { label: "Back up", job: jobs[BACKUP_TASK], run: () => runTask(BACKUP_TASK), done })),
        list.slice(0, 5).map((backup) => h(Row, {
          key: backup.backup, state: "info", name: when(backup.created),
          sub: `StashNet ${backup.version} · ${megabytes(backup.size)} · ${backup.backup}`,
          value: countsText(backup.counts),
        }, restoring?.backup === backup.backup
          ? h(TaskButton, { label: "Restore", variant: "danger", job: restoring.job, run: () => restoreTask(backup.backup), done })
          : h(Button, { size: "sm", variant: "danger", disabled: !!jobs[RESTORE_TASK] || !!restoring, onClick: () => setConfirming(backup) }, "Restore"))),
        // none to restore: the button greyed out, why on its wrapper (a disabled button shows no tooltip)
        found && !list.length && h(Row, {
          state: "info", name: "Restore", docs: "features/backup/#restore",
          sub: `To restore a backup from another Stash, copy its file into ${found.folder}, then open this page again.`,
        }, h("span", { title: "No backups found" }, h(Button, { size: "sm", variant: "danger", disabled: true }, "Restore"))),
        restoredRow(found?.restored)),
      confirming && h(ConfirmRestore, {
        backup: confirming, onCancel: () => setConfirming(null),
        onConfirm: () => {
          const backup = confirming.backup;
          setConfirming(null);
          restoreTask(backup).then((job) => setRestoring({ backup, job }), (e) => failed(toast, e));
        },
      }));
  }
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
    ["relaxed", "Relaxed", "Updates at most once a day, once nothing has changed for 10 minutes."],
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

  // Tag review: StashNet asks about the frames it is least sure of for one tag, and learns from your answers.
  const REVIEW = `${PATH}-review`; // not under PATH: Stash would show both pages
  const REVIEW_QUEUES = [
    ["uncertain", "Unsure", "Frames StashNet can't decide about: your answers teach it the most"],
    ["missing", "Missing", "Frames that look like the tag on items that don't have it"],
    ["wrong", "Wrong", "Items that have the tag but don't look like it"],
  ];
  const REVIEW_SEND = 6; // answers kept back before they are sent (one call learns from all of them)
  const REVIEW_MIN = 6; // answers before the head follows them (active.MIN_ANSWERS)
  const REVIEW_LOW = 3; // frames left when the next ones are asked for
  const reviewKey = (frame) => `${frame.type}:${frame.id}@${frame.at}`;
  const percent = (value) => `${Math.round(value * 100)}%`;

  function ReviewFrame({ frame, tag }) {
    const at = frame.at ? `?t=${Math.floor(frame.at)}` : "";
    const where = frame.scene && `/scenes/${frame.scene}${at}`;
    return h("div", { className: "stashnet-review-frame" },
      frame.picture
        ? h("img", { src: frame.picture, alt: `A frame to judge for ${tag}` })
        : h("div", { className: "stashnet-review-nopicture text-muted" }, "This frame can't be read: its file is gone or moved."),
      h("div", { className: "stashnet-review-facts small text-muted" },
        h("span", null, `StashNet thinks ${percent(frame.score)}`),
        h("span", null, frame.has ? "Already tagged" : "Not tagged"),
        where && h(Link, { to: where }, "Open in Stash")));
  }

  function ReviewStatus({ status }) {
    if (!status) return null;
    const answered = status.yes + status.no;
    return h(Card, null,
      h(Row, { state: status.ready ? "ok" : "info", name: `Answers for ${status.tag}`,
        sub: status.ready ? null : `A few more answers and StashNet follows them (${answered} of ${REVIEW_MIN})`,
        value: `${number(status.yes)} yes · ${number(status.no)} no · ${number(status.skip)} skipped` }),
      status.unsure !== null && h(Row, { state: "info", name: "Frames StashNet is unsure about",
        sub: status.unsure_start !== null && status.unsure_start !== status.unsure ? `Was ${percent(status.unsure_start)} before your answers. It tends to fall as you answer, but never to 0: some frames are hard for anyone.` : "It tends to fall as you answer, but never to 0: some frames are hard for anyone.",
        value: percent(status.unsure) }),
      status.precision !== null && h(Row, { state: "info", name: "Frames it picked that you said show the tag",
        sub: "Of the last answers on frames it thought showed the tag (best seen on the Missing list). It tends to rise.", value: percent(status.precision) }));
  }

  function useReview(tag, queue) {
    const [frames, setFrames] = React.useState([]); // still to answer, first is on screen
    const [done, setDone] = React.useState([]); // {frame, answer, sent}, newest last
    const [status, setStatus] = React.useState(null);
    const [problem, setProblem] = React.useState(null);
    const [busy, setBusy] = React.useState(false);
    const live = React.useRef({ tag, queue, round: 0, asking: false });
    live.current.tag = tag; live.current.queue = queue;
    const unsent = React.useRef([]); // answers kept back

    const flush = React.useCallback(async (train) => {
      const answers = unsent.current.splice(0);
      if (!answers.length && !train) return;
      const result = await ask({ mode: "review_answer", tag: live.current.tag, train: true,
        answers: answers.map(({ frame, answer }) => ({ type: frame.type, id: frame.id, at: frame.at, score: frame.score, answer })) });
      setDone((all) => all.map((each) => (answers.some((sent) => sent.frame === each.frame) ? { ...each, sent: true } : each)));
      if (result.status) setStatus(result.status);
    }, []);

    const more = React.useCallback(async () => {
      const now = live.current;
      if (now.asking || !now.tag) return;
      now.asking = true;
      const round = now.round;
      setBusy(true);
      try {
        await flush(true);
        const result = await ask({ mode: "review_next", tag: now.tag, queue: now.queue });
        if (round !== live.current.round) return;
        setProblem(result.problem);
        if (result.status) setStatus(result.status);
        setFrames((have) => {
          const known = new Set(have.map(reviewKey));
          return [...have, ...result.items.filter((frame) => !known.has(reviewKey(frame)))];
        });
      } catch (error) {
        if (round === live.current.round) setProblem(`failed: ${error.message}`);
      } finally {
        now.asking = false;
        if (round === live.current.round) setBusy(false);
      }
    }, [flush]);

    // a new tag or queue starts over (what was answered is kept by StashNet, so nothing is lost)
    React.useEffect(() => {
      live.current.round += 1; live.current.asking = false;
      void flush(true).catch(() => null);
      setFrames([]); setDone([]); setProblem(null); setBusy(false);
      if (tag) { void ask({ mode: "review_status", tag }).then((r) => setStatus(r.status)).catch(() => null); void more(); }
      else setStatus(null);
    }, [tag, queue]);

    React.useEffect(() => { // frames left are running low
      if (frames.length <= REVIEW_LOW && tag && !problem && !busy) void more();
    }, [frames.length, busy, problem, tag]);

    React.useEffect(() => () => { void flush(true).catch(() => null); }, []); // leaving the page

    const answer = (value) => {
      const frame = frames[0];
      if (!frame) return;
      setFrames((all) => all.slice(1));
      setDone((all) => [...all, { frame, answer: value, sent: false }]);
      unsent.current.push({ frame, answer: value });
      if (unsent.current.length >= REVIEW_SEND) void flush(true).catch(() => null);
    };
    const undo = async () => {
      const last = done[done.length - 1];
      if (!last) return;
      setDone((all) => all.slice(0, -1));
      setFrames((all) => [last.frame, ...all]);
      const held = unsent.current.findIndex((each) => each.frame === last.frame);
      if (held >= 0) unsent.current.splice(held, 1);
      else await ask({ mode: "review_answer", tag, train: true, answers: [{ type: last.frame.type, id: last.frame.id, at: last.frame.at, answer: "clear" }] })
        .then((r) => r.status && setStatus(r.status)).catch(() => null);
    };
    return { frame: frames[0], waiting: frames.length, done, status, problem, busy, answer, undo };
  }

  // the tags StashNet is least sure of, worst first: where to start (measuring them the first time takes a while)
  function ReviewSuggestions({ onPick, tag }) {
    const [found, setFound] = React.useState(null);
    const [all, setAll] = React.useState(false);
    React.useEffect(() => {
      void ask({ mode: "review_suggest" }).then(setFound, (error) => setFound({ failed: error.message }));
    }, []);
    let rows;
    if (!found) rows = [h(Row, { key: "wait", busy: true, name: "Measuring how well StashNet knows your tags…", sub: "The first time takes a little while." })];
    else if (found.failed || found.problem) rows = [h(Row, { key: "no", state: "warn", name: "StashNet couldn't measure your tags",
      sub: found.failed ? "Its page says why." : stashNetProblem(found.problem).text })];
    else if (!found.tags.length) rows = [h(Row, { key: "none", state: "info", name: "StashNet hasn't learned any tags yet",
      sub: "Turn on Learn your tags on the StashNet page and run Update search index." })];
    else rows = found.tags.slice(0, all ? undefined : 6).map((each) => h(Row, {
      key: each.tag, state: each.tag === tag ? "ok" : "info", name: each.tag,
      sub: [`${number(each.items)} items`, each.answers && `${number(each.answers)} answered`].filter(Boolean).join(" · "),
      value: `${percent(each.found)} right` }, h(Button, { size: "sm", variant: "secondary", onClick: () => onPick(each.tag) }, "Review")));
    return h(Card, { title: "Tags to train: the ones StashNet is least sure of", docs: "features/tag-review/" }, rows,
      found?.tags?.length > 6 && h(Row, { key: "more" }, h(Button, { size: "sm", variant: "secondary", onClick: () => setAll(!all) }, all ? "Show fewer" : "Show all")));
  }

  function ReviewTag({ tag, onTag, suggest }) {
    const [text, setText] = React.useState(tag);
    const known = suggest.find((name) => name.toLowerCase() === text.trim().toLowerCase());
    const submit = (event) => { event.preventDefault(); if (known) onTag(known); };
    return h("form", { className: "stashnet-review-tag", onSubmit: submit },
      h(Form.Control, { size: "sm", value: text, list: "stashnet-review-tags", "aria-label": "Tag to review",
        placeholder: "A tag with content", onChange: (event) => setText(event.target.value) }),
      h("datalist", { id: "stashnet-review-tags" }, suggest.map((name) => h("option", { key: name, value: name }))),
      h("span", { title: known || !text.trim() ? undefined : "Only tags with 10 or more scenes, markers and images in the search index can be reviewed" },
        h(Button, { size: "sm", variant: "secondary", type: "submit", disabled: !known }, "Review")));
  }

  // the tag last reviewed, kept in this browser
  function storedTag() {
    try { return window.localStorage.getItem("stashnet-review-tag") || ""; } catch (e) { return ""; } // private mode
  }

  function keepTag(name) {
    try { window.localStorage.setItem("stashnet-review-tag", name); } catch (e) { /* private mode: not kept */ }
  }

  // what the page shows above the buttons: the frame to answer, or why there's none
  function reviewBody(usable, state, review, tag) {
    if (!usable && state) {
      return h(Card, null, h(Row, { state: "warn", name: "Tag review needs a newer StashNet",
        sub: "Update StashNet in Settings → Plugins, then come back." }));
    }
    if (review.problem && !review.frame) {
      const shown = review.problem.startsWith("failed:") ? { text: "StashNet couldn't answer. Its page says why." } : stashNetProblem(review.problem);
      return h(Card, null, h(Row, { state: "warn", name: shown.text, docs: "features/tag-review/" }));
    }
    if (tag && review.frame) return h(ReviewFrame, { frame: review.frame, tag });
    if (tag && review.busy) return h(Card, null, h(Row, { busy: true, name: "Finding frames to ask about…" }));
    if (tag) return h(Card, null, h(Row, { state: "ok", name: `Nothing left to ask about for ${tag}`, sub: "Try another list, or another tag." }));
    return h(Card, null, h(Row, { state: "info", name: "Pick a tag", sub: "StashNet shows frames and you say whether the tag is there. It learns what you mean by it." }));
  }

  function ReviewPage() {
    const [state, setState] = React.useState(null); // health
    const [tag, setTag] = React.useState(storedTag);
    const [queue, setQueue] = React.useState("uncertain");
    const [suggest, setSuggest] = React.useState([]);
    const usable = state && !state.failed && can(state, "review_next");
    const review = useReview(usable ? tag : "", queue);

    React.useEffect(() => { ask({ mode: "health" }).then(setState, (error) => setState({ failed: error.message })); }, []);
    React.useEffect(() => {
      if (!usable) return;
      ask({ mode: "review_status" }).then((r) => setSuggest([...(r.tags || []).map((t) => t.tag), ...(r.suggest || [])])).catch(() => null);
    }, [usable]);

    const choose = (name) => { keepTag(name); setTag(name); };
    const { answer, undo } = review;
    React.useEffect(() => { // shortcuts, shown in the buttons' tooltips
      const trap = api.libraries?.Mousetrap;
      if (!trap || !usable) return undefined;
      const keys = { y: () => answer("yes"), n: () => answer("no"), s: () => answer("skip"), z: () => { undo().catch(() => null); } };
      Object.entries(keys).forEach(([key, run]) => trap.bind(key, () => { run(); return false; }));
      return () => Object.keys(keys).forEach((key) => trap.unbind(key));
    });

    const blocked = !review.frame;
    const body = reviewBody(usable, state, review, tag);

    const button = (label, key, value, disabled = blocked) => h(Button, { size: "sm", variant: "secondary", disabled,
      title: `${label} (${key.toUpperCase()})`, onClick: () => (value === "undo" ? undo().catch(() => null) : answer(value)) }, label);
    return h("div", { className: "container-fluid stashnet-page", ref: (el) => readTheme(el, "sn") },
      h(Title, { text: "StashNet Tag review", docs: `${DOCS}features/tag-review/`, to: PATH, toLabel: "← StashNet",
        version: state?.version, repo: "evolite/stashnet" }),
      playgroundTop(state),
      usable && h("div", { className: "stashnet-review" },
        h(ReviewSuggestions, { tag, onPick: choose }),
        h(ReviewTag, { key: tag, tag, onTag: choose, suggest }),
        h("div", { className: "stashnet-review-queues" }, h(Segments, { label: "Frames to ask about",
          options: REVIEW_QUEUES.map(([value, name, title]) => ({ value, name, title })),
          isOn: (value) => queue === value, onPick: setQueue })),
        body,
        tag && h("div", { className: "stashnet-review-buttons" },
          button("Yes, it shows this", "y", "yes"), button("No", "n", "no"), button("Skip", "s", "skip"),
          button("Undo", "z", "undo", !review.done.length)),
        h(ReviewStatus, { status: review.status })));
  }
  api.register.route(PLAYGROUND, Playground);
  api.register.route(REVIEW, ReviewPage);
  api.register.route(PATH, StashNetPage);

  addToolsEntries([[PATH, "StashNet"], [PLAYGROUND, "StashNet Playground"], [REVIEW, "StashNet Tag review"]]);
})();
