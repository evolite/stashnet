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

`types` and `limit` are optional (all types, 500). Returns `{problem, results: [{type, id, score, at?}]}`, closest first. Each item appears once; a scene, marker or clip with `at`, the second of its best-matching frame (in the scene's time for a marker, the clip's for a clip). `problem` is `null`, `index_empty` (run *Update search index*) or `ml_unreachable`.

## similar

The same, starting from an item instead of words: "more like this".

```js
await ask({ mode: 'similar', item: { type: 'scene', id: '123', at: 312 } });   // or type 'marker' / 'image'
await ask({ mode: 'similar', item: { type: 'marker', id: '45' }, image: jpegBase64 });  // the frame on screen
```

With `image` (plain base64 JPEG, like `identify`), that picture is compared: use it for what's on screen right now. Without it, the item's saved entry is used. For a scene, `at` picks the moment; without it the scene as a whole is used. `image` needs the `similar.image` capability: older versions ignore it and use the saved entry. The item itself, and for a marker or scene everything from the same scene, is left out of the results. Takes `types` and `limit` too, and returns the same shape as `search`.

## index

Updates the search index, as the *Update search index* task does, then reads what [`duplicates`](#duplicates) needs from new and changed clips. Only new and changed items are read. An item that fails is tried again next update, unless its file can't be read as it is (a broken or missing video, not a picture): that one is skipped until it changes or StashNet is updated, and listed with the reason in `<stash config>/stashnet/search/failed.json`.

```js
await ask({ mode: 'index' });
```

`health` reports the index as `search: {model, items, built_at, marker, image, scene}`.

## duplicates

Clips (videos Stash lists as images) that are in the library more than once. StashNet doesn't act on them; what to do with the `others` (tag, hide, delete) is up to your plugin.

```js
await ask({ mode: 'duplicates' });
// { groups: [{ keep: '12', others: ['34', '56'] }] }
```

A group is copies of one clip, or a clip and shorter cuts of it (their opening turns up early in the longer clip). `keep` is the longest clip, then the best copy: highest resolution, then bitrate, file size and length. Needs the search index. *Update search index* also reads what this mode needs from new and changed clips (the first 10 seconds of every look-alike clip, and 2 seconds at two points further in for pairs that open alike), so the call itself only compares what's saved and answers in about 10 seconds. Clips added since the last index update aren't in the result yet. Only a call made before the first index update with StashNet 0.11.1 or later reads clips itself, which takes about a quarter of an hour for 4,000 look-alike clips. How it decides: [Duplicate clips](../features/duplicate-clips.md).

## for_you

Markers, images and scene moments that look like what the user likes. Read-only.

```js
await ask({ mode: 'for_you' });
await ask({ mode: 'for_you', types: ['marker', 'image'], limit: 200, seed: 42 });
// { problem: null | "index_empty" | "nothing_liked", results: [{ type, id, score, at? }] }, best first, like search
```

Each call takes a random sample of up to 100 of the scenes and images rated above 60 or with an O-count, a better liked one more often. Every picture in the index scores its similarity to the closest one in that sample, so the order changes from call to call; pass the same `seed` (an integer) to get the same order again. The liked items themselves, and the markers of liked scenes, are left out. `nothing_liked` means no rated or O-counted scene or image is in the search index yet. Immich ML isn't needed. How it picks: [Visual search](../features/visual-search.md#for-you).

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
| `identify`, `search`, `similar`, `index`, `duplicates`, `refresh` | The mode of that name. | before 0.9.0 |
| `tag_duplicates` | The *Tag duplicate clips* task. Removed in 0.10.0: tag from your own plugin with `duplicates`. | before 0.9.0, until 0.10.0 |
| `similar.image` | `similar` takes `image`, the frame on screen. | 0.9.0 |
| `for_you` | The `for_you` mode, with `types`, `limit` and `seed`. | 0.10.0 |

Versions before 0.9.0 don't send `capabilities`: treat a missing list as none of the names above that are newer than the version you need anyway. A name is added whenever a mode, argument or result field is added that callers may rely on. Names are never reused, and one is only removed with its mode.

---

## refresh

`{mode: 'refresh'}` updates the face gallery, like the task. Prefer starting the task, since an update can take a while.
