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
