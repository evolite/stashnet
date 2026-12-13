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

Modes: `identify`, `search`, `similar`, `for_you`, `duplicates`, `studio`, `text`, `health`, `check_ml`, `update_faces`, `update_search`, `update_text`, `sources`, `add_index`, `remove_index`.

---

## Combining calls

Every mode names items the same way, `{type, id}`, so one answer can feed the next call, and two answers about the same item can be joined. Two signals that agree, such as a face and a handle on screen, or a watermark and the look, are surer than either alone.

**Suggest everything for a scene:** who's in it and which studio made it, in one go.

```js
const item = { type: 'scene', id: '123' };
const [faces, studio, text] = await Promise.all([      // independent calls, so at once
  ask({ mode: 'identify', item }),
  ask({ mode: 'studio', item }),
  ask({ mode: 'text', item, names: ['performer'] }),   // problem 'ocr_off' with Text reading off
]);

// a performer both seen (their face) and written (their name or handle on screen) is a sure suggestion
const written = new Set((text.items[0]?.found ?? []).map(found => found.id));
const performers = faces.faces.flatMap(face => face.matches)
  .filter(match => match.local)                        // in Stash already
  .map(match => ({ id: match.id, name: match.name, sure: written.has(match.id) }));

const guess = studio.items[0]?.guess;                  // { id, name, how, sure, share } or null
```

Show the suggestions, and once the user confirms, write them with Stash's own GraphQL (`sceneUpdate` with `performer_ids` and `studio_id`): StashNet never changes the library.

More combinations:

| Goal | Calls |
|---|---|
| Fill in a whole studio | [`studio`](#studio) with `which: 'missing'` for the sure guesses; then [`similar`](#similar) on that studio's scenes finds look-alikes without a studio, to offer as well. |
| Keep the clean copy | [`duplicates`](#duplicates) for the groups; [`text`](#text) on each copy, to prefer one without a watermark or captions over StashNet's `keep`. |
| Find more of a performer | [`text`](#text) with `query` set to their account handle lists the clips that show it; [`identify`](#identify) on each confirms the face before adding them. |
| Tag new items | After each update, [`search`](#search) your learned tags over the new items; [`text`](#text) with `query` adds tags for words on screen, such as a site's name. |

- **Check first:** `health` says which modes the user's StashNet has (`capabilities`) and whether text is read (`search.ocr.on`). Leave out what's missing instead of failing.
- **What costs what:** `text`, `studio`, `for_you` and `similar` for an indexed item only read what's stored and answer in seconds. `identify` with an `item` reads frames, and `duplicates` can take a while the first time.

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
| `genders` | optional | Only suggest these genders: `FEMALE`, `MALE`, `TRANSGENDER_FEMALE`, `TRANSGENDER_MALE`, `INTERSEX`, `NON_BINARY` (the same names as Stash and StashDB). People whose gender isn't known are always suggested. Default: the **Suggest genders** setting. StashNet 0.16.0 and later. |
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

Markers, images and scene moments that look like a description ([Visual Search](../features/visual-search.md)). A text that names one of your tags (or an alias) that StashNet has learned finds what that tag's items look like ([Your tags](../features/visual-search.md#your-tags)).

```js
await ask({ mode: 'search', text: 'red dress', types: ['marker', 'image', 'scene'], limit: 500 });
```

**Arguments**

| Argument | Required | Meaning |
|---|---|---|
| `text` | required | The description. |
| `types` | optional | Any of `marker`, `image` and `scene`. Default all. |
| `limit` | optional | Most results to return, default 500. |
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

The same shape as [`search`](#search), without `tag`.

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
  learned_tags,      // tags learned for search, null if they couldn't be (search keeps the ones before)
}
```

Before StashNet 0.19.0 it also read the text, and returned `text_read`. Text is now read by [`update_text`](#update_text).

## update_text

Runs *Read text*: the text in new and changed scenes and images, for [`text`](#text) and [`studio`](#studio) ([Text Reading](../features/text-reading.md)). Needs **Text reading** on, not **Visual search**. The first run can take hours, so prefer starting the task. StashNet 0.19.0 and later.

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

With **Text reading** off: `{ off: true }`. It fails when the ML server isn't reachable or can't run the OCR model, or when 20 items in a row fail; what it read is kept.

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

## studio

Which studio made a scene or image, from the text read in it and from the studios of the items that look most like it ([Studios](../features/text-reading.md#studios)). With **Text reading** off, or for an item whose text isn't read yet, the look alone guesses. With **Visual search** off, the watermarks alone guess (StashNet 0.19.0 and later). StashNet 0.17.0 and later.

```js
await ask({ mode: 'studio', item: 'http://localhost:9999/scenes/123' });   // one scene or image
await ask({ mode: 'studio' });                                              // items without a studio that StashNet can guess
await ask({ mode: 'studio', which: 'differs', types: ['image'] });          // a watermark names another studio than the stored one
```

**Arguments**

| Argument | Required | Meaning |
|---|---|---|
| `item` | optional | One scene or image, as `{type, id}` or a Stash link. `which` and `types` are ignored. |
| `which` | optional | `missing` (default): items without a studio, or with a host as their studio, that have a guess. `differs`: items whose watermark names another studio than the stored one (or its parent or a child), a host as studio included; none without text. `all`: every item in the search index. |
| `types` | optional | Any of `scene` and `image`. Default both. |
| `hosts` | optional | Names or studio IDs to treat as hosts instead of the default: fan sites, clip and video sites, and social networks such as Instagram, Reddit, Twitter and TikTok (`DEFAULT_HOSTS` in `text.py`). |
| `limit` | optional | Most items to return. Default all. |

**Response**

```js
{
  problem,            // null, needs_numpy, index_empty; with item: not_indexed. With Visual search off (0.19.0
                      // and later): ocr_off, nothing_read; with item: not_read, too_long (0.19.0 and later)
  read,               // items whose text is stored (all types), 0 with Text reading off
  items: [            // sure guesses first, then watermarks before looks, then by share
    {
      type, id,
      studio,         // the stored one: { id, name, host } or null; host: true when it's a host, like a clip site
      guess,          // { id, name, how: 'watermark' | 'look', sure, share } or null
      watermark,      // [{ id, name, key }]: every studio whose name, alias or website is in the text, likeliest first
      look,           // { id, name, share } or null: the studio most common among the 25 most alike items
      handles,        // [{ host, handle, performer: { id, name } | null }]: the word after a host or '@'
      text,           // what was read
    },
  ],
}
```

- A watermark is sure. Without one, the look is sure when its `share` is over 0.5; below that, decide yourself how low a share you trust.
- `share` is the look's even when the watermark is the guess, so you see when the two agree. Hosts never are the look but count in its share.
- A marker as `item`, or an unknown value in `types` or `which`, is a GraphQL error.

## text

The text read in scenes and images, the ones whose text contains some words, and the studios and performers it names ([Text Reading](../features/text-reading.md)). It only reads what *Read text* stored, so it answers in about a second for a whole library. Needs **Text reading** on. StashNet 0.17.0 and later.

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
| `limit` | optional | Most items to return. Default all. |

With none of `item`, `query` and `names`, every item read is returned.

**Response**

```js
{
  problem,            // null, needs_numpy, ocr_off, nothing_read; with item: not_read, too_long (0.19.0 and later)
  read,               // items whose text is stored
  items: [
    {
      type, id,
      text,           // what was read, as OCR returned it
      found,          // with names: [{ kind: 'studio' | 'performer', id, name, key }], likeliest first per kind
      handles,        // [{ host, handle, performer: { id, name } | null }]: the word after a host or '@'
    },
  ],
}
```

- A name counts when its name, alias or website (studios) or account handle (performers: the end of a link on their page) is in the text, at least 5 letters or digits long. A host's name never counts.
- `key` is what was matched, lowercased without spaces or punctuation.
- A marker as `item`, an empty `query`, or an unknown value in `names` or `types` is a GraphQL error.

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
| `checks` | optional | `true` adds [`checks`](#checks) to the response; a list of check ids, only the checks made with those (faster: Tools → StashNet asks for each column's at once; StashNet 0.18.0 and later). |

**Response**

```js
{
  api,            // 1
  version,
  capabilities,   // see Capabilities
  ml_url,         // where StashNet looks for the ML server
  features: {     // what's turned on under Features on Tools → StashNet; null: not chosen yet, so nothing is read (0.18.0 and later)
    faces,        // 'off', 'databases' (face indexes only), 'one', 'previews' or 'all'
    search,       // 'quick', 'fewer', 'all' or false
    text,         // 'previews', 'files' or false; independent of search from 0.19.0 (before, false while search was)
  },
  workers, cpus,  // items read at once during updates, and the CPU cores Stash can use (0.18.0 and later)
  match_threshold, suggest_genders,  // as set; suggest_genders [] is everyone (0.18.0 and later)
  faces: {
    problem,      // why performer suggestions don't work, or null
    performers,   // performers with a learned face
    learned,      // learned faces
    people,       // everyone identify can match, face indexes included
    external,     // [{ site, name, performers, source, version, updated_at }]: source is 'stashnet' (StashDB/FansDB),
                  // 'catalog' ('index' before 0.19.0), 'link' or 'folder'; version is the catalog's, updated_at the index's (Unix time)
    built_at,     // face gallery's last update (Unix time), or null
    learning,     // the same as features.faces (0.18.0 and later)
    auto_update,  // { on, next_at }, see Auto-update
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
    learned_tags, // tags learned for search
    ocr: {        // reading text for studio (StashNet 0.17.0 and later)
      on,         // the Text reading feature
      read,       // items whose text is read
      problem,    // null, or ocr_model (with checks: true)
      task_error, // why the last Read text (update_text) failed, until one succeeds (0.19.0 and later)
    },
    task_error,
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

Find a check by `id`. `feature` is `faces`, `search`, `text` or `null` (every feature); `text_pending` and `text_failed` are `text` from StashNet 0.19.0, `search` before. `status` is `ok`, `warn`, `info` or `unknown`. `faces_pending`, `search_pending` and `text_pending` are `info` at most: new items wait for the next update, which is normal between updates. `items` lists up to 50 that don't pass.

| id | Passes (`ok` counts) |
|---|---|
| `scrubber_sprites` | Scenes with sprite and `.vtt` files. |
| `marker_screenshots` | Markers with a screenshot file. Items: `{type, id, scene}`. |
| `markers_past_end` | Markers that start before their video ends. Items: `{type, id, scene}`. |
| `scene_covers` | Scenes with a cover. |
| `scene_previews` | Scenes with a preview video, looked up in Stash's generated folder. StashNet 0.18.0 and later, as are `clip_previews` and `library`. |
| `clip_previews` | Clips (videos shown as images) with a preview video. |
| `image_thumbnails` | Still images over 640 px with a thumbnail file. |
| `scan_options` | Saved **Scan** options for covers, sprites and thumbnails that are on. Items: `{type: "option", id}`; all off until Scan options are saved. |
| `ml_models` | The models of the features that are on that the ML server can run. Items: `{type: "model", id, error}`, `id` being `search`, `faces` or `ocr`. `unknown` when the ML server isn't reachable. |
| `library` | `info`. Its `counts`: `{performers, scenes, images, markers}`, for how long each feature's first update takes. |
| `faces_pending` | Pictures and items the face gallery has read. |
| `faces_failed` | Those the last gallery update could read. Items have `error`. |
| `search_pending` | Items the search index is up to date with. |
| `search_failed` | Items the last index update could read. Items have `error`. |
| `search_unreadable` | Items not set aside as unreadable. Items have `error`; a file gone from disk gives `File is missing: <path>`, also in `search_failed`. |
| `text_pending` | Scenes and images whose text is read; the others wait for the next *Read text*. `info` at most. Only with **Text reading** on. |
| `text_failed` | Those whose text could be read. Items have `error`. Only with **Text reading** on. |
| `performer_faces` | Performers with a learned face. Items have `name`. |
| `performer_pictures` | Performers with a profile picture. Items have `name`. |
| `scenes_with_performers` | Scenes with a performer. Counts only. |
| `images_with_performers` | Images with a performer. Counts only. |

**Auto-update**

With [auto-update](../features/face-learning.md#auto-update) on (`faces.auto_update.on`), any edit in Stash runs **Update face gallery**, **Update search index** and **Read text** (after the search index has ended; StashNet 0.19.0 and later), each once it has been run by hand. With no edits, `health` runs them at `faces.auto_update.next_at`, a day after the last. `faces.auto_update` covers both. Earlier versions ran it every N hours: `{hours, next_at}`.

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

## check_ml

Whether an ML server answers at an address, before it's saved as the ML server address. Works without numpy. StashNet 0.18.0 and later.

```js
await ask({ mode: 'check_ml', url: 'http://gpu-box:3003' });   // { reachable: true, problem: null }
```

`problem` is `not_a_url` when the address doesn't start with `http://` or `https://`.

---

## add_index

Adds an [external source](../features/performer-identification.md#external-sources), an index from a [catalog](index-format.md#catalog), or by link a [premade index](index-format.md) or a catalog. An index is downloaded now. StashNet 0.19.0 and later; 0.16.0 to 0.18 called it `add_database`, with `index` for `catalog`.

```js
await ask({ mode: 'add_index', source: 'stashdb.org' });
await ask({ mode: 'add_index', source: 'my-site', catalog: 'https://example.com/index.json' });
await ask({ mode: 'add_index', url: 'https://example.com/my-site.zip' });
await ask({ mode: 'add_index', url: 'https://example.com/index.json' });
```

| Argument | Required | Meaning |
|---|---|---|
| `source` | `source` or `url` | A `site` from [`sources`](#sources). |
| `catalog` | with a catalog's `source` | Its `catalog` from [`sources`](#sources). |
| `url` | `source` or `url` | Web address (http or https) of an index `.zip` or a catalog. Local paths are not accepted. |

**Response:** `{ problem, site, performers, catalog }`. For a catalog link, `catalog` is `{ url, name, indexes }` and nothing is downloaded yet; otherwise it's `null`. `problem` is `index_unreachable`, `not_an_index`, `wrong_model`, `index_damaged`, `site_taken`, `catalog_unreachable`, `not_connected` or `sources_unreachable`; nothing is added then.

---

## sources

The face indexes that can be added: the external sources, and those of each catalog added. StashNet 0.16.0 and later; `catalogs` and `catalog` from 0.19.0 (before, `indexes` and `index`).

```js
await ask({ mode: 'sources' });
```

No arguments.

**Response**

```js
{
  problem,      // null, or sources_unreachable (the catalogs' indexes are still listed)
  catalogs: [{ url, name, problem }],  // problem: null, or catalog_unreachable
  sources: [{
    site,       // 'stashdb.org', or the index's ID in its catalog
    host,       // the stash-box site to set up under Metadata Providers: 'stashdb.org' for 'stashdb.org-male' (external sources only)
    name,       // 'StashDB (female)'
    performers,
    bytes,      // download size
    genders,    // ['FEMALE']
    added,      // already added
    connected,  // the site is set up under Metadata Providers, which adding needs; always true from a catalog
    catalog,    // the catalog it's from, or null for an external source
    version,    // from the catalog, or null
    updated_at, // Unix time, or null
  }],
}
```

---

## remove_index

Removes a face index and its files. StashNet 0.19.0 and later; 0.16.0 to 0.18 called it `remove_database`, with `index` for `catalog`. Ask the user to confirm first.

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
- `source: 'stashnet'` (StashDB, FansDB): it's removed with its files, and can be added again.
- `source: 'folder'`: `problem: 'not_removable'`; StashNet leaves it alone.

**Response:** `{ problem }`.

