# Plugin API

Other plugins use StashNet through Stash's `runPluginOperation`. There's nothing to install on their side: each mode is one GraphQL call. StashNet never changes the library; what to do with its answers is up to the calling plugin.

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

---

## Capabilities

`capabilities` lists what this StashNet can do, by name. Check for a name before using what it stands for, and when it's missing, tell your users to update StashNet instead of failing quietly. Treat a missing list as empty.

```js
const health = await ask({ mode: 'health' });
const can = name => (health.capabilities ?? []).includes(name);
if (!can('similar.image')) showHint('Update StashNet to search from the frame on screen');
```

| Name | Means |
|---|---|
| `identify`, `search`, `similar`, `index`, `duplicates`, `refresh` | The mode of that name. |
| `similar.image` | `similar` takes `image`, the frame on screen. |
| `for_you` | The `for_you` mode, with `types`, `limit` and `seed`. |
| `duplicates.against` | `duplicates` takes `of` and `against` and compares scenes and markers. |
| `duplicates.item` | `duplicates` takes `item`. |
| `health.checks` | `health` takes `checks` and returns them. |
| `health.features` | `health` returns `features`. |
| `health.task_errors` | `health` returns `task_errors`. |

A name is added whenever a mode, argument or result field is added that callers may rely on. Names are never reused, and one is only removed with its mode.

---

## identify

Suggests who the faces in an image, frame or scene are. Send `image`, `item` or both.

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
| `top_k` | optional | Suggestions per face, default 3. |

**Response**

```json
{
  "problem": null,
  "frames": 8,
  "faces": [
    {
      "box": [x1, y1, x2, y2],
      "matches": [
        { "id": "12", "name": "Ann", "score": 0.61, "local": true, "stash_ids": [...], "disambiguation": "" },
        { "id": "person:stashdb.org:<id>", "name": "Bea", "score": 0.42, "local": false,
          "stash_ids": [{ "endpoint": "https://stashdb.org/graphql", "stash_id": "<id>" }],
          "image_url": "https://...", "disambiguation": "" }
      ]
    }
  ]
}
```

- One entry per face on screen, biggest first. Without an `image`, or with no face in it, the faces of the whole clip are pooled into one entry with `box: []`.
- `local: false` means the person isn't in Stash yet. Use `stash_ids`, `name` and `image_url` to offer creating them.

**Problems**

| `problem` | Meaning |
|---|---|
| `gallery_empty` | Nobody to match against. Run *Update face gallery*. |
| `ml_unreachable` | Immich ML isn't reachable. |
| `faces_model` | Immich ML can't run the face model. |

---

## search

Finds markers, images and scene moments that look like a description. Needs the search index ([Visual Search](../features/visual-search.md)).

```js
await ask({ mode: 'search', text: 'red dress', types: ['marker', 'image', 'scene'], limit: 500 });
```

**Arguments**

| Argument | Required | Meaning |
|---|---|---|
| `text` | required | The description. |
| `types` | optional | Any of `marker`, `image` and `scene`. Default all. |
| `limit` | optional | Most results to return, default 500. |

**Response**

```js
{
  problem,            // null when it worked, see Problems
  results: [          // closest first, each item once
    {
      type,           // "marker", "image" or "scene"
      id,
      score,
      at,             // only for a scene, marker or clip: the second of its best-matching frame
    },                //   (in the scene's time for a marker, the clip's for a clip)
  ],
}
```

**Problems**

| `problem` | Meaning |
|---|---|
| `index_empty` | Nothing is indexed yet. Run *Update search index*. |
| `ml_unreachable` | Immich ML isn't reachable. |
| `search_model` | Immich ML can't run the search model. |

## similar

"More like this": the same as `search`, starting from an item instead of words.

```js
await ask({ mode: 'similar', item: { type: 'scene', id: '123', at: 312 } });   // or type 'marker' / 'image'
await ask({ mode: 'similar', item: { type: 'marker', id: '45' }, image: jpegBase64 });  // the frame on screen
```

**Arguments**

| Argument | Required | Meaning |
|---|---|---|
| `item` | required | <code>{type: marker&#124;image&#124;scene, id, at?}</code>, or a Stash link to a scene or image. |
| `image` | optional | The frame on screen, plain base64 JPEG. |
| `types` | optional | As in `search`. |
| `limit` | optional | As in `search`. |

With `image`, that picture is compared: use it for what's on screen right now. Without it, the item's saved entry is used, or, for an item not in the index yet, its screenshot, thumbnail or the scene's frame at `at`. For a scene, `at` picks the moment; without it the scene as a whole is used. The item itself, and for a marker or scene everything from the same scene, is left out of the results.

**Response**

The same shape as [`search`](#search).

**Problems**

| `problem` | Meaning |
|---|---|
| `index_empty` | Nothing is indexed yet. Run *Update search index*. |
| `ml_unreachable` | Immich ML isn't reachable. |
| `search_model` | Immich ML can't run the search model. |

## index

Updates the search index, as the *Update search index* task does, then reads what [`duplicates`](#duplicates) needs from new and changed clips. Only new and changed items are read, and only one update runs at a time. An item that fails is tried again next update, unless its file can't be read as it is (a broken or missing video, not a picture): that one is skipped until it changes or StashNet is updated, and listed with the reason in `<stash config>/stashnet/search/failed.json`. Prefer starting the task, since an update can take hours.

```js
await ask({ mode: 'index' });
```

No arguments.

**Response**

```js
{
  items,             // pictures in the index
  new,               // pictures added by this update
  failed,            // items to try again next update
  unreadable,        // items skipped until they change
  marker,            // items of each type in the index
  image,
  scene,
  duplicate_groups,  // groups of duplicate clips, null if they couldn't be prepared
}
```

`health` reports the index as `search: {model, items, built_at, marker, image, scene}`.

**Problems**

The call fails when Immich ML isn't reachable.

## duplicates

Videos that are in the library more than once: clips (videos Stash lists as images), scenes and markers. What to do with the copies (tag, hide, delete) is up to your plugin.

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
| `of`, `against` | optional | What to compare: `image` (clips), `scene` and `marker`. Only pairs with one side in `of` and the other in `against` are compared, so nothing else is read. Give one and the other is the same list. With neither, clips are compared with clips. |
| `item` | optional | `{type, id}` or a Stash link: how other items relate to this one. `against` defaults to the item's own type, and `of` is ignored. |

**Response**

=== "Clips"

    ```js
    { groups: [{ keep: '12', others: ['34', '56'] }] }
    ```

    A group is copies of one clip, or a clip and shorter cuts of it. `keep` is the longest clip, then the best copy: highest resolution, then bitrate, file size and length.

=== "Other types"

    ```js
    { groups: [{ keep: { type: 'scene', id: '5' },
                 copies: [{ type: 'image', id: '34' }],
                 cuts: [{ type: 'image', id: '56', at: 12.5 }],
                 markers: [{ type: 'marker', id: '7' }] }] }
    ```

    - `keep` is chosen as above; between a scene and a clip that are otherwise equal, the scene.
    - `copies` are within 10 % of the length of `keep`. `cuts` are shorter and start `at` seconds into `keep`.
    - `markers` show the same moment. A marker is never kept, a copy or a cut: it's part of its scene. A group of only markers has `keep: null`.
    - A marker is never compared with its own scene or with other markers of that scene.

=== "One item"

    ```js
    { copies: [{ type: 'scene', id: '5' }],
      cut_of: [{ type: 'scene', id: '9', at: 23.5 }],   // this item starts 23.5 s into scene 9
      cuts: [],                                          // items that are cuts of this one, with `at`
      markers: [{ type: 'marker', id: '7' }] }
    ```

**Problems**

There's no `problem` field. A call with `item` can answer with `error` instead:

| `error` | Meaning |
|---|---|
| `not in the search index` | The item was added since the last index update. |
| `not a video: ...` | A still image, or a scene without a file. |

**Matching**

Needs the search index. *Update search index* reads what this mode needs, for clips against clips and for each `of`/`against` a caller has asked for before, so a call only compares what's saved and answers in seconds. The first call for new types reads what it needs itself, and takes longer. Items added since the last index update aren't in the result yet. A cut is found only when it starts within the first 10 seconds of the longer item, so a short scene cut from the middle of a long one isn't found yet. How it decides: [Duplicates](../features/duplicate-clips.md).

## for_you

Markers, images and scene moments that look like what the user likes. Read-only.

```js
await ask({ mode: 'for_you' });
await ask({ mode: 'for_you', types: ['marker', 'image'], limit: 200, seed: 42 });
```

**Arguments**

| Argument | Required | Meaning |
|---|---|---|
| `types` | optional | As in `search`. |
| `limit` | optional | As in `search`. |
| `seed` | optional | An integer. The same one gives the same order again. |

Each call takes a random sample of up to 100 of the scenes and images rated above 60 or with an O-count, a better liked one more often. Every picture in the index scores its similarity to the closest one in that sample, so the order changes from call to call. The liked items themselves, and the markers of liked scenes, are left out. Immich ML isn't needed. How it picks: [Visual search](../features/visual-search.md#for-you).

**Response**

The same shape as [`search`](#search), best first.

**Problems**

| `problem` | Meaning |
|---|---|
| `index_empty` | Nothing is indexed yet. Run *Update search index*. |
| `nothing_liked` | No rated or O-counted scene or image is in the search index yet. |

---

## health

Says what's working, what's broken and what's left to do.

```js
await ask({ mode: 'health' });
await ask({ mode: 'health', checks: true });  // slower, see Checks
```

**Arguments**

| Argument | Required | Meaning |
|---|---|---|
| `checks` | optional | `true` adds [`checks`](#checks) to the response. |

**Response**

```js
{
  problem,       // the same as features.faces
  features: {    // what's broken for each feature, null when it works
    faces,
    search,
  },
  capabilities,  // what this StashNet can do, see Capabilities
  checks,        // only with checks: true

  performers,    // performers with a learned face
  faces,         // learned faces
  people,        // everyone identify can match, external databases included
  external,      // [{ site, performers }]
  built_at,      // face gallery's last update (Unix time), or null
  search,        // the search index: { model, items, built_at, marker, image, scene }

  version,
  ml_url,        // where StashNet looks for Immich ML
  auto_update,   // { hours, next_at }, see Auto-update
  task_errors,   // { refresh?, index? }: why that task's last run failed, until a run succeeds
}
```

**Problems**

The values of `features.faces` and `features.search`. `problem` is only about faces, so check `features.search` before offering visual search. `features` needs the `health.features` capability.

| Value | In | Meaning |
|---|---|---|
| `needs_numpy` | `faces`, `search` | numpy couldn't be installed for the plugin. The result then has no `search`, `auto_update` or `checks`; its counts are 0, `built_at` is `null` and `external` is empty. |
| `ml_unreachable` | `faces`, `search` | Immich ML isn't reachable at `ml_url`. `for_you`, `duplicates` and `similar` for an item already in the index still work. |
| `faces_model` | `faces` | Immich ML can't run the face model. |
| `search_model` | `search` | Immich ML can't run the search model. |
| `gallery_empty` | `faces` | Nobody to match against: no faces learned and no external database. Run *Update face gallery*. |
| `index_empty` | `search` | Nothing is indexed yet. Run *Update search index*. |

Only the checks try the models, so `faces_model` and `search_model` show up in `health` with `checks: true`. `identify`, `search` and `similar` also answer them as their `problem` when the model fails during the call.

**Checks**
{ #checks }

`{mode: 'health', checks: true}` adds `checks`, which says what an update or Stash's **Generate** still has to do. It reads the whole library, so ask for it when someone is looking, not on every start. It also asks Immich ML to run both models, so the first call after they're new waits for them to download, which can take minutes. StashNet's own page in Stash is built on it: see [the StashNet page](../reference/troubleshooting.md#the-stashnet-page).

```json
{"id": "scrubber_sprites", "status": "warn", "ok": 790, "total": 791, "items": [{"type": "scene", "id": "42"}]}
```

Find a check by its `id`; don't rely on the order. `status` is `ok`, `warn` (something to fix, or no performers yet), `info` (worth knowing, not a fault) or `unknown` (the check couldn't be made). `items` lists up to 50 of the things that don't pass; `ok` and `total` count them all. A marker in `items` also has its `scene` and `name` (its title, else its primary tag, and `""` with neither).

**Stash files**

| id | `ok` counts | `items` lists |
|---|---|---|
| `scrubber_sprites` | Scenes whose sprite and `.vtt` files exist. | Scenes without them. |
| `marker_screenshots` | Markers whose screenshot file exists. | `{type, id, scene}` of those without. |
| `markers_past_end` | Markers that start before their video ends. | `{type, id, scene}` of those that don't. |
| `scene_covers` | Scenes with a cover. | Scenes without. |
| `image_thumbnails` | Still images over 640 px whose thumbnail file exists. | Images without. |
| `scan_options` | Stash's saved **Scan** options for covers, sprites and thumbnails that are on. | `{type: "option", id}` of those off. All off until Scan options are saved. |

The sprite, screenshot and thumbnail checks look for the files in Stash's generated folder, because Stash answers the URL of a missing screenshot with a placeholder.

**Immich ML**

| id | `ok` counts | `items` lists |
|---|---|---|
| `ml_models` | The two models Immich ML can run. | `{type: "model", id}` of those that fail (`search` or `faces`), with `error`. `unknown` when Immich ML isn't reachable. |

**Face gallery**

| id | `ok` counts | `items` lists |
|---|---|---|
| `faces_pending` | Pictures and items the face gallery has read. | Those *Update face gallery* would read: performers with a new picture, scenes and images. |
| `faces_failed` | Those the last update could read. | Those it couldn't, with `error`. |

**Search index**

| id | `ok` counts | `items` lists |
|---|---|---|
| `search_pending` | Items the search index is up to date with. | Those *Update search index* would read. |
| `search_failed` | Items the last index update could read. | Those it couldn't, with `error`. |
| `search_unreadable` | Items not set aside as unreadable. | Those that are, with `error`. In this and `search_failed`, a file gone from disk gives `File is missing: <path>`. |

**Library**

| id | `ok` counts | `items` lists |
|---|---|---|
| `performer_faces` | Performers with a learned face. | Performers without, with `name`. |
| `performer_pictures` | Performers with a profile picture. | Performers without, with `name`. |
| `scenes_with_performers` | Scenes with at least one performer. | None, counts only. |
| `images_with_performers` | Images with at least one performer. | None, counts only. |

**Auto-update**

A `health` call can start an update: when **Auto-update every N hours** is on the last update is that old and `features.faces` would be `null` without the model checks. `auto_update.next_at` is when the next one is due (Unix time).

---

## refresh

Updates the face gallery, like the task. Prefer starting the task, since an update can take a while.

```js
await ask({ mode: 'refresh' });
```

No arguments.

**Response**

```js
{
  performers,  // performers with a learned face
  faces,       // learned faces
  new,         // faces newly learned from scenes and images
  failed,      // to be retried next update
}
```

**Problems**

The call fails when Immich ML isn't reachable.
