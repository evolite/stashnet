"""StashNet: machine learning for Stash: performer suggestions, visual search and text reading (raw-interface plugin; numpy is pip-installed on first run).

Face detection and embeddings come from an Immich machine-learning container (CUDA / ROCm / OpenVINO / CPU),
reached at the "mlUrl" plugin setting (or FACE_ML_URL). This script keeps a gallery of face embeddings per performer
(<data>/gallery/, in the same format as a performer index) and matches faces against it.

The gallery is built in two phases (task "Update performer gallery", incremental):
  1. profile pictures and the faces/ drop folder
  2. mining: frames from scenes and images the performer is tagged in. A face is only learned when it matches the
     performer's existing faces and nobody else better (see stashnet_learning.accept_faces), so untagged co-stars
     are never learned.

Modes (args.mode). An item is {type, id, at?} everywhere (arguments also take a Stash link), `limit` caps results, and
`problem` is null or why there is no answer; a failed call means a bad request or a bug. search, similar, for_you,
studio and text also take `offset` (results to skip) and answer `total` (all results), for paging.
  identify  {image?: base64 jpeg, item?: {type: scene|image, id, start?, end?, at?}, exclude_ids?, genders?,
            limit?: per face};
            needs image, item or both -> {problem, frames, faces: [{box, matches: [{id, name, score}]}]} (one entry
            without an image: scores span all frames, box is [])
  performer {item: {type: performer|scene|image, id, at?} or its Stash link, or image: base64, traits?: [face,
            ethnicity, height, age, bust, body, hair, eyes, fake], genders?, limit?} -> {problem, performer, box, facts,
            matches: [{id, score, same, why: [{trait, match: 0 to 1, ...}]}], others: [a match as identify's, with
            same]}: what is known of someone (breast size as a US size, guessed from their pictures where Stash has no
            measurements), and who matches them best by face, ethnicity, height, age, breast size and body: of your
            performers, and of the people of your performer indexes who aren't in your Stash. limit 0: only the facts,
            which for a performer reads Stash alone. Asks the ML server only for a picture or an item
  search    {text, types?: [marker|image|scene], limit?, learned?} -> {problem, tag, results: [{type, id, score,
            at?}]}, best first; `at` is the second of the item's best-matching frame (in the scene's time for a
            marker). A text naming a learned tag searches by what its items look like (tag names it) unless learned
            is false or Learn your tags (the learnTags setting) is off
  similar   {item: {type: marker|image|scene, id, at?}, image?, average?, types?, limit?} -> like search, without tag;
            average: each result counts with the average of its frames instead of its best one
  for_you   {types?, limit?, seed?, react?, reverse?} -> like search: what looks most like your rated and O-counted scenes and
            images and the looks you watched to the end, leaving those out; a random sample of them each call, so the
            order changes; look-alikes of a disliked look (your bottom tenth of ratings) come later, near copies of your bottom twentieth are left out
            with reverse true: what to review for deletion, images and scenes unless types says, each result with why
            (rated|look): what you rated low, then what looks least like anything you like and more like what you
            dislike; never what you like or rated in between, and always in the same order. StashNet deletes nothing
  react     {items: [{type, id, signal: like|dislike|clear}]} -> {noted}: reactions for for_you (stashnet_taste);
            forget_taste -> {forgotten} forgets them all
  duplicates      {of?, against?: [image|scene|marker]} -> {problem, groups: [{keep, copies, cuts: [{type, id, at}],
                  markers}]}: items of `of` in the library more than once as items of `against` (each defaults to the
                  other, both to clips), best copy first; what to do with the others is up to the caller
            {item, against?} -> {problem, copies, cut_of, cuts, markers}: how other items relate to that one
  find_doubts    scores every tag on every indexed scene and image with a head that didn't learn from it
            (stashnet_doubts) -> {items, tags, doubts, missing}; run it as a job (it takes a while)
  doubts    {kind?: wrong|missing, types?: [scene|image], limit?, offset?} -> {problem, kind, built_at, total, answered,
            items: [{type, id, tag, score}]}: the tags that look wrong (least likely first), or the most used tags an item
            looks like it lacks (most likely first); not_checked before find_doubts has run
  answer_doubt {item, tag, answer: yes|no|clear} -> {noted}: never asked again (clear: asked again). Changes
            nothing in Stash
  suggest_markers {item: a scene {type: scene, id, start?, end?} or its link, tags?: [names], min_score?: 0 to 1}
            -> {problem, every, markers:
            [{start, end, tag: {id, name}, tags: [{id, name}], score, how: markers|learned|words}]}: a marker where each act or
            position begins, tagged with a primary tag the user's markers use, and the tags asked for marked too.
            From the search index alone; nothing is written to Stash
  check_ml  {url} -> {reachable, problem}: whether an ML server answers there (problem not_a_url), before it's saved
  health    {checks?: true or [check ids], only those} -> {api, version, capabilities, ml_url, features: {faces: off|databases|one|all|null,
            search: quick|fewer|all|false|null, text: bool|null} (null: not chosen yet), workers, cpus, match_threshold, suggest_genders, faces: {problem, performers, learned, people,
            external: [{site, name, performers, source: stashnet|index|link|folder, version, updated_at}],
            built_at, learning: databases|one|all|null (not chosen), auto_update: {on, next_at}, task_error}, search: {problem, model,
            pictures, marker, image, scene, built_at, learned_tags, learn_tags, task_error}, checks?: [{id, feature, status, ok, total, items}]}
  update_faces   updates the performer gallery -> {performers, learned, new, failed}; reads as much of the library as
            the faceLearning setting says (all, one item per performer, databases: the performer indexes alone)
  update_search  builds the visual search index (search.py): CLIP vectors of several frames across each marker (its
            screenshot and frames up to its end, or 20 s) and each clip, an image's thumbnail, and each tile of a
            scene's scrubber sprite (decoded frames for a scene without one), then learns a query per tag on
            enough items (learned.py)
  update_text    reads the text in new and changed scenes and images (OCR) into search/text.json, for the studio and
            text modes -> {read, new, failed, unreadable}; needs Text reading on, not Visual search
  sources   {} -> {problem, catalogs: [{url, name, problem}], sources: [{site, name, performers, bytes, genders,
            added, connected, catalog, version, updated_at}]}: the performer indexes that can be added, those of each
            catalog added
  add_index     {source, catalog} or {url} -> {problem, site, performers, catalog}: adds an index from a catalog, or
            by link an index .zip or a catalog ({url, name, indexes}), and downloads an index now
  remove_index  {site} or {catalog} -> {problem}: removes an index added by link or from a catalog, with its files;
            or a catalog with its indexes. faces.external says which can be removed (source "link" or "catalog")
  (hook)    args.hookContext from Stash: with the autoUpdate setting, any edit queues "Update performer gallery",
            "Update search index" and "Read text" (after the search index), each once it has been run by hand; edits
            while they run queue them once more after. health queues them when they haven't run for a day

Problems: needs_numpy (numpy couldn't be installed), faces_off and search_off (the feature is turned off on Tools →
StashNet), ml_unreachable, faces_model and search_model (the model doesn't
run), gallery_empty, not_learned (performer: someone without a face known), no_face (performer: a picture without one), has_markers (suggest_markers: the scene has some), index_empty, type_not_indexed, no_markers (suggest_markers: no primary tag with enough markers), nothing_liked, unreadable (no picture could be read from the item), not_indexed and
not_video (duplicates of an item), not_checked (doubts), index_unreachable, not_an_index and wrong_model (add_index), catalog_unreachable, index_damaged and site_taken
(catalogs), not_removable (remove_index).
"""

import json
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
# Sibling modules: the unified people index; the visual search index; one module per feature.
import people  # noqa: E402
import search  # noqa: E402
import stashnet_core as core  # noqa: E402
import stashnet_ml  # noqa: E402
import stashnet_sources  # noqa: E402
import stashnet_duplicates  # noqa: E402
import stashnet_indexing  # noqa: E402
import stashnet_reading  # noqa: E402
import stashnet_checks  # noqa: E402
import stashnet_backup  # noqa: E402
import stashnet_learning  # noqa: E402
import stashnet_identify  # noqa: E402
import stashnet_performer  # noqa: E402
import stashnet_taste  # noqa: E402
import stashnet_overlays  # noqa: E402
import stashnet_search  # noqa: E402
import stashnet_markers  # noqa: E402
import stashnet_doubts  # noqa: E402
import stashnet_profile  # noqa: E402


def search_choice(value):
    """The visualSearch setting: a level (quick, fewer, all), or False for off; true counts as all."""
    text = str(value).strip().lower()
    if value is True or text == "true":
        return "all"
    if text in core.SEARCH_LEVELS:
        return text
    return False
HOOKS_ID = "stashnet-hooks"
AUTO_QUIET = 60  # an auto-update starts once no edit has come in for this long: a bulk edit ends first
AUTO_GAP = 5 * 60  # and this long after the last round it queued ended: edits that keep coming run it every few minutes
AUTO_POLL = 5  # while it waits, it looks this often whether edits stopped or other Stash jobs are waiting
AUTO_MAX_WAIT = 3600  # edits that never stop: it runs anyway after this long


def auto_update_setting(settings, current):
    """Auto-update's mode (core.AUTO_MODES); true and false from before are on and off."""
    value = settings.get("autoUpdate")
    if value is not None:
        text = str(value).lower()
        if text in core.AUTO_MODES:
            return text
        return "on" if value is True or text == "true" else "off"
    if settings.get("autoUpdateHours"):  # the earlier "every N hours" setting: any hours turn it on
        return "on" if float(settings["autoUpdateHours"]) > 0 else "off"
    return current


def face_learning_setting(settings, current):
    mode = (setting_text(settings, "faceLearning") or "").lower()
    if not mode:
        return current
    if mode not in core.LEARNING_MODES:
        core.log("w", f"Performers: {mode!r} isn't one of {', '.join(core.LEARNING_MODES)}; using {current or 'none'}")
        return current
    return mode


def genders_setting(settings, current):
    if not setting_text(settings, "suggestGenders"):
        return current
    try:
        return core.parse_genders(settings["suggestGenders"])
    except ValueError as e:
        core.log("w", f"Suggest genders: {e}")
        return current


def take_pending(conn, plugins):
    """The deletes and ratings stashnet-hooks.js still holds, noted and cleared: after the last of a burst, no hook
    comes to bring them."""
    held = (plugins.get(HOOKS_ID) or {})
    contexts = json.loads(held.get("pending") or "[]")
    if not contexts:
        return
    write_down(conn, contexts)
    core.STASH.query("mutation($i: Map!) { configurePlugin(plugin_id: \"stashnet-hooks\", input: $i) }",
                     {"i": {**held, "pending": "[]"}})


def configure(stash):
    """Plugin settings (chosen on Tools → StashNet) override the FACE_* environment variables. Returns the plugins'
    settings as read."""
    core.STASH = stash
    try:
        plugins = stash.query(f'{{ configuration {{ plugins(include: ["{core.PLUGIN_ID}", "{HOOKS_ID}"]) }} }}')[
            "configuration"]["plugins"] or {}
        settings = plugins.get(core.PLUGIN_ID) or {}
    except Exception as e:
        core.log("w", f"couldn't read plugin settings, using environment: {e}")
        return {}
    if setting_text(settings, "mlUrl"):
        core.ML_URL = setting_text(settings, "mlUrl").rstrip("/")
    if settings.get("matchThreshold"):
        core.MATCH_THRESHOLD = stashnet_identify.MATCH_THRESHOLD_CLIP = float(settings["matchThreshold"])
    if setting_text(settings, "workers"):
        core.WORKERS = core.worker_count(settings["workers"])
        search.THREADS = core.WORKERS
    mode = auto_update_setting(settings, core.auto_mode())
    core.AUTO_UPDATE, core.AUTO_RELAXED = mode != "off", mode == "relaxed"
    if settings.get("learnTags") is not None:
        core.LEARN_TAGS = settings["learnTags"] is not False and str(settings["learnTags"]).lower() != "false"
    core.FACE_LEARNING = face_learning_setting(settings, core.FACE_LEARNING)
    if settings.get("readText") is not None:
        core.READ_TEXT = core.text_choice(settings["readText"])
        core.READ_TEXT_CHOSEN = True
    if settings.get("textMaxMinutes") is not None:
        core.TEXT_MAX_MINUTES = core.text_minutes(settings["textMaxMinutes"])
    if settings.get("searchTypes") is not None:
        core.SEARCH_TYPES = core.search_types_setting(settings["searchTypes"])
    if settings.get("visualSearch") is not None:
        core.VISUAL_SEARCH = search_choice(settings["visualSearch"])
    if setting_text(settings, "databaseUrls"):
        core.LEGACY_DATABASE_URLS = core.LEGACY_DATABASE_URLS + [u for u in core.LIST_SPLIT.split(str(settings["databaseUrls"])) if u]
    core.SUGGEST_GENDERS = genders_setting(settings, core.SUGGEST_GENDERS)
    return plugins


def setting_text(settings, key):
    """A plugin setting as stripped text; "" when it isn't set."""
    value = settings.get(key)
    return "" if value is None else str(value).strip()


def settle(conn, mode):
    """Before an update auto-update queued: waits until no edit has come in for AUTO_QUIET, so a bulk add ends first.
    Stash runs its jobs one at a time, so a job of Stash's own waiting (a Generate, an Identify) goes first: the update
    queues itself again behind it and returns False, and its items have their previews and sprites by the time it
    runs. Other plugins' tasks don't count, so two plugins that both make way can't pass each other forever."""
    started, told = time.time(), False
    while True:
        core.beat(conn)
        if stash_job_waiting(core.stash_jobs(conn)):
            core.log("i", f"auto-update: {core.TASKS[mode]} waits for the Stash jobs queued after it")
            return not core.queue_task(conn, core.TASKS[mode])
        wait, quiet, gap = quiet_wait(conn)
        if wait <= 0 or time.time() - started >= AUTO_MAX_WAIT:
            return True
        if not told:  # Stash shows the job at 0% meanwhile: the log says why
            core.log("i", f"auto-update: {core.TASKS[mode]} starts once no edit has come in for {quiet // 60} min"
                          + (f", {gap // 60} min after the last auto-update" if gap else ""))
            told = True
        time.sleep(min(AUTO_POLL, wait))


def stash_job_waiting(jobs):
    """Whether one of Stash's own jobs (not a plugin task) waits in its queue."""
    return any(status == "READY" and not description.startswith("Running plugin task: ")
               for description, status in jobs or [])


def quiet_wait(conn):
    """(seconds still to wait, quiet needed, gap needed) before an auto-update may start."""
    with core.auto_state(conn) as state:
        now = time.time()
        # relaxed: queued only once its gap had passed (core.start_update), it waits for a longer quiet
        quiet, gap = (core.RELAXED_QUIET, 0) if core.AUTO_RELAXED else (AUTO_QUIET, AUTO_GAP)
        wait = max(quiet - (now - (state.get("edited_at") or 0)), gap - (now - (state.get("ended_at") or 0)))
    return wait, quiet, gap


def update_ended(conn, task):
    """A task ended: when it was the last of the updates auto-update queued and edits came in meanwhile, queues
    them again."""
    now = time.time()
    with core.auto_state(conn) as state:
        round_ = state.get("round") or {}
        if task not in (round_.get("left") or []):
            return
        round_["left"] = [t for t in round_["left"] if t != task]
        if task == core.SEARCH_TASK and round_.get("then"):  # Read text, waiting for the search update to end
            round_["left"] = [t for t in round_["left"] if t not in round_["then"] or core.queue_task(conn, t)]
            round_["then"] = []
        state["round"] = round_
        if not round_["left"]:
            state["ended_at"] = now
        if not round_["left"] and state.get("again") and core.AUTO_UPDATE and not core.AUTO_RELAXED:  # relaxed: later
            core.queue_updates(conn, state, now)


# What the updates read of a performer: an edit of anything else (a rating, a favourite, tags, measurements) needn't run them
PERFORMER_FIELDS = {"name", "disambiguation", "alias_list", "image", "gender", "stash_ids"}
# Edits of a scene, image or marker the updates don't read: ratings, plays and such (For you reads ratings itself)
UNREAD_FIELDS = {"rating100", "rating", "favorite", "organized", "o_counter", "play_count", "play_duration",
                 "resume_time", "last_played_at", "details", "custom_fields", "ignore_auto_tag", "url", "urls",
                 "director", "code", "date", "title"}


def worth_updating(context):
    """Whether a hook's change can change what the updates read: an add or a delete does; an edit only when it
    changes a field they read, so other plugins rating or tagging performers don't run them each time."""
    hook_type = str(context.get("type") or "")
    if ".Update." not in hook_type:
        return True
    fields = set(context.get("inputFields") or (context.get("input") or {}).keys()) - {"id", "ids", "clientMutationId"}
    if not fields:
        return True
    if hook_type.startswith("Performer."):
        return bool(fields & PERFORMER_FIELDS)
    return not fields <= UNREAD_FIELDS


def write_down(conn, contexts):
    """Notes the deletes and ratings among the hooks' `contexts`."""
    for context in contexts:
        stashnet_indexing.record_deletion(conn, context)
        stashnet_taste.note_rating(conn, context)


def hook(conn, context=None):
    """A Stash hook: any add, edit or delete starts the auto-update, unless it only changed what the updates don't
    read (worth_updating). A deleted scene, image or marker is noted (record_deletion), as the update that follows
    only asks Stash for what changed. Called by stashnet-hooks.js, which is told when the change was ignored."""
    context = context or {}
    write_down(conn, [context])
    if not worth_updating(context):
        return {"queued": False, "ignored": True}
    return {"queued": core.start_update(conn, edited=True)}


def check_ml(args):
    """Whether an ML server answers at `url`, before it is saved as the ML server address (Tools → StashNet)."""
    url = str(args.get("url") or "").strip()
    if not url.startswith(("http://", "https://")):
        return {"reachable": False, "problem": "not_a_url"}
    return {"reachable": stashnet_ml.ml_reachable(url), "problem": None}


BLAS_THREADS = ("OPENBLAS_NUM_THREADS", "OMP_NUM_THREADS", "MKL_NUM_THREADS")


def reconfigure(conn):
    """For a restore: reads the plugin settings again and takes the features as the data folder given has them."""
    def again(root):
        configure(core.Stash(conn))
        apply_features(root)
    return again


def apply_features(root):
    """Text is read only while Text reading is on (Visual search needn't be). The search index is read at the
    chosen level."""
    core.READ_TEXT = core.text_feature(root) or False
    core.SEARCH_LEVEL = core.search_feature(root) or "all"


PAGED_MODES = ("search", "similar", "for_you", "studio", "text", "unmatched", "doubts")  # take offset and answer a total
FEATURE_MODES = {"identify": ("faces", "faces_off"), "performer": ("faces", "faces_off"),
                 "search": ("search", "search_off"),
                 "similar": ("search", "search_off"), "for_you": ("search", "search_off"),
                 "duplicates": ("search", "search_off"), "find_duplicates": ("search", "search_off"),
                 "suggest_markers": ("search", "search_off"), "find_doubts": ("search", "search_off"),
                 "doubts": ("search", "search_off"), "answer_doubt": ("search", "search_off")}


SEARCH_NAME = "Visual search"
SETUP_NAMES = {"update_faces": "Performers", "update_search": SEARCH_NAME, "find_duplicates": SEARCH_NAME,
               "update_text": "Text reading", "find_doubts": SEARCH_NAME}


def not_set_up(root, mode):
    """The message a task fails with while its feature hasn't been chosen on Settings → Tools → StashNet, else None."""
    name = SETUP_NAMES.get(mode)
    chosen = {"Performers": core.learning, SEARCH_NAME: core.search_feature, "Text reading": core.text_feature}.get(name)
    if chosen and chosen(root) is None:
        return f"StashNet isn't set up yet: open Settings → Tools → StashNet and choose {name} before running this task"
    return None


def feature_off(root, mode, args=None):
    """The problem a mode answers with when its feature is turned off (faces_off, search_off), else None."""
    feature, problem = FEATURE_MODES.get(mode, (None, None))
    if mode == "performer" and stashnet_performer.by_profile(args or {}):
        return None  # compares what Stash says
    if feature == "faces" and core.learning(root) == "off":
        return problem
    if feature == "search" and core.search_feature(root) is False:
        return problem
    return None


def without_numpy(mode, args):
    """What a mode answers when numpy couldn't be installed; a task fails, so that Stash says why."""
    return empty_answer(mode, args, "needs_numpy")


def empty_answer(mode, args, problem):
    """A mode's answer with nothing in it and why (`problem`); a task has none, so it fails and Stash says why."""
    empty = {"identify": ("faces",), "performer": ("matches", "others"), "search": ("results",), "similar": ("results",), "for_you": ("results",),
             "duplicates": ("copies", "cut_of", "cuts", "markers") if args.get("item") is not None else ("groups",),
             "studio": ("items",), "text": ("items",), "unmatched": ("items",),
             "suggest_markers": ("markers",), "doubts": ("items",)}
    if mode not in empty:  # a task: it fails, and Stash's log says why
        raise RuntimeError({"search_off": "Visual search is off: turn it on under Settings → Tools → StashNet",
                            "faces_off": "Performers is off: turn it on under Settings → Tools → StashNet"}.get(
            problem, "numpy couldn't be installed (pip needs internet on the first run)"))
    frames = {"identify": {"frames": 0}, "performer": {"performer": None, "box": None, "facts": {}}, "search": {"tag": None}, "studio": {"read": 0}, "text": {"read": 0}, "unmatched": {"read": 0},
              "suggest_markers": {"every": None}, "doubts": {"kind": args.get("kind") or "wrong", "built_at": None, "answered": 0}}
    frames = {**frames.get(mode, {}), **({"total": 0} if mode in PAGED_MODES else {})}
    return {"problem": problem, **{key: [] for key in empty[mode]}, **frames}


def run_task(conn, mode, run):
    """A task's error only reaches Stash's log, so keep the last one for health to show, until a run succeeds."""
    error = None
    core.log("i", f"StashNet {core.VERSION}: {core.TASKS.get(mode, mode)} started")
    if mode in core.TASKS:
        core.beat(conn)
    try:
        return run(conn)
    except Exception as e:
        error = str(e)
        raise
    finally:
        with core.auto_state(conn) as state:
            errors = {key: value for key, value in (state.get("errors") or {}).items() if key != mode}
            state["errors"] = {**errors, mode: error} if error else errors
        task = core.TASKS.get(mode)
        if task:
            update_ended(conn, task)


def update_search(conn, auto):
    """The Update search index task: the index, then what suggest_markers learns from it."""
    answer = stashnet_indexing.build_search(conn, auto)
    if not answer.get("off"):
        stashnet_markers.update(conn)
    return answer


def main():
    payload = json.load(sys.stdin)
    conn, args = payload.get("server_connection") or {}, payload.get("args") or {}
    session = args.pop("session", None)  # stashnet-hooks.js's: popped before anything logs the arguments
    if session:
        conn = {**conn, "SessionCookie": session}
    stashnet_profile.run(core.data_dir(conn), args, lambda: answer(conn, args))


def without_numpy_answer(conn, args, mode):
    """The answer of what runs before numpy loads, else None: a hook (a bulk edit runs one per item), performer's facts
    alone (Stash and stored guesses), and a viewer's reactions as it plays."""
    if args.get("hookContext") is not None:
        write_down(conn, json.loads(args.get("pending") or "[]"))  # what stashnet-hooks.js held back
        return hook(conn, args["hookContext"])
    if mode == "performer" and stashnet_performer.facts_only(args):
        return stashnet_performer.performer(conn, args)
    if mode == "react":
        return stashnet_taste.react(conn, args)
    if mode == "forget_taste":
        return stashnet_taste.forget(conn)
    return None


def answer(conn, args):
    """Prints StashNet's answer to `args`, a hook's or a mode's."""
    mode = args.get("mode", "health")
    try:
        plugins = configure(core.Stash(conn))
        if args.get("hookContext") is None:
            take_pending(conn, plugins)
        apply_features(core.data_dir(conn))
        quick = without_numpy_answer(conn, args, mode)
        if quick is not None:
            print(json.dumps({"output": quick}))
            return
        for name in BLAS_THREADS:  # before numpy loads: ranking the index mustn't take every core from Stash
            os.environ.setdefault(name, str(core.WORKERS))
        core.np = people.ensure_numpy(core.data_dir(conn))
        if mode in core.TASKS and args.get("auto") and not settle(conn, mode):
            print(json.dumps({"output": {"deferred": True}}))
            return
        handlers = {"identify": lambda: stashnet_identify.identify(conn, args),
                    "performer": lambda: stashnet_performer.performer(conn, args),
                    "update_faces": lambda: run_task(conn, mode, lambda c: stashnet_learning.refresh(c, bool(args.get("auto")))),
                    "health": lambda: stashnet_checks.health(conn, args),
                    "update_search": lambda: run_task(conn, mode, lambda c: update_search(c, bool(args.get("auto")))),
                    "suggest_markers": lambda: stashnet_markers.suggest_markers(conn, args),
                    "update_text": lambda: run_task(conn, mode, lambda c: stashnet_reading.build_text(c, bool(args.get("auto")))),
                    "search": lambda: stashnet_search.search_text(conn, args), "similar": lambda: stashnet_search.similar(conn, args),
                    "for_you": lambda: stashnet_search.for_you(conn, args),
                    "duplicates": lambda: stashnet_duplicates.duplicates(conn, args),
                    "find_duplicates": lambda: run_task(conn, mode, lambda c: stashnet_duplicates.find_duplicates(c, args)),
                    "find_doubts": lambda: run_task(conn, mode, stashnet_doubts.find_doubts),
                    "doubts": lambda: stashnet_doubts.doubts(conn, args),
                    "answer_doubt": lambda: stashnet_doubts.answer_doubt(conn, args),
                    "studio": lambda: stashnet_reading.studio(conn, args),
                    "text": lambda: stashnet_reading.text_mode(conn, args),
                    "unmatched": lambda: stashnet_reading.unmatched_mode(conn, args),
                    "overlays": lambda: stashnet_overlays.overlays(conn, args),
                    "sources": lambda: stashnet_sources.list_sources(conn),
                    "add_index": lambda: stashnet_sources.add_index(conn, args),
                    "remove_index": lambda: stashnet_sources.remove_index(conn, args),
                    "check_ml": lambda: check_ml(args),
                    "backup": lambda: run_task(conn, mode, stashnet_backup.backup),
                    "backups": lambda: stashnet_backup.backups(conn),
                    "restore": lambda: run_task(conn, mode, lambda c: stashnet_backup.restore(c, args, reconfigure(conn)))}
        if mode not in handlers:
            raise ValueError(f"unknown mode {mode}")
        if core.np is None and mode not in ("health", "sources", "add_index", "remove_index", "check_ml", "overlays",
                                            "backup", "backups"):
            print(json.dumps({"output": without_numpy(mode, args)}))
            return
        setup = not args.get("auto") and not_set_up(core.data_dir(conn), mode)
        if setup:
            def refuse(c):
                raise RuntimeError(setup)
            run_task(conn, mode, refuse)
        off = feature_off(core.data_dir(conn), mode, args)
        if off:
            print(json.dumps({"output": empty_answer(mode, args, off)}))
            return
        print(json.dumps({"output": handlers[mode]()}))
    except Exception as e:
        print(json.dumps({"error": f"StashNet {core.VERSION}: {e}"}))


if __name__ == "__main__":
    main()
