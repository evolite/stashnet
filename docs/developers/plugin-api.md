# Plugin API

Other plugins call StashNet through Stash's `runPluginOperation`, with nothing to install. This page is **API 1**, in StashNet 0.15.0 and later. StashNet only reads your library.

Try any mode first in the [Playground](../using/playground.md): it shows the answer and the code that made it.

Every mode follows the same rules:

- **`problem`:** `null` when there is an answer, else why there isn't, as a fixed name: see [Problems and errors](plugin-api-troubleshooting.md). A GraphQL error means a bad request or a bug.
- **One shape per mode:** a mode always answers with the same fields, with or without a `problem`.
- **Items:** a library item is `{type, id, at?}`, in arguments and results. An `item` argument also takes a Stash link to a scene or image.
- **`limit`** caps the number of results.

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

`health` returns `api`, raised when a change breaks callers (now `1`), and `capabilities`, the names of what this StashNet can do. Check both before relying on a mode, and otherwise ask your users to update StashNet, as StashGifs does.

```js
const health = await ask({ mode: 'health' });
const usable = health.api === 1 && health.capabilities.includes('duplicates');
```

The names are the modes: `identify`, `search`, `similar`, `for_you`, `duplicates`, `health`, `update_faces` and `update_search`. A name is added when something is added that callers may rely on, and isn't reused.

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
| `limit` | optional | Most suggestions per face, default 3. |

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

- One entry per face on screen, biggest first. With no face on screen (or no `image`), the whole clip's faces are one entry with `box: []`.
- `local: false`: not in Stash yet. `stash_ids`, `name` and `image_url` let you offer to create them.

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
  problem,            // null, or see Troubleshooting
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

With `image`, that picture is compared. Without it, the item itself is (for a scene, the moment `at`, else the whole scene). Results leave out the item, and for a marker or scene everything from the same scene.

**Response**

The same shape as [`search`](#search).

## update_search

Runs the *Update search index* task. Prefer starting the task, since it can take hours. Failed and skipped items: [Visual search](../features/visual-search.md#size).

```js
await ask({ mode: 'update_search' });
```

No arguments.

**Response**

```js
{
  pictures,          // pictures in the index
  new,               // pictures added by this update
  failed,            // items to try again next update
  unreadable,        // items skipped until they change
  marker,            // items of each type in the index
  image,
  scene,
  duplicate_groups,  // groups of duplicate clips, null if they couldn't be prepared
}
```

## duplicates

Finds videos that are in the library more than once: clips (videos Stash lists as images), scenes and markers. Needs the search index. How it decides, and its limits: [Duplicates](../features/duplicate-clips.md).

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
| `of`, `against` | optional | Lists of `image` (clips), `scene` and `marker`. `of` is compared with `against`. Give one and the other matches it. Default clips with clips. |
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

    - A group is copies of one video and shorter cuts of it. `keep` is the best one.
    - `copies` are within 10 % of the length of `keep`. `cuts` are shorter and start `at` seconds into `keep`.
    - `markers` show the same moment. A marker is never kept, a copy or a cut, so a group of only markers has `keep: null`.

=== "One item"

    ```js
    { problem: null,
      copies: [{ type: 'scene', id: '5' }],
      cut_of: [{ type: 'scene', id: '9', at: 23.5 }],   // this item starts 23.5 s into scene 9
      cuts: [],                                          // items that are cuts of this one, with `at`
      markers: [{ type: 'marker', id: '7' }] }
    ```

The first call for new types can take a while; later ones answer in seconds. Items added since the last index update are missing.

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

Built from a random sample of what's rated above 60 or has an O-count, so results change between calls. Liked items are left out. Immich ML isn't needed. How it picks: [Visual search](../features/visual-search.md#for-you).

**Response**

The same shape as [`search`](#search), best first.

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
  api,            // 1
  version,
  capabilities,   // see Capabilities
  ml_url,         // where StashNet looks for Immich ML
  faces: {
    problem,      // why performer suggestions don't work, or null
    performers,   // performers with a learned face
    learned,      // learned faces
    people,       // everyone identify can match, external databases included
    external,     // [{ site, performers }]
    built_at,     // face gallery's last update (Unix time), or null
    auto_update,  // { hours, next_at }, see Auto-update
    task_error,   // why the last face update failed, until one succeeds
  },
  search: {
    problem,      // why visual search doesn't work, or null
    model,
    pictures,     // pictures in the index
    marker,       // items of each type in the index
    image,
    scene,
    built_at,
    task_error,
  },
  checks,         // only with checks: true
}
```

**Checks**
{ #checks }

`checks` says what an update or Stash's **Generate** still has to do, as on [the StashNet page](../using/stashnet-page.md). It reads the whole library and runs both models (minutes the first time), so don't ask on every start.

```json
{"id": "scrubber_sprites", "feature": "search", "status": "warn", "ok": 790, "total": 791, "items": [{"type": "scene", "id": "42"}]}
```

Find a check by `id`, not by order. `feature` is `faces`, `search`, or `null` for a check about both. `status` is `ok`, `warn`, `info` or `unknown` (couldn't be checked). `items` lists up to 50 that don't pass. Markers in it also have `scene` and `name`.

`items` lists what doesn't pass, unless noted.

| id | Passes (`ok` counts) |
|---|---|
| `scrubber_sprites` | Scenes with sprite and `.vtt` files. |
| `marker_screenshots` | Markers with a screenshot file. Items: `{type, id, scene}`. |
| `markers_past_end` | Markers that start before their video ends. Items: `{type, id, scene}`. |
| `scene_covers` | Scenes with a cover. |
| `image_thumbnails` | Still images over 640 px with a thumbnail file. |
| `scan_options` | Saved **Scan** options for covers, sprites and thumbnails that are on. Items: `{type: "option", id}`; all off until Scan options are saved. |
| `ml_models` | The two models Immich ML can run. Items: `{type: "model", id, error}`, `id` being `search` or `faces`. `unknown` when Immich ML isn't reachable. |
| `faces_pending` | Pictures and items the face gallery has read. |
| `faces_failed` | Those the last gallery update could read. Items have `error`. |
| `search_pending` | Items the search index is up to date with. |
| `search_failed` | Items the last index update could read. Items have `error`. |
| `search_unreadable` | Items not set aside as unreadable. Items have `error`; a file gone from disk gives `File is missing: <path>`, also in `search_failed`. |
| `performer_faces` | Performers with a learned face. Items have `name`. |
| `performer_pictures` | Performers with a profile picture. Items have `name`. |
| `scenes_with_performers` | Scenes with a performer. Counts only. |
| `images_with_performers` | Images with a performer. Counts only. |

**Auto-update**

A `health` call can start the [auto-update](../features/face-learning.md#auto-update) when it's due. `faces.auto_update.next_at` is when that is (Unix time).

---

## update_faces

Runs the *Update face gallery* task. Prefer starting the task, since it can take a while.

```js
await ask({ mode: 'update_faces' });
```

No arguments.

**Response**

```js
{
  performers,  // performers with a learned face
  learned,     // learned faces
  new,         // faces newly learned from scenes and images
  failed,      // to be retried next update
}
```

---

## Moving to API 1

For plugins written against StashNet 0.14 or earlier:

| Before | API 1 |
|---|---|
| `mode: 'refresh'` | `mode: 'update_faces'`; its `faces` count is `learned` |
| `mode: 'index'` | `mode: 'update_search'`; its `items` count is `pictures` |
| `identify` with `top_k` | `limit` |
| `health` fields at the top (`problem`, `performers`, `faces`, `features`, `search.items`) | grouped in `faces` and `search`, each with its own `problem` (`faces.learned`, `search.pictures`) |
| `duplicates` without arguments: `groups: [{keep, others}]` | the same groups as with `of`/`against`: `keep`, `copies`, `cuts`, `markers` |
| `{error}` from `duplicates` with `item`, a GraphQL error from an unreadable item | `problem`: `not_video`, `not_indexed`, `unreadable` |
| Dotted capabilities (`similar.image`, `duplicates.item`, `health.checks`, …) | one name per mode; every feature of a mode comes with it |

Check `health.api === 1` before calling.
