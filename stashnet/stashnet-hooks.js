// StashNet's hooks. Stash runs this inside itself: a Python hook would start a process for every change, and a full
// rescan changes every file. StashNet is only called for what it has to write down (a delete, a rating) and to note
// that something changed, at most once in NOTED_FOR seconds.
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

  function run(context) {
    var data = gql.Do('{ plugins { id enabled } configuration { plugins(include: ["stashnet", "stashnet-hooks"]) } }');
    var on = data.plugins.some(function (p) { return p.id === "stashnet" && p.enabled; });
    if (!on) return;
    var configs = data.configuration.plugins || {};
    var fields = context.inputFields || [];
    var mustTell = /\.Destroy\.Post$/.test(context.type) || Array.prototype.indexOf.call(fields, "rating100") >= 0;
    var now = Math.floor(Date.now() / 1000);
    if (!mustTell) {
      if (isOff(configs.stashnet || {})) return;
      var since = now - Number((configs["stashnet-hooks"] || {}).notedAt || 0);
      if (since >= 0 && since < NOTED_FOR) return;
    }
    // Stash gives an operation called from here a session without a user (401 on a Stash with a password): ours has one.
    var session = input.ServerConnection.SessionCookie;
    var answer = gql.Do('mutation($a: Map) { runPluginOperation(plugin_id: "stashnet", args: $a) }',
      { a: { hookContext: context, session: session ? { Name: session.Name, Value: session.Value } : null } }).runPluginOperation;
    if (answer && !answer.ignored) {
      gql.Do('mutation($i: Map!) { configurePlugin(plugin_id: "stashnet-hooks", input: $i) }', { i: { notedAt: now } });
    }
  }

  try {
    run(input.Args.hookContext);
    return { Output: "ok", Error: null };
  } catch (e) {
    return { Output: null, Error: String(e) };
  }
})();
