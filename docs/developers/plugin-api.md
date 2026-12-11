# Plugin API

Other plugins use StashNet through Stash's `runPluginOperation`. There's nothing to install on their side: one GraphQL call returns the faces and suggested performers.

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

| Argument | | |
|---|---|---|
| `image` | optional | The frame on screen, base64 JPEG. Counts double. |
| `item` | optional | `{type: scene\|image, id, start?, end?, at?}` or a Stash link. `at` (seconds) reads the 12 seconds around it; `start`/`end` limit the range. |
| `exclude_ids` | optional | Your performer IDs to leave out. |
| `top_k` | optional | Suggestions per face, default 3. |

**Result:**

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

- One entry per face on screen, biggest first. `box` is `[]` without an `image`.
- `local: false` means the person isn't in Stash yet. Use `stash_ids`, `name` and `image_url` to offer creating them.

---

## search

Finds markers, images and scene moments that look like a description. Needs the search index ([Visual Search](../features/visual-search.md)).

```js
await ask({ mode: 'search', text: 'red dress', types: ['marker', 'image', 'scene'], limit: 500 });
```

`types` and `limit` are optional (all types, 500). Returns `{problem, results: [{type, id, score, at?}]}`, closest first. A scene appears once, with `at`: the second of its best-matching moment. `problem` is `null`, `index_empty` (run *Update search index*) or `ml_unreachable`.

## similar

The same, starting from an item instead of words: "more like this".

```js
await ask({ mode: 'similar', item: { type: 'scene', id: '123', at: 312 } });   // or type 'marker' / 'image'
await ask({ mode: 'similar', item: { type: 'marker', id: '45' }, image: jpegBase64 });  // the frame on screen
```

With `image` (plain base64 JPEG, like `identify`), that picture is compared: use it for what's on screen right now. Without it, the item's saved entry is used. For a scene, `at` picks the moment; without it the scene as a whole is used. `image` needs the `similar.image` capability: older versions ignore it and use the saved entry. The item itself, and for a marker or scene everything from the same scene, is left out of the results. Takes `types` and `limit` too, and returns the same shape as `search`.

## index

Updates the search index, as the *Update search index* task does. Only new and changed items are read.

```js
await ask({ mode: 'index' });
```

`health` reports the index as `search: {model, items, built_at, marker, image, scene}`.

## duplicates

Clips (videos Stash lists as images) that are in the library more than once. Read-only; the *Tag duplicate clips* task (`mode: 'tag_duplicates'`) tags the `others`.

```js
await ask({ mode: 'duplicates' });
// { groups: [{ keep: '12', others: ['34', '56'] }] }
```

A group is copies of one clip, or a clip and shorter cuts of it (their opening turns up early in the longer clip). `keep` is the longest clip, then the best copy: highest resolution, then bitrate, file size and length. Needs the search index; the first run reads 4 frames and the first 10 seconds of every look-alike clip, later runs only new or changed ones. How it decides: [Duplicate clips](../features/duplicate-clips.md).

## for_you

Words to search for, picked from what the user likes. Read-only.

```js
await ask({ mode: 'for_you' });                 // limit defaults to 20
await ask({ mode: 'for_you', limit: 8, seed: 42 });
// { problem: null | "index_empty" | "ml_unreachable" | "nothing_liked", terms: [{ term, score }] }, best first
```

Each call takes a random pick of up to 100 of the scenes and images rated above 60 or with an O-count, a better liked one more often. So the words differ a little from call to call, while staying close to what the user likes. Pass the same `seed` (an integer) to get the same pick again. A word scores how close it is to that pick minus how close it is to the whole library. The words are about 160 built-in visual words plus the user's tags used by 5 or more scenes or markers, as plain words. `nothing_liked` means no rated or O-counted scene or image is in the search index yet. The first call reads each word through Immich ML (at most 400 per call), so it can take a while; later calls use the saved words. How it picks: [Visual search](../features/visual-search.md#for-you).

---

## health

```js
await ask({ mode: 'health' });
```

Returns `{problem, ml_url, performers, faces, built_at, external: [{site, performers}], people, version, capabilities, search, auto_update: {hours, next_at}}`. When **Auto-update every N hours** is on and the last update is that old, `health` also starts one; `next_at` is when the next is due (Unix time). `problem` is `null` when everything works, otherwise the first broken link:

| problem | Meaning |
|---|---|
| `ml_unreachable` | Immich ML isn't reachable at `ml_url`. |
| `gallery_empty` | No faces learned yet; run *Update face gallery*. |
| `needs_numpy` | numpy couldn't be installed for the plugin. |

### Capabilities

`capabilities` lists what this StashNet can do, by name. Check for a name before using what it stands for, and when it's missing, tell your users to update StashNet instead of failing quietly:

```js
const health = await ask({ mode: 'health' });
const can = name => (health.capabilities ?? []).includes(name);
if (!can('similar.image')) showHint('Update StashNet to search from the frame on screen');
```

| Name | Means | Since |
|---|---|---|
| `identify`, `search`, `similar`, `index`, `duplicates`, `tag_duplicates`, `refresh` | The mode of that name. | before 0.9.0 |
| `similar.image` | `similar` takes `image`, the frame on screen. | 0.9.0 |
| `for_you` | The `for_you` mode, with `limit` and `seed`. | 0.10.0 |

Versions before 0.9.0 don't send `capabilities`: treat a missing list as none of the names above that are newer than the version you need anyway. A name is added whenever a mode, argument or result field is added that callers may rely on. Names are never reused, and one is only removed in a new major version.

---

## refresh

`{mode: 'refresh'}` updates the face gallery, like the task. Prefer starting the task, since an update can take a while.
