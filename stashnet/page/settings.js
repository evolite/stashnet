  // The ML server address: Test asks the plugin whether an ML server answers there, Save keeps it.
  // what the ML server row says: whether it answers and its models load
  function mlStatus(data, models) {
    if (data.faces.problem === "ml_unreachable") return "Not reachable";
    if (models && missing(models) > 0) return "A model doesn't load";
    return models ? "Models load" : "Reachable";
  }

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
      if (result.problem === "not_a_url") failed(toast, "That isn't an address: it starts with http:// or https://");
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
    const auto = Math.max(1, Math.floor(data.cpus / 2));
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

