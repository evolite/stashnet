# Plugin API

**API 5**, StashNet 0.38.0 and later. Other plugins call StashNet through Stash's `runPluginOperation`. Try any mode in the [Playground](playground.md) first; it shows the answer and the code.

- **`problem`:** `null`, or why there's no answer ([Problems and errors](plugin-api-troubleshooting.md)). A GraphQL error means a bad request or a bug.
- **One shape per mode,** with or without a `problem`.
- **Items** are `{type, id, at?}`. An `item` argument also takes a Stash link.
- **Types:** [plugin-api.schema.json](plugin-api.schema.json) (JSON Schema) has each mode's `<Mode>Args` and `<Mode>Answer`, for generated types or checking calls.
- **`limit`** caps the results. `search`, `similar`, `for_you`, `studio` and `text` also take **`offset`** (results to skip) and answer **`total`** (all results), for [paging](#paging).

=== "Basics"

    ## Calling StashNet

    ```js
    const ask = args => fetch('/graphql', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        query: 'mutation($a: Map) { runPluginOperation(plugin_id: "stashnet", args: $a) }',
        variables: { a: args },
      }),
    }).then(r => r.json()).then(j => j.data.runPluginOperation);
    ```

    ## Capabilities

    `health` returns `api` (now `5`) and `capabilities`, one name per mode. Check both. Otherwise ask users to update StashNet.

    `api` 5 removed the Tag review modes (`review_next`, `review_answer`, `review_status`, `review_suggest`) and their problems (`unknown_tag`, `too_few`). In [`suggest_markers`](#suggest_markers), `how` is never `review`, and the problem `no_examples` is now `no_markers`.

    `api` 4: [`for_you`](#for_you) takes `reverse`. An older StashNet ignores it and answers with the user's favourites' look-alikes, so check for `4` before you offer anything for deletion.

    `api` 3: [`text`](#text) for one `item` also carries its studio answer (`studio`, `guess`, `watermark`, `look`, `new_studio`, and its studio's site in `links`), so one call gives an item's handles, performers and studio. Ask `text` alone where you asked both; `studio` answers as before.

    `api` 2 renamed `add_database` and `remove_database` to [`add_index`](#add_index) and [`remove_index`](#remove_index). Catalogs replaced database indexes in their arguments, in [`sources`](#sources) and in `faces.external`. Problem codes were renamed too ([Troubleshooting](plugin-api-troubleshooting.md)). Every other mode answers as with `1`.

    ```js
    const health = await ask({ mode: 'health' });
    const usable = health.api >= 2 && health.capabilities.includes('duplicates');  // at least the api you were written for
    ```

    Modes, grouped as on this page:

    - **Basics:** [`health`](#health).
    - **Performers (identify):** [`identify`](#identify), [`performer`](#performer), [`update_faces`](#update_faces), [`sources`](#sources), [`add_index`](#add_index), [`remove_index`](#remove_index).
    - **Visual search:** [`search`](#search), [`similar`](#similar), [`for_you`](#for_you), [`react`](#react), [`forget_taste`](#react), [`duplicates`](#duplicates), [`find_duplicates`](#find-duplicates), [`suggest_markers`](#suggest_markers), [`find_doubts`](#doubts), [`doubts`](#doubts), [`answer_doubt`](#doubts), [`update_search`](#update_search).
    - **Text (OCR):** [`text`](#text), [`studio`](#studio), [`unmatched`](#unmatched), [`overlays`](#overlays), [`update_text`](#update_text).
    - **Maintenance:** [`check_ml`](#check_ml), [`backup`](#backup), [`backups`](#backups), [`restore`](#restore).

    ## Paging

    ```js
    const page = n => ask({ mode: 'search', text: 'red dress', limit: 100, offset: n * 100 });
    const first = await page(0);
    const pages = Math.ceil(first.total / 100);
    ```

    - `total` counts every result, on each page. Past the end, the list is empty.
    - `for_you` samples anew on each call: send the same `seed` with every page.
    - Without `total` in the answer, StashNet is older and ignores `offset`, so don't ask for page two.

    ## Combining calls

    Every mode names items as `{type, id}`, so one answer can feed the next call, and two answers about the same item can be joined. Two signals that agree, such as a match and the performer's name on screen, are surer than either alone.

    **Suggest everything for a scene:** performers and the studio, in one go.

    ```js
    const item = { type: 'scene', id: '123' };
    const [faces, studio, text] = await Promise.all([      // independent calls, so at once
      ask({ mode: 'identify', item }),
      ask({ mode: 'studio', item }),
      ask({ mode: 'text', item, names: ['performer'] }),   // problem 'ocr_off' with Text reading off
    ]);

    // a performer both seen (a match) and written (their name or handle on screen) is a sure suggestion
    const written = new Set((text.items[0]?.found ?? []).map(found => found.id));
    const performers = faces.faces.flatMap(face => face.matches)
      .filter(match => match.local)                        // in Stash already
      .map(match => ({ id: match.id, name: match.name, sure: written.has(match.id) }));

    const guess = studio.items[0]?.guess;                  // { id, name, how, sure, share } or null
    ```

    Show the suggestions. Once the user confirms, write them with Stash's own GraphQL (`sceneUpdate` with `performer_ids` and `studio_id`). StashNet never changes the library.

    More combinations:

    | Goal | Calls |
    |---|---|
    | Fill in a whole studio | [`studio`](#studio) with `which: 'missing'` for the sure guesses; then [`similar`](#similar) on that studio's scenes finds similar items without a studio, to offer as well. |
    | Keep the clean copy | [`duplicates`](#duplicates) for the groups; [`text`](#text) on each copy, to prefer one without a watermark or captions over StashNet's `keep`. |
    | Find more of a performer | [`text`](#text) with `query` set to their account handle lists the clips that show it; [`identify`](#identify) on each suggests performers to check before adding them. |
    | Tag new items | After each update, [`search`](#search) your learned tags over the new items; [`text`](#text) with `query` adds tags for words on screen, such as a site's name. |

    - **Check first:** `health` lists the modes the user's StashNet has (`capabilities`) and whether text is read (`search.ocr.on`). Leave out what's missing.
    - **What costs what:** `text`, `studio`, `for_you` and `similar` for an indexed item only read what's stored and answer in seconds. `identify` with an `item` reads frames.

    ## health

    What works, what's broken and what's left to do.

    ```js
    await ask({ mode: 'health' });
    await ask({ mode: 'health', checks: true });  // slower, see Checks
    ```

    **Arguments**

    | Argument | Required | Meaning |
    |---|---|---|
    | `checks` | optional | `true` adds [`checks`](#checks) to the response. A list of check ids runs only those, which is faster. |

    **Response**

    ```js
    {
      api,            // 5
      version,
      capabilities,   // see Capabilities
      ml_url,         // where StashNet looks for the ML server
      features: {     // what's turned on under Features on Tools → StashNet; null: not chosen yet, so nothing is read
        faces,        // 'off', 'databases' (performer indexes only), 'one', 'previews' or 'all'
        search,       // 'quick', 'fewer', 'all' or false
        text,         // 'previews', 'files' or false; independent of search
      },
      workers, cpus,  // items read at once during updates, and the CPU cores Stash can use
      match_threshold, suggest_genders,  // as set; suggest_genders [] is everyone
      text_max_minutes,  // Longest scene or clip, in minutes; 0 reads all
      faces: {
        problem,      // why performer suggestions don't work, or null
        performers,   // performers with a learned picture
        learned,      // learned pictures
        faces_from,   // { pictures, scenes, images, folder }: how many learned faces come from each (profile pictures, scenes, images, your faces folder)
        people,       // everyone identify can match, performer indexes included
        external,     // [{ site, name, performers, source, version, updated_at }]: source is
                      // 'catalog', 'link' or 'folder'; version is the catalog's, updated_at the index's (Unix time)
        built_at,     // performer gallery's last update (Unix time), or null
        learning,     // the same as features.faces
        auto_update,  // { on, mode: "off" | "on" | "relaxed", next_at }, see Auto-update
        task_error,   // why the last performer update failed, until one succeeds
      },
      search: {
        problem,      // why visual search doesn't work, or null
        model,
        pictures,     // pictures in the index
        types,        // what the index holds: ['marker', 'image', 'scene'] unless the user chose fewer
        marker,       // items of each type in the index
        image,
        scene,
        built_at,
        learned_tags, // tags learned for search
        learn_tags,   // the Learn your tags setting
        ocr: {        // reading text for studio
          on,         // the Text reading feature
          read,       // items whose text is read
          problem,    // null, or ocr_model (with checks: true)
          task_error, // why the last Read text (update_text) failed, until one succeeds
        },
        task_error,
      },
      checks,         // only with checks: true
    }
    ```

    **Checks**
    { #checks }

    What updates and Stash's **Generate** still have to do, as in [the StashNet page](../features/stashnet-page.md). Totals come from Stash's own counts; the checks for files Stash generated (sprites, previews, thumbnails, screenshots) look at every item's file, so they take longer on a big library. Don't ask on every start.

    ```json
    {"id": "scrubber_sprites", "feature": "search", "status": "warn", "ok": 790, "total": 791, "items": [{"type": "scene", "id": "42"}]}
    ```

    Find a check by `id`. `feature` is `faces`, `search`, `text` or `null` (every feature). `status` is `ok`, `warn`, `info` or `unknown`. `faces_pending`, `search_pending` and `text_pending` are `info` at most: new items wait for the next update, which is normal between updates. `items` lists up to 50 that don't pass.

    | id | Passes (`ok` counts) |
    |---|---|
    | `scrubber_sprites` | Scenes with sprite and `.vtt` files. |
    | `marker_screenshots` | Markers with a screenshot file. Items: `{type, id, scene}`. |
    | `markers_past_end` | Markers that start before their video ends. Items: `{type, id, scene}`. |
    | `scene_covers` | Scenes with a cover. |
    | `scene_previews` | Scenes with a preview video, looked up in Stash's generated folder. |
    | `clip_previews` | Clips (videos shown as images) with a preview video. |
    | `stashnet_update` | StashNet is as new as the version in the plugin source it was installed from, as Stash reads that source. Items: `{type: "version", id, installed}`, `id` being the newer version. `unknown` when StashNet wasn't installed from a source, or Stash can't read it. |
    | `library` | `info`. Its `counts`: `{performers, scenes, images, markers}`, for how long each feature's first update takes. |
    | `image_thumbnails` | Still images over 640 px with a thumbnail file. |
    | `scan_options` | Saved **Scan** options for covers, sprites and thumbnails that are on. Items: `{type: "option", id}`; all off until Scan options are saved. |
    | `ml_models` | The models of the features that are on that the ML server can run. Items: `{type: "model", id, error}`, `id` being `search`, `faces` or `ocr`. `unknown` when the ML server isn't reachable. |
    | `faces_pending` | Pictures and items the performer gallery has read. |
    | `faces_failed` | Those the last gallery update could read. Items have `error`. |
    | `search_pending` | Items the search index is up to date with. |
    | `search_failed` | Items the last index update could read. Items have `error`. |
    | `search_unreadable` | Items not set aside as unreadable. Items have `error`; a file gone from disk gives `File is missing: <path>`, also in `search_failed`. |
    | `text_pending` | Scenes and images whose text is read; the others wait for the next *Read text*. `info` at most. Only with **Text reading** on. |
    | `text_failed` | Those whose text could be read. Items have `error`. Only with **Text reading** on. |
    | `performer_faces` | Performers with a learned picture. Items have `name`. |
    | `performer_pictures` | Performers with a profile picture. Items have `name`. |
    | `scenes_with_performers` | Scenes with a performer. Counts only. |
    | `images_with_performers` | Images with a performer. Counts only. |

    **Auto-update**

    With [auto-update](../features/performers.md#auto-update) on (`faces.auto_update.on`), any add, edit or delete in Stash runs **Update performer gallery**, **Update search index** and **Read text** (after the search index has ended), each once it has been run by hand. Edits of fields the updates don't read queue nothing: ratings, plays, `organized`, details, and of a performer anything but `name`, `disambiguation`, `alias_list`, `image`, `gender` and `stash_ids` (the hook reads Stash's `inputFields`). Each update waits until no edit has come in for 60 seconds and 5 minutes have passed since the last round auto-update queued ended (the log says so meanwhile), and makes way for Stash's own jobs queued behind it (**Generate**, **Identify**): it queues itself again and answers `{ deferred: true }`. Run by hand, the tasks start at once. With no edits, `health` runs them at `faces.auto_update.next_at`, a day after the last. With `mode` `relaxed` (the `autoUpdate` setting `"relaxed"`; `"on"`, `"off"`, and `true`/`false` from older versions), an edit is noted and the updates are queued by the first edit or `health` call once 6 hours have passed since the last round, then wait until no edit has come in for 30 minutes; `next_at` says when edits waiting will run. Older versions ran it every N hours: `{hours, next_at}`.

    Run by auto-update, **Update performer gallery**, **Update search index** and **Read text** ask Stash only for the scenes, images and markers changed since their last listing (`updated_at`, on the item or its files). The gallery also reads every item of a performer whose profile pictures changed. The search index and Read text drop the items deleted since: the hook notes each delete in `<stash config>/stashnet/deleted.jsonl`, kept 7 days. Run by hand, a day after the last full listing, or after a change of what they read (level, model, text options), they list the whole library, a page at a time, and drop what Stash no longer has. A stopped update drops nothing, and the next one lists everything again.

=== "Performers (identify)"

    ## identify

    Suggests performers for a frame, image or scene. Send `image`, `item` or both.

    === "Scene link"

        ```js
        await ask({ mode: 'identify', item: 'http://localhost:9999/scenes/123?t=312' });
        ```

    === "Frame on screen + scene"

        ```js
        await ask({
          mode: 'identify',
          image: jpegBase64,                           // plain base64, no "data:" prefix
          item: { type: 'scene', id: '123', at: 312 }, // also read frames around `at`
          exclude_ids: ['45'],                         // performers already on the item
          genders: ['FEMALE', 'TRANSGENDER_FEMALE'],   // only suggest these
        });
        ```

    === "Image"

        ```js
        await ask({ mode: 'identify', item: { type: 'image', id: '88' } });
        ```

    **Arguments**

    | Argument | Required | Meaning |
    |---|---|---|
    | `image` | optional | The frame on screen, base64 JPEG. Counts double. |
    | `item` | optional | <code>{type: scene&#124;image, id, start?, end?, at?}</code> or a Stash link. `at` (seconds) reads the 12 seconds around it; `start`/`end` limit the range. |
    | `exclude_ids` | optional | Your performer IDs to leave out. |
    | `genders` | optional | Only suggest these: `FEMALE`, `MALE`, `TRANSGENDER_FEMALE`, `TRANSGENDER_MALE`, `INTERSEX`, `NON_BINARY` (Stash's names). People whose gender isn't known are always suggested. Default: the **Suggest genders** setting. |
    | `limit` | optional | Most suggestions per person, default 3. |

    **Response**

    ```json
    {
      "problem": null,
      "frames": 8,
      "faces": [
        {
          "box": [x1, y1, x2, y2],
          "matches": [
            { "id": "12", "name": "Ann", "score": 0.61, "local": true, "stash_ids": [...], "disambiguation": "",
              "handle": "ann_rose" },
            { "id": "person:my-site:<id>", "name": "Bea", "score": 0.42, "local": false,
              "stash_ids": [{ "endpoint": "https://stash-box.example/graphql", "stash_id": "<id>" }],
              "image_url": "https://...", "disambiguation": "" }
          ]
        }
      ]
    }
    ```

    - `handle`: an account handle read in the item's text ([Text Reading](../features/text-reading.md)) that names this person, or null. The face and the handle on screen agree, so the suggestion is all but sure. Only with an `item` and **Text reading** on, once the item's text is read.
    - One entry per person on screen, biggest first. Without one, the whole clip is one entry with `box: []`, and `picture`: a square base64 JPEG of the clearest face in the frames StashNet read (left out when there's none). Show it where you'd crop the box. With two or more people in those frames, it may not be the one matched.
    - `local: false`: not in Stash yet. `stash_ids`, `name` and `image_url` let you create it.
    - An unknown gender in `genders` is a GraphQL error.

    ## performer

    What is known of someone, and who matches them best ([Same Type](../features/performers.md#same-type)): one of the user's performers, the person in a scene or an image, or in a picture you send. It compares the face, ethnicity, height, age, breast size and body. They needn't look alike: the face is one trait, and can be left out.

    ```js
    await ask({ mode: 'performer', item: { type: 'performer', id: '12' } });
    await ask({ mode: 'performer', item: 'http://localhost:9999/performers/12' });   // or their Stash link
    await ask({ mode: 'performer', item: { type: 'scene', id: '123', at: 312 } });   // the person around 5:12
    await ask({ mode: 'performer', image: base64 });                                 // the largest face in a picture
    await ask({ mode: 'performer', item: { type: 'performer', id: '12' }, traits: ['height', 'hair'] });  // without the face
    await ask({ mode: 'performer', item: { type: 'performer', id: '12' }, limit: 0 });  // only the facts, at once
    ```

    **Arguments**

    | Argument | Required | Meaning |
    |---|---|---|
    | `item` | one of these | `{type: 'performer', id}`, or a scene or image, `{type, id, at?, start?, end?}`: the clearest face of its frames. Or its Stash link. |
    | `image` | one of these | Base64 picture: its largest face. With a scene or image as `item` too, that face is followed through its frames, which is surer. |
    | `traits` | optional | What counts: `face`, and the hard facts `ethnicity`, `height`, `age`, `bust`, then `body`, `hair`, `eyes`, `fake`. Default all. Without `face`, what Stash says ranks them, which works for a performer with **Performers** off. |
    | `genders` | optional | As for [`identify`](#identify); `[]` is everyone. Default: the performer's own gender, else the **Suggest genders** setting. |
    | `limit` | optional | Most `matches`, and most `others`, default 24. `0`: only the facts. For a performer that reads Stash and what the last update stored, without numpy or the ML server, so it answers at once, also with **Performers** off. |

    **Response**

    ```js
    {
      problem,            // null, or see Troubleshooting: not_learned, no_face
      performer,          // the performer asked about, or the one the picture surely shows; else null
      box,                // for a picture, scene or image: where the face looked at is, [x1, y1, x2, y2]; null for a performer
      facts: {            // what is known of them
        ethnicity: 'latin', height: 160, age: 26, hair: 'brunette', eyes: 'brown', fake: 'natural',
        bust: { cups: 7, us: '34DDD', eu: '75F', guessed: false },  // their measurements in Stash, as US and EU sizes
        body: [39, 24, 35],                                        // bust, waist, hips in inches
      },                  // without measurements:  bust: { cups: 3.4, us: 'C', eu: 'C', guessed: true, pictures: 6 }
      matches: [          // in the user's Stash, best match first; often a handful, sometimes none
        { id, score, same, why: [            // every trait they share at least partly; match is 0 to 1
          { trait: 'face', match: 0.83 },
          { trait: 'height', apart: -3, match: 1 },            // 3 cm shorter
          { trait: 'age', apart: 6, match: 0.9 },              // 6 years older
          { trait: 'bust', apart: 1, match: 0.86, guessed: true, pictures: 6 },
          { trait: 'hair', value: 'brunette', match: 1 },
        ] },
      ],
      others: [           // people of the performer indexes who aren't in Stash, with a very similar face
        { id, name, score, same, local: false, stash_ids, image_url, disambiguation },
      ],
    }
    ```

    **Facts**

    - **Only what is known** is in `facts`: a field Stash leaves empty is left out. A picture of someone who isn't one of the user's performers has only a guessed `bust`, if any.
    - **`bust.us` and `bust.eu`** are the sizes to show, whatever form Stash has it in: 75E is `us: '34DD', eu: '75E'`. US cups run AA, A, B, C, D, DD, DDD, G, H…; international ones AA, A, B, C, D, E, F, G, H…, with the band in cm (32 is 70, each 2 inches more 5 cm).
    - **A guess has no band:** pictures can't tell it. It's the cup alone, at a 32 band, and about a cup off on average, so show it as estimated, such as "about C".
    - **`bust.cups`** isn't a size to show: it's the size as one number, for comparing. A is 1, B 2, and so on, with a band 4 inches over 32 counting 2 more, so 34D is 5, the same as 32DD.
    - **A guess never replaces measurements.** `guessed` says which you got; a plugin that fills in Stash's fields fills only empty ones.
    - **Guesses come from** their profile picture and up to 8 scene frames and images where they were recognised, read by *Update performer gallery* with **Visual search** on. Until then there's no `bust` for them. Right after StashNet is updated, `pictures` may be missing until that update runs.

    **Matches**

    - **Hard facts first:** someone of another ethnicity, or more than 8 cm, 8 years or 2 cups apart, is left out whatever their face. A fact missing in Stash doesn't rule them out while at least half are known. Leave one out of `traits` to not ask for it.
    - **`others`** are compared by face alone: an index doesn't hold their facts.
    - **`score`** orders them, 0 to 1, by what you asked for.
    - **`same`:** possibly the same person (a face of 0.5 or more). These come first.
    - **`why`** names each trait they share at least partly, for you to word, such as "cup size matches (86%)":
        - **`match`**, 0 to 1: how close they are in it. For `face` it's how alike the faces are, named from 0.43 and very similar from 0.71, and only with `face` in `traits`. A trait that must be the same (`ethnicity`, `hair`, `eyes`, `fake`) is 1 and gives its `value`.
        - **`apart`:** theirs minus this person's, in cm for `height`, years for `age` (positive is older) and cups for `bust`; for `body` the inches between their bust, waist and hips on average.
        - **`guessed`:** one of the two has no measurements, so breast size is guessed ([how well](../features/performers.md#same-type)); `pictures` is how many, of the one with fewer. A guess from one picture is less sure than from six.
    - **A picture of one of the user's performers** is compared by what Stash says about them. Of anyone else only the face and breast size are compared: ethnicity, height and age aren't guessed.
    - It asks the ML server only for a scene, an image or a picture.
    - A performer who doesn't exist is a bad request.

    ## update_faces

    Runs *Update performer gallery*. Prefer starting the task.

    ```js
    await ask({ mode: 'update_faces' });
    ```

    No arguments.

    **Response**

    ```js
    {
      mode,        // 'full' (the whole library was listed) or 'delta' (only what changed)
      performers,  // performers with a learned picture
      learned,     // learned pictures
      new,         // pictures newly learned from scenes and images
      failed,      // to be retried next update
    }
    ```

    ## sources

    The performer indexes that can be added: those of each catalog added. Before `api` 2, `catalogs` and `catalog` were called `indexes` and `index`.

    ```js
    await ask({ mode: 'sources' });
    ```

    No arguments.

    **Response**

    ```js
    {
      problem,      // null
      catalogs: [{ url, name, problem }],  // problem: null, or catalog_unreachable
      sources: [{
        site,       // the index's ID in its catalog
        name,
        performers,
        bytes,      // download size
        genders,    // ['FEMALE']
        added,      // already added
        connected,  // always true
        catalog,    // the catalog it's from
        version,    // from the catalog, or null
        updated_at, // Unix time, or null
      }],
    }
    ```

    ## add_index

    Adds an index from a [catalog](index-format.md#catalog), or by link a [premade index](index-format.md) or a catalog. An index is downloaded now. Before `api` 2 this was `add_database`, with `index` for `catalog`.

    ```js
    await ask({ mode: 'add_index', source: 'my-site', catalog: 'https://example.com/index.json' });
    await ask({ mode: 'add_index', url: 'https://example.com/my-site.zip' });
    await ask({ mode: 'add_index', url: 'https://example.com/index.json' });
    ```

    | Argument | Required | Meaning |
    |---|---|---|
    | `source` | `source` or `url` | A `site` from [`sources`](#sources), with its `catalog`. |
    | `catalog` | with `source` | Its `catalog` from [`sources`](#sources). |
    | `url` | `source` or `url` | Web address (http or https) of an index `.zip` or a catalog. Local paths are not accepted. |

    **Response:** `{ problem, site, performers, catalog }`. For a catalog link, `catalog` is `{ url, name, indexes }` and nothing is downloaded yet; otherwise it's `null`. `problem` is `index_unreachable`, `not_an_index`, `wrong_model`, `index_damaged`, `site_taken` or `catalog_unreachable`. Nothing is added then.

    ## remove_index

    Removes a performer index and its files. Ask the user to confirm first. Before `api` 2 it was `remove_database`, with `index` for `catalog`.

    ```js
    await ask({ mode: 'remove_index', site: 'my-site' });
    await ask({ mode: 'remove_index', catalog: 'https://example.com/index.json' });
    ```

    | Argument | Required | Meaning |
    |---|---|---|
    | `site` | `site` or `catalog` | A `site` from `health`'s `faces.external`. |
    | `catalog` | `site` or `catalog` | A catalog's `url` from [`sources`](#sources): it's removed with every index added from it. |

    - `source: 'link'`: the link and its files are removed.
    - `source: 'catalog'`: the index and its files are removed; the catalog stays.
    - `source: 'folder'`: `problem: 'not_removable'`; StashNet leaves it alone.

    **Response:** `{ problem }`.

=== "Visual search"

    ## search

    Markers, images and scene moments that look like a description ([Visual Search](../features/visual-search.md)). A text naming one of your learned tags (or an alias) finds what that tag's items look like ([Your tags](../features/visual-search.md#your-tags)).

    ```js
    await ask({ mode: 'search', text: 'red dress', types: ['marker', 'image', 'scene'], limit: 500 });
    ```

    **Arguments**

    | Argument | Required | Meaning |
    |---|---|---|
    | `text` | required | The description. |
    | `types` | optional | Any of `marker`, `image` and `scene`. Default all. |
    | `limit` | optional | Most results to return, default 500. |
    | `offset` | optional | Results to skip, for [paging](#paging). Default 0. |
    | `learned` | optional | `false` searches by the words even when they name a learned tag. |

    **Response**

    ```js
    {
      problem,            // null, or see Troubleshooting
      tag,                // the learned tag searched for, or null when the words were
      results: [          // closest first, each item once
        {
          type,           // "marker", "image" or "scene"
          id,
          score,
          at,             // only for a scene, marker or clip: the second of its best-matching frame
        },                //   (in the scene's time for a marker, the clip's for a clip)
      ],
      total,              // every result there is, for paging
    }
    ```

    ## similar

    `search` from an item instead of words ([Similar](../features/similar.md)).

    ```js
    await ask({ mode: 'similar', item: { type: 'scene', id: '123', at: 312 } });   // or type 'marker' / 'image'
    await ask({ mode: 'similar', item: { type: 'marker', id: '45' }, image: jpegBase64 });  // the frame on screen
    ```

    **Arguments**

    | Argument | Required | Meaning |
    |---|---|---|
    | `item` | required | <code>{type: marker&#124;image&#124;scene, id, at?}</code>, or a Stash link to a scene or image. |
    | `image` | optional | The frame on screen, plain base64 JPEG. |
    | `average` | optional | `true`: each result counts with the average of its frames instead of its best one, so a whole scene is compared with whole scenes. |
    | `types` | optional | As in `search`. |
    | `limit`, `offset` | optional | As in `search`. |

    Compares `image` when given, else the item (a scene at `at`, or whole). Leaves out the item and the rest of its scene.

    **Response**

    The same shape as [`search`](#search), without `tag`.

    ## for_you

    Markers, images and scene moments that look like what the user likes. Each call takes a new sample of liked items, so results change ([For You](../features/similar.md#for-you)).

    ```js
    await ask({ mode: 'for_you' });
    await ask({ mode: 'for_you', types: ['marker', 'image'], limit: 200, seed: 42 });
    await ask({ mode: 'for_you', reverse: true, limit: 50 });   // what the user would miss least
    ```

    **Arguments**

    | Argument | Required | Meaning |
    |---|---|---|
    | `types` | optional | As in `search`. |
    | `limit`, `offset` | optional | As in `search`. |
    | `seed` | optional | An integer. The same one gives the same order again; page with the same one. |
    | `react` | optional | Reactions to note first, as in [`react`](#react): a viewer sends what it saw played along with its next `for_you` call. |
    | `reverse` | optional | `true` for [the reverse](#in-reverse). Needs `api` 4. |

    **Response**

    The same shape as [`search`](#search), best first.

    - Looks watched to the end (from [`react`](#react)) count as liked too. StashNet keeps the look of every liked item, so a deleted one still counts, fading with age.
    - A picture that looks almost the same as a disliked one at full strength (rated in your bottom twentieth) is left out; one that looks a lot like a disliked one (your bottom tenth) comes later.

    ### In reverse

    With `reverse: true`: what the user would miss least, to review for deletion ([Reversed](../features/similar.md#reversed)). StashNet only suggests; it never deletes. Images and scenes, unless `types` says otherwise.

    - **`why`** on each result is `rated` for what the user rated low, which comes first with a `score` of 1, and `look` for what looks unlike anything they like. A higher `score` is less for them.
    - Liked items, the scenes and markers they belong to, and items rated in between are never in it. To let the user keep a suggestion, rate it or send a `like` with [`react`](#react): it's gone from the next call.
    - The order is the same on each call until a reaction or the search index changes, so `seed` does nothing. Deleting items moves the next ones up: after deleting, ask from the same `offset` less the number deleted.
    - A `look` is a guess. Show the item and ask before deleting it.

    ## react

    Notes reactions to items for [`for_you`](#for_you): likes (watched to the end or looped) and dislikes. StashNet keeps each item's look from the search index, so a deleted item still counts. It needs no numpy, so it answers fast ([For You](../features/similar.md#for-you)).

    ```js
    await ask({ mode: 'react', items: [{ type: 'image', id: '45', signal: 'like' }] });
    await ask({ mode: 'forget_taste' });   // forgets every reaction
    ```

    **Arguments**

    | Argument | Required | Meaning |
    |---|---|---|
    | `items` | yes | `[{ type, id, signal }]`: `type` scene, image or marker; `signal` `like`, `dislike` or `clear` (forget that item). |

    **Response**

    ```js
    { noted }   // how many reactions were kept; forget_taste answers { forgotten: true }
    ```

    A rating needs no call, whoever rates it: a scene or image rated in the rater's top quarter (of every rating in Stash) is a like, weighted rating/100, in their bottom tenth a dislike, and in between forgets it. With fewer than 30 ratings, 80 and up is a like and 20 and down a dislike. `rating100` is the same whatever rating system Stash shows.

    ## duplicates

    Videos in the library more than once: clips (StashNet's word for videos Stash lists as images; their type is `image`), scenes and markers, and pictures (Stash's other images) when `image` is in both `of` and `against`. A picture is only ever a copy of another picture, never a cut ([Duplicates](../features/duplicate-clips.md)).

    === "Clips"

        ```js
        await ask({ mode: 'duplicates' });
        ```

    === "Other types"

        ```js
        await ask({ mode: 'duplicates', of: ['image'], against: ['image', 'scene', 'marker'] });
        ```

    === "One item"

        ```js
        await ask({ mode: 'duplicates', item: { type: 'image', id: '12' }, against: ['scene', 'marker'] });
        ```

    **Arguments**

    | Argument | Required | Meaning |
    |---|---|---|
    | `of`, `against` | optional | Lists of `image` (clips), `scene` and `marker`. `of` is compared with `against`. Give one and the other matches it. Default clips with clips, or the first type the index holds. Only types in `health`'s `search.types` can be compared. |
    | `item` | optional | `{type, id}` or a Stash link: how other items relate to this one. `against` defaults to the item's own type, and `of` is ignored. |

    **Response**

    === "Groups"

        ```js
        { problem: null,
          groups: [{ keep: { type: 'scene', id: '5' },
                     copies: [{ type: 'image', id: '34' }],
                     cuts: [{ type: 'image', id: '56', at: 12.5 }],
                     markers: [{ type: 'marker', id: '7' }] }] }
        ```

        - `keep` is the best copy. `copies` are within 10 % of its length; `cuts` are shorter and start `at` seconds into it.
        - A copy or cut that matched only mirrored left to right has `mirrored: true`.
        - `markers` show the same moment. A group of only markers has `keep: null`.
        - With scenes in `against`, a clip that matches a marker is a cut of the marker's scene, starting there.

    === "One item"

        ```js
        { problem: null,
          copies: [{ type: 'scene', id: '5' }],
          cut_of: [{ type: 'scene', id: '9', at: 23.5 }],   // this item starts 23.5 s into scene 9
          cuts: [],                                          // items that are cuts of this one, with `at`
          markers: [{ type: 'marker', id: '7' }] }
        ```

    `problem` is `null`, `index_empty`, or `type_not_indexed` when a type asked for isn't in the index (the user chose not to index it). With `item`, also `not_video` (Stash has no video or picture by that id) and `not_indexed`; a picture answers with its `copies` only.

    The first call for new types takes a while. Later ones answer in seconds.

    ### Find duplicates

    To show that first, slow comparison in Stash's task list, with its progress and a Stop button, start a plugin job with `mode: 'find_duplicates'` and the same `of` and `against`, wait for its job to end, then call `duplicates`, which then answers in seconds. Pass no `task_name`: the mode isn't one of StashNet's tasks under **Settings → Tasks**, since only plugins need it. `description` names the job in the task list. The job changes nothing in the library; it fails, with the reason in Stash's log, when `duplicates` would answer with a `problem`.

    ```js
    const job = (await gql(`mutation($a: Map) { runPluginTask(plugin_id: "stashnet", description: "Find duplicates", args_map: $a) }`,
      { a: { mode: 'find_duplicates', of: ['image'], against: ['image', 'scene', 'marker'] } })).runPluginTask;
    // wait until jobQueue no longer lists `job`, then:
    await ask({ mode: 'duplicates', of: ['image'], against: ['image', 'scene', 'marker'] });
    ```

    ## doubts

    Tags that look wrong or missing: scenes and images whose picture doesn't fit a tag they carry, or fits one they don't. Needs Visual search. StashNet only says which, and changes nothing: ask the user, then change Stash yourself.

    First run `find_doubts` as a plugin job, which takes a while. Like [`find_duplicates`](#find-duplicates), pass no `task_name`.

    ```js
    await gql(`mutation($a: Map) { runPluginTask(plugin_id: "stashnet", description: "Check tags", args_map: $a) }`,
      { a: { mode: 'find_doubts' } });
    // when the job has ended:
    await ask({ mode: 'doubts', limit: 50 });
    ```

    ```js
    { problem: null, kind: 'wrong', built_at: 1797900000, total: 812, answered: 3,
      items: [{ type: 'image', id: '12', tag: 'Beach', score: 0.01 }] }   // the least likely first
    ```

    `score` is how likely the tag is on the item, by a model that didn't learn from that item; only scores under 0.5 (less likely than not) are doubts, and many of them are still right. Only tags on 30 or more indexed items are checked, and only tags that are on the item itself. `problem` is `null` or `not_checked`.

    `kind: 'missing'` asks the other way round: which of your 50 most used tags an item looks like it lacks, the most likely first (scores of 0.5 and up). Only tagged items are checked. An older StashNet ignores `kind` and its answer has none, so check `kind` before offering to add anything.

    ```js
    const answer = await ask({ mode: 'doubts', kind: 'missing', limit: 50 });
    ```

    Tell StashNet what the user said, so it isn't asked again (`clear` takes an answer back):

    ```js
    await ask({ mode: 'answer_doubt', item: { type: 'image', id: '12' }, tag: 'Beach', answer: 'no' });
    ```

    ## suggest_markers

    Suggests markers for a scene: one where each new act or position begins, tagged with a primary tag your own markers use. It reads only the search index and writes nothing to Stash. It answers within a second once it has learned your tags (at *Update search index*, or else on the first call, which takes some tens of seconds); extra `tags` can take some seconds. Needs Visual search. Only for a scene without markers: one that has any answers `has_markers`.

    ```js
    await ask({ mode: 'suggest_markers', item: { type: 'scene', id: '123' } });
    await ask({ mode: 'suggest_markers', item: 'http://localhost:9999/scenes/123', tags: ['Facial'] });
    ```

    **Arguments**

    | Argument | Required | Meaning |
    |---|---|---|
    | `item` | yes | A scene, as `{type: 'scene', id, start?, end?}` or its Stash link. `start` and `end` (seconds) limit what is looked at; a marker can still begin a little before `start`. |
    | `tags` | optional | Tag names or aliases to find and mark too. |
    | `min_score` | optional | 0 to 1. Markers scoring under this are left out. Without it, all are given. 0.4 gives about half as many, a few more of them right. |

    **Response**

    ```js
    {
      problem,          // null, or see Troubleshooting: index_empty, not_indexed, type_not_indexed, has_markers, no_markers
      every,            // seconds between the indexed frames: how precise a start can be
      markers: [        // by start
        {
          start, end,   // seconds
          tag,          // { id, name }, the primary tag; id null for a tag Stash doesn't have
          tags,         // [{ id, name }]: extra tags, when it isn't sure which of two it is
          score,        // 0 to 1; for how 'markers', its mean probability, of all the marker tags and 'nothing to mark'
          how,          // markers | learned | words
        },
      ],
    }
    ```

    - **Which tags:** those that are the primary tag of 5 or more indexed markers, learned from those markers and the scene frames they cover by *Update search index* (or on the first call). Each frame is also compared with its scene's average, so who is in it matters less. One primary tag at a time; when it scores under 0.5 and the next best has at least 0.6 of its score, that one comes in `tags`.
    - **Lead-up:** each marker starts 2 seconds before its tag is seen. StashNet notes those starts, and a marker made at one of them is learned from that many seconds in, so the lead-up isn't learned as the act (a marker too short to spare it is learned whole). Markers made by hand are learned from their start.
    - **What isn't marked** (intros, talking, undressing) is learned from what comes before the first marker of scenes with 3 or more markers. A marker without an end covers up to the next one, 2 minutes at most.
    - **`tags`** are searched besides them. One that is a marker tag is among them already. Any other gets its own markers, which can overlap the rest: found by its [learned search](../features/visual-search.md#your-tags) (`learned`), or its words alone (`words`, the least sure).
    - **How sure to be:** treat them as a starting point to check, not as finished markers. In a test on well-marked scenes it found under a third of the markers, and well under half of what it suggested matched one (the right tag within 45 seconds).
    - **`every`** depends on the Visual search level and the scene's length: a scene is read from its scrubber sprite, so at most 81 frames.

    ## update_search

    Runs *Update search index*. It can take hours, so prefer starting the task.

    ```js
    await ask({ mode: 'update_search' });
    ```

    No arguments.

    **Response**

    ```js
    {
      mode,              // 'full' or 'delta', as in update_faces
      pictures,          // pictures in the index
      new,               // pictures added by this update
      failed,            // items to try again next update
      unreadable,        // items skipped until they change
      marker,            // items of each type in the index
      image,
      scene,
      duplicate_groups,  // groups of duplicate clips, null if they couldn't be prepared
      learned_tags,      // tags learned for search, null if they couldn't be (search keeps the ones before)
    }
    ```

    With **Visual search** off: `{ off: true }`. Older versions also read the text and returned `text_read`. [`update_text`](#update_text) does that now.

=== "Text (OCR)"

    ## text

    The text read in scenes and images, and the studios and performers it names ([Text Reading](../features/text-reading.md)). It only reads what *Read text* stored, so it answers in about a second for a whole library. Needs **Text reading** on.

    ```js
    await ask({ mode: 'text', item: 'http://localhost:9999/scenes/123' });   // what was read in one item
    await ask({ mode: 'text', query: 'instagram.com/ann_rose' });           // items whose text contains this
    await ask({ mode: 'text', names: ['studio', 'performer'] });            // items that name a studio or performer
    ```

    **Arguments**

    | Argument | Required | Meaning |
    |---|---|---|
    | `item` | optional | One scene or image, as `{type, id}` or a Stash link. |
    | `query` | optional | Only items whose text contains this. Case, spaces and punctuation are ignored, so `Northlight . com` finds `NORTHLIGHT.COM`. |
    | `names` | optional | Any of `studio` and `performer`: fill in `found`. Without `item` or `query`, only items that name one are returned. |
    | `types` | optional | Any of `scene` and `image`. Default both. |
    | `hosts` | optional | As in [`studio`](#studio). |
    | `limit`, `offset` | optional | As in [`studio`](#studio). |

    With none of `item`, `query` and `names`, every item read is returned.

    **Response**

    ```js
    {
      problem,            // null, needs_numpy, ocr_off, nothing_read; with item: not_read, too_long
      read,               // items whose text is stored
      items: [
        {
          type, id,
          text,           // what was read, most letters first (watermarks and handles before an overlay's numbers)
          found,          // with names: [{ kind: 'studio' | 'performer', id, name, key }], likeliest first per kind
          cam,            // true when the text shows a cam stream's overlay (Lovense): a cam recording, as in studio
          handles,        // [{ host, handle, url, performer: { id, name } | null, new_performer }]: account handles
                          // read (see Text reading); url is the handle's profile page on its host, or null (no host,
                          // or a host without profile pages); new_performer is { name, disambiguation, image_url,
                          // stash_ids: [{ endpoint, stash_id }] } or null: no performer in Stash has the handle, but
                          // a performer index person has it as name or alias; add them from that stash-box
          links,          // [{ kind: 'profile' | 'community' | 'studio', url, name }]: where the text points, each
                          // once: handles' profile pages, subreddits (r/name) and the sites of the studios it names
          studio, guess, watermark, look, new_studio,
                          // with item only: the item's studio answer, as in studio (null when studio can't answer);
                          // its studio's site is added to links. So one call gives an item's handles, performers and
                          // studio. Without item these are left out, so a whole-library call stays quick.
        },
      ],
      total,              // every item there is, for paging
    }
    ```

    - A name counts when its name, alias or website (studios) or account handle (performers: the end of a link on their page) is in the text, at least 5 letters or digits long. A host's name never counts.
    - `key` is what was matched, lowercased without spaces or punctuation.
    - A marker as `item`, an empty `query`, or an unknown value in `names` or `types` is a GraphQL error.

    ## studio

    Which studio made a scene or image, from the text read in it and from the studios of the items that look most alike ([Studios](../features/text-reading.md#studios)). With **Text reading** off, or for an item whose text isn't read yet, the look alone guesses. With **Visual search** off, the watermarks alone guess.

    ```js
    await ask({ mode: 'studio', item: 'http://localhost:9999/scenes/123' });   // one scene or image
    await ask({ mode: 'studio' });                                              // items without a studio that StashNet can guess
    await ask({ mode: 'studio', which: 'differs', types: ['image'] });          // a watermark names another studio than the stored one
    ```

    **Arguments**

    | Argument | Required | Meaning |
    |---|---|---|
    | `item` | optional | One scene or image, as `{type, id}` or a Stash link. `which` and `types` are ignored. |
    | `which` | optional | `missing` (default): items without a studio, or with a host as their studio, that have a guess or a `new_studio`. `differs`: items whose watermark names another studio than the stored one (or its parent or a child), a studio not in Stash included, a host as studio included; none without text. `all`: every item in the search index. |
    | `types` | optional | Any of `scene` and `image`. Default both. |
    | `hosts` | optional | Names or studio IDs to treat as hosts instead of the default list: video sites and social networks such as Instagram, Reddit, Twitter and TikTok. |
    | `limit` | optional | Most items to return. Default all. |
    | `offset` | optional | Items to skip, for [paging](#paging). Default 0. |

    **Response**

    ```js
    {
      problem,            // null, needs_numpy, index_empty; with item: not_indexed. With Visual search off:
                          // ocr_off, nothing_read; with item: not_read, too_long
      read,               // items whose text is stored (all types), 0 with Text reading off
      items: [            // sure guesses first, then watermarks before looks, then by share
        {
          type, id,
          studio,         // the stored one: { id, name, host } or null; host: true when it's a host, like a video site
          guess,          // { id, name, how: 'watermark' | 'look', sure, share } or null
          watermark,      // [{ id, name, key }]: every studio whose name, alias or website is in the text, likeliest first
          look,           // { id, name, share } or null: the studio most common among the 25 most alike items
          new_studio,     // { name, parent, sites, stash_id, endpoint, key } or null: a watermark of a studio that isn't
                          // in Stash yet, from the list of known studios StashNet ships; add it from that stash-box
          handles,        // [{ host, handle, url, performer: { id, name } | null, new_performer }]: account handles
                          // read (see Text reading); url is the handle's profile page on its host, or null (no host,
                          // or a host without profile pages); new_performer is { name, disambiguation, image_url,
                          // stash_ids: [{ endpoint, stash_id }] } or null: no performer in Stash has the handle, but
                          // a performer index person has it as name or alias; add them from that stash-box
          links,          // [{ kind: 'profile' | 'community' | 'studio', url, name }]: where the text points, each
                          // once: handles' profile pages, subreddits (r/name) and the sites of the studios it names
          text,           // what was read, most letters first (as in text)
        },
      ],
      total,              // every item there is, for paging
    }
    ```

    - A watermark is sure. Without one, the look is sure when its `share` is over 0.5. Below that, decide yourself how low a share you trust.
    - `share` is the look's even when the watermark is the guess, so you see when the two agree. Hosts are never the look, but count in its share.
    - `guess` is always a studio in Stash. A watermark of one that isn't comes as `new_studio`, and then the look's guess isn't sure.
    - For a cam recording (its text shows a cam stream's overlay, see `cam` in the text mode), a cam site among the alike items wins the look (Chaturbate, Stripchat, CamSoda, MyFreeCams, BongaCams, or a studio under one). A look of any other studio isn't sure.
    - A marker as `item`, or an unknown value in `types` or `which`, is a GraphQL error.

    ## unmatched

    Text that recurs across your library but names nothing: no studio or performer in Stash, no host or cam site. Most items first, so the top of the list is what one new studio or alias in Stash would name in the most items. It only reads what *Read text* stored. Needs **Text reading** on.

    ```js
    await ask({ mode: 'unmatched' });                    // in 5 or more items
    await ask({ mode: 'unmatched', min_items: 20 });
    ```

    **Arguments**

    | Argument | Required | Meaning |
    |---|---|---|
    | `min_items` | optional | Only text in at least this many items. Default 5. |
    | `types` | optional | Any of `scene` and `image`. Default both. |
    | `hosts` | optional | As in [`studio`](#studio). |
    | `limit`, `offset` | optional | As in [`studio`](#studio). |

    **Response**

    ```js
    {
      problem,            // null, needs_numpy, ocr_off, nothing_read
      read,               // items whose text is stored
      items: [
        {
          text,           // the line as most often read: 'ZFilmz', 'kuray.com'
          key,            // the same lowercased without spaces, punctuation or a site's ending: 'zfilmz', 'kuray'
          count,          // how many scenes and images show it, in any spelling
          spellings,      // the same text read a little differently elsewhere: ['hardCo', 'Mhard'], or []
          examples,       // up to 5 of them: [{ type, id }]
          new_studio,     // as in studio: a known studio StashNet ships that the text names, to add, or null
        },
      ],
      total,
    }
    ```

    - Only short lines count (one or two words), as a watermark reads. Captions, numbers, account handles and words under 5 letters don't.
    - **One text read differently is one entry.** A watermark the OCR reads a letter off in places (MhardCo, AhardCo, hardCo, Mhard) comes once, with its other `spellings`, and `count` covers them all. Short words aren't joined: Kitten and Kitty stay apart.
    - **A performer's handle cut off** at either end is theirs, and left out: MhardCo of Rmhardco, KURAY of Kate Kuray.
    - Overlay and ad words that name nobody (Lovense, level, queue, promo code) are left out.
    - Once you add the studio or alias, [`studio`](#studio) finds it in all those items; nothing is read again.

    ## overlays

    The text on screen in one video, where it is and when: an ad, a watermark or a handle overlaid on it, for a tool that covers it. Unlike [`text`](#text) it reads the file itself, a frame a second, so it takes about a quarter of the video's length (15 s for a minute-long clip) and finds text that shows only for a moment. Needs **Text reading** on.

    ```js
    await ask({ mode: 'overlays', item: 'http://localhost:9999/scenes/123' });
    await ask({ mode: 'overlays', item: { type: 'image', id: 456 }, every: 0.5 });   // a clip, twice a second
    ```

    **Arguments**

    | Argument | Required | Meaning |
    |---|---|---|
    | `item` | yes | One scene, or an image (a clip or a still), as `{type, id}` or a Stash link. |
    | `every` | optional | Seconds between the frames read, 0.25 or more. Default 1, or less for a clip under 20 s, so it is read in at least 20 frames (4 a second at most). A video is read in 600 frames at most, so a long one is read further apart. |

    **Response**

    ```js
    {
      problem,            // null, ocr_off
      duration,           // seconds; null for a still image
      every,              // seconds between the frames read; null for a still image
      frames,             // how many frames were read
      items: [
        {
          text,           // the reading seen most: 'u/GiannaJ'
          box,            // [x1, y1, x2, y2] as shares of the width and height, from the top left
          start, end,     // seconds it is on screen: from half a frame before it was first read to half a frame after the
                          // last, or to the end of the video when the last frame read has it
          seen,           // in how many frames it was read
        },
      ],
    }
    ```

    - A line read again in about the same place, or with the same letters, within 5 frames is the same overlay; its box takes in every place it was read, so a moving banner's box covers its whole path.
    - Lines with no letters or digits (emoji, OCR's guesses at a picture) are left out.
    - A still image gives each line once, with `start` and `end` 0.
    - Without `item`, or with a marker, it's a GraphQL error.

    ## update_text

    Runs *Read text*: the text in new and changed scenes and images, for [`text`](#text) and [`studio`](#studio) ([Text Reading](../features/text-reading.md)). Needs **Text reading** on, not **Visual search**. The first run can take hours, so prefer starting the task.

    ```js
    await ask({ mode: 'update_text' });
    ```

    No arguments.

    **Response**

    ```js
    {
      read,         // items whose text is stored
      new,          // items read by this run
      failed,       // items to try again next run
      unreadable,   // items skipped until they change
    }
    ```

    With **Text reading** off: `{ off: true }`. It fails when the ML server isn't reachable or can't run the OCR model, or when 20 items in a row fail. What it read is kept.

    ## The matching and the index format as a Python library

    The matching behind `studio` and `text` (studio watermarks, account handles, a website's domain) is one module with
    no dependencies, `stashnet/stashnet_text.py`, which a Python project can install on its own:

    ```sh
    pip install "stashnet-lib @ git+https://github.com/evolite/stashnet.git"
    ```

    ```python
    import stashnet_text
    stashnet_text.handles(["Onlyfans.com/", "ann_b"], set(stashnet_text.DEFAULT_HOSTS))
    # [{"host": "onlyfans", "handle": "ann_b"}]
    stashnet_text.home_site("https://www.studio.com/")  # "studio.com"
    ```

    It only matches text you give it; reading text from frames, and the studios and performers to match against, are
    StashNet's. A plugin in JavaScript gets the same answers from `studio` and `text`.

    The same install holds `stashnet_index`, the [index format](index-format.md) as code: `write_zip` makes an index zip,
    `check_zip` makes the checks to run before sharing one, and `unpack_zip` installs one as StashNet does.

=== "Maintenance"

    ## check_ml

    Whether an ML server answers at an address, before it's saved as the ML server address. Works without numpy.

    ```js
    await ask({ mode: 'check_ml', url: 'http://gpu-box:3003' });   // { reachable: true, problem: null }
    ```

    `problem` is `not_a_url` when the address doesn't start with `http://` or `https://`.

    ## backup

    Runs *Back up StashNet*. Prefer starting the task. See [Moving to a new Stash](../features/backup.md).

    ```js
    await ask({ mode: 'backup' });
    ```

    No arguments. Refused while an update runs; try again once it has ended.

    **Response**

    ```js
    {
      backup,   // the file's name, in folder
      folder,   // Stash's backup folder, as Stash sees it
      size,     // bytes
      counts,   // { scene, image, marker, performer }: items in the backup
    }
    ```

    ## backups

    The backups in Stash's backup folder, newest first, and the last restore. Works without numpy.

    ```js
    await ask({ mode: 'backups' });
    ```

    **Response**

    ```js
    {
      folder,
      backups: [{ backup, size, created, version, counts }],  // created: Unix time
      restored,  // the last restore's report (see restore), or null
    }
    ```

    ## restore

    Restores a backup into this Stash: StashNet's data is replaced, re-keyed to this Stash's items. Start it as a task (`runPluginTask` with `args_map: { mode: 'restore', backup }`), as it can take minutes.

    | Argument | Required | Meaning |
    |---|---|---|
    | `backup` | no | a file name from `backups`; the newest when left out |

    A backup from a newer StashNet is refused; update StashNet first.

    **Response**

    ```js
    {
      backup, at,          // the file and when it was restored (Unix time)
      totals, matched,     // { scene, image, marker, performer }: in the backup, and found in this Stash
      pictures_to_read,    // performers whose picture changed, read again by the next update
      enough,              // false when under half of the scenes and images matched: restore again after Scan
    }
    ```
