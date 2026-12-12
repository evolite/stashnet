# Plugin API

**API 1**, StashNet 0.15.0 and later. Other plugins call StashNet through Stash's `runPluginOperation`. Try any mode in the [Playground](../tools/playground.md) first: it shows the answer and the code.

- **`problem`:** `null`, or why there's no answer ([Problems and errors](plugin-api-troubleshooting.md)). A GraphQL error means a bad request or a bug.
- **One shape per mode,** with or without a `problem`.
- **Items** are `{type, id, at?}`. An `item` argument also takes a Stash link.
- **`limit`** caps the results.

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

`health` returns `api` (raised on breaking changes, now `1`) and `capabilities`, one name per mode. Check both, and otherwise ask users to update StashNet.

```js
const health = await ask({ mode: 'health' });
const usable = health.api === 1 && health.capabilities.includes('duplicates');
```

Modes: `identify`, `search`, `similar`, `for_you`, `duplicates`, `health`, `update_faces`, `update_search`, `sources`, `add_database`, `remove_database`.

---

## identify

Who the faces in a frame, image or scene are. Send `image`, `item` or both.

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
| `genders` | optional | Only suggest these genders: `FEMALE`, `MALE`, `TRANSGENDER_FEMALE`, `TRANSGENDER_MALE`, `INTERSEX`, `NON_BINARY` (the same names as Stash and StashDB). People whose gender isn't known are always suggested. Default: the **Suggest genders** setting. StashNet 0.16.0 and later; older versions suggest everyone. |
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

- One entry per face on screen, biggest first. Without one, the whole clip is one entry with `box: []`.
- `local: false`: not in Stash yet; `stash_ids`, `name` and `image_url` let you create them.
- An unknown gender in `genders` is a GraphQL error.

---

## search

Markers, images and scene moments that look like a description ([Visual Search](../features/visual-search.md)).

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
| `types` | optional | As in `search`. |
| `limit` | optional | As in `search`. |

Compares `image` when given, else the item (a scene at `at`, or whole). Leaves out the item and the rest of its scene.

**Response**

The same shape as [`search`](#search).

## update_search

Runs *Update search index*. It can take hours, so prefer starting the task.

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

Videos in the library more than once: clips (videos Stash lists as images), scenes and markers ([Duplicates](../features/duplicate-clips.md)).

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

    - `keep` is the best copy. `copies` are within 10 % of its length; `cuts` are shorter and start `at` seconds into it.
    - `markers` show the same moment. A group of only markers has `keep: null`.

=== "One item"

    ```js
    { problem: null,
      copies: [{ type: 'scene', id: '5' }],
      cut_of: [{ type: 'scene', id: '9', at: 23.5 }],   // this item starts 23.5 s into scene 9
      cuts: [],                                          // items that are cuts of this one, with `at`
      markers: [{ type: 'marker', id: '7' }] }
    ```

The first call for new types takes a while; later ones answer in seconds.

## for_you

Markers, images and scene moments that look like what the user likes.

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

A new sample of liked items each call, so results change ([For You](../features/for-you.md)).

**Response**

The same shape as [`search`](#search), best first.

---

## health

What works, what's broken and what's left to do.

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
    external,     // [{ site, name, performers, source, version, updated_at }]: source is 'stashnet' (StashDB/FansDB),
                  // 'index', 'link' or 'folder'; version is the index's, updated_at the database's (Unix time)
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
  mcp: {          // AI apps (MCP), StashNet 0.16.0 and later
    on,           // the "Allow AI apps (MCP)" setting
    command,      // the command that runs mcp.py, as a list: docker exec in a container
    docker,       // Stash runs in a container
    container,    // its name, a guess ("stash" when the hostname is the container ID), or null
    connected,    // [{ client, version, at }]: the AI apps mcp.py answered, newest first (Unix time)
  },
  checks,         // only with checks: true
}
```

**Checks**
{ #checks }

What updates and Stash's **Generate** still have to do, as in [Tools → StashNet](../tools/stashnet.md). Slow (it reads the whole library), so don't ask on every start.

```json
{"id": "scrubber_sprites", "feature": "search", "status": "warn", "ok": 790, "total": 791, "items": [{"type": "scene", "id": "42"}]}
```

Find a check by `id`. `feature` is `faces`, `search` or `null` (both). `status` is `ok`, `warn`, `info` or `unknown`. `items` lists up to 50 that don't pass.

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

`health` starts the [auto-update](../features/face-learning.md#auto-update) when it's due, at `faces.auto_update.next_at`: **Update face gallery**, then **Update search index** once an index has been built (StashNet 0.15.1 and later). `faces.auto_update` covers both.

---

## update_faces

Runs *Update face gallery*. Prefer starting the task.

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

## add_database

Adds an [external source](../features/performer-identification.md#external-sources), a database from an [index](database-format.md#index), or by link a [premade database](database-format.md) or an index. A database is downloaded now. StashNet 0.16.0 and later.

```js
await ask({ mode: 'add_database', source: 'stashdb.org' });
await ask({ mode: 'add_database', source: 'my-site', index: 'https://example.com/index.json' });
await ask({ mode: 'add_database', url: 'https://example.com/my-db.zip' });
await ask({ mode: 'add_database', url: 'https://example.com/index.json' });
```

| Argument | Required | Meaning |
|---|---|---|
| `source` | `source` or `url` | A `site` from [`sources`](#sources). |
| `index` | with an index's `source` | Its `index` from [`sources`](#sources). |
| `url` | `source` or `url` | Web address (http or https) of a database `.zip` or an index. Local paths are not accepted. |

**Response:** `{ problem, site, performers, index }`. For an index link, `index` is `{ url, name, databases }` and nothing is downloaded yet; otherwise it's `null`. `problem` is `database_unreachable`, `not_a_database`, `wrong_model`, `database_damaged`, `site_taken`, `index_unreachable`, `not_connected` or `sources_unreachable`; nothing is added then.

---

## sources

The databases that can be added: the external sources, and those of each index added. StashNet 0.16.0 and later.

```js
await ask({ mode: 'sources' });
```

No arguments.

**Response**

```js
{
  problem,      // null, or sources_unreachable (the indexes' databases are still listed)
  indexes: [{ url, name, problem }],  // problem: null, or index_unreachable
  sources: [{
    site,       // 'stashdb.org', or the database's ID in its index
    name,       // 'StashDB (female)'
    performers,
    bytes,      // download size
    genders,    // ['FEMALE']
    added,      // already added
    connected,  // the site is set up under Metadata Providers, which adding needs; always true from an index
    index,      // the index it's from, or null for an external source
    version,    // from the index, or null
    updated_at, // Unix time, or null
  }],
}
```

---

## remove_database

Removes a database and its files. StashNet 0.16.0 and later. Ask the user to confirm first.

```js
await ask({ mode: 'remove_database', site: 'my-db' });
await ask({ mode: 'remove_database', index: 'https://example.com/index.json' });
```

| Argument | Required | Meaning |
|---|---|---|
| `site` | `site` or `index` | A `site` from `health`'s `faces.external`. |
| `index` | `site` or `index` | An index's `url` from [`sources`](#sources): it's removed with every database added from it. |

- `source: 'link'`: the link and its files are removed.
- `source: 'index'`: the database is turned off and its files are removed; the index stays.
- `source: 'stashnet'` (StashDB, FansDB): it's turned off and its files are removed.
- `source: 'folder'`: `problem: 'not_removable'`; StashNet leaves it alone.

**Response:** `{ problem }`.

---

## Moving to API 1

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
