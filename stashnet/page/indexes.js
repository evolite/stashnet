  const INDEX_PROBLEMS = {
    index_unreachable: "Couldn't download it. Check the link.",
    not_an_index: "That file isn't a performer index or a catalog.",
    wrong_model: "That index was made with another model, so StashNet can't use it.",
    catalog_unreachable: "That catalog can't be reached right now. Try again later.",
    index_damaged: "The download was damaged (its checksum doesn't match). Try again later.",
    site_taken: "Another performer index already uses that site.",
  };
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
    const { Modal, Button } = api.libraries?.Bootstrap || {};
    React.useEffect(() => {
      if (Modal) return;
      if (window.confirm(`${title}\n\n${text}`)) onConfirm(); else onCancel();
    }, []);
    if (!Modal) return null;
    return h(Modal, { show: true, onHide: onCancel },
      h(Modal.Header, { closeButton: true }, h(Modal.Title, null, title)),
      h(Modal.Body, null, text),
      h(Modal.Footer, null,
        h(Button, { variant: "secondary", onClick: onCancel }, "Cancel"),
        h(Button, { variant: "danger", onClick: onConfirm }, "Remove")));
  }

  // a site's indexes in order: female ("stashdb.org"), male ("-male"), other ("-other")
  const minutesText = (minutes) => (minutes >= 60 ? `${minutes / 60} h` : `${minutes} min`);
  // the Workers setting as the Settings summary shows it: the number, or Auto with what it comes to
  const workersText = (settings, data) => Number(settings.workers) || `Auto (${Math.max(1, Math.floor(data.cpus / 2))})`;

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
          failed(toast, INDEX_PROBLEMS[result.problem] || result.problem);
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
        "Local .zip: unzip into <Stash config>/stashnet/external/<name>/ and reload."),
      removing && h(ConfirmRemove, {
        db: removing, onCancel: () => setRemoving(null), onConfirm: () => remove(removing),
      }));
  }

