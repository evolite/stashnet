// StashNet's hooks. Stash runs this inside itself: a Python hook would start a process for every change, and a full
// rescan changes every file. StashNet is called at most once in NOTED_FOR seconds: the deletes and ratings it has to
// write down meanwhile wait in this plugin's settings, and go with the next call (or StashNet takes them when it runs).
(function () {
  // Below the quiet an auto-update waits for (AUTO_QUIET): a change skipped here comes before the update reads.
  var NOTED_FOR = 30;

  // Auto-update chosen as off (stashnet.py auto_update_setting). Never chosen, StashNet decides.
  function isOff(settings) {
    var mode = settings.autoUpdate;
    if (mode === false || mode === "off") return true;
    var hours = settings.autoUpdateHours;
    return (mode === undefined || mode === null) && !!hours && !(Number(hours) > 0);
  }

  // What StashNet has to write down of a change, else null: a deleted scene, image or marker, or a rating.
  function record(context) {
    if (!/^(Scene|Image|SceneMarker)\./.test(context.type)) return null;
    var fields = context.inputFields || [];
    if (/\.Destroy\.Post$/.test(context.type)) return { type: context.type, id: context.id };
    if (Array.prototype.indexOf.call(fields, "rating100") < 0) return null;
    var input = JSON.parse(JSON.stringify(context.input || {}));
    return { type: context.type, id: context.id, input: { rating100: input.rating100 } };
  }

  function within(at, now) {
    var since = now - Number(at || 0);
    return since >= 0 && since < NOTED_FOR;
  }

  function run(context) {
    var data = gql.Do('{ plugins { id enabled } configuration { plugins(include: ["stashnet", "stashnet-hooks"]) } }');
    var on = data.plugins.some(function (p) { return p.id === "stashnet" && p.enabled; });
    if (!on) return;
    var configs = data.configuration.plugins || {};
    var kept = configs["stashnet-hooks"] || {};
    var pending = JSON.parse(kept.pending || "[]");
    var now = Math.floor(Date.now() / 1000);
    var note = record(context);
    // whether Auto-update has to hear of a change now
    var news = !isOff(configs.stashnet || {}) && !within(kept.notedAt, now);
    var call = note
      ? !within(kept.calledAt, now) || (news && /\.Destroy\.Post$/.test(context.type))
      : news;
    function keep(values) {
      gql.Do('mutation($i: Map!) { configurePlugin(plugin_id: "stashnet-hooks", input: $i) }', { i: values });
    }
    if (!call) {
      if (note) keep({ notedAt: kept.notedAt || 0, calledAt: kept.calledAt || 0, pending: JSON.stringify(pending.concat(note)) });
      return;
    }
    // Stash gives an operation called from here a session without a user (401 on a Stash with a password): ours has one.
    var session = input.ServerConnection.SessionCookie;
    var answer = gql.Do('mutation($a: Map) { runPluginOperation(plugin_id: "stashnet", args: $a) }',
      { a: { hookContext: context, pending: JSON.stringify(pending),
             session: session ? { Name: session.Name, Value: session.Value } : null } }).runPluginOperation;
    var noted = answer && !answer.ignored;
    keep({ notedAt: noted ? now : kept.notedAt || 0, calledAt: now, pending: "[]" });
  }

  try {
    run(input.Args.hookContext);
    return { Output: "ok", Error: null };
  } catch (e) {
    return { Output: null, Error: String(e) };
  }
})();
