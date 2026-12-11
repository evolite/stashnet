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

- `problem` is `null`, `gallery_empty` (run *Update face gallery*) or `ml_unreachable`.
- One entry per face on screen, biggest first. Without an `image`, or with no face in it, the faces of the whole clip are pooled into one entry with `box: []`.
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

With `image` (plain base64 JPEG, like `identify`), that picture is compared: use it for what's on screen right now. Without it, the item's saved entry is used, or, for an item not in the index yet, its screenshot, thumbnail or the scene's frame at `at`. For a scene, `at` picks the moment; without it the scene as a whole is used. The item itself, and for a marker or scene everything from the same scene, is left out of the results. Takes `types` and `limit` too, and returns the same shape as `search`.

## index

Updates the search index, as the *Update search index* task does, then reads what [`duplicates`](#duplicates) needs from new and changed clips. Only new and changed items are read, and only one update runs at a time. An item that fails is tried again next update, unless its file can't be read as it is (a broken or missing video, not a picture): that one is skipped until it changes or StashNet is updated, and listed with the reason in `<stash config>/stashnet/search/failed.json`. Prefer starting the task, since an update can take hours.

```js
await ask({ mode: 'index' });
```

Returns `{items, new, failed, unreadable, marker, image, scene, duplicate_groups}`. `health` reports the index as `search: {model, items, built_at, marker, image, scene}`.

## duplicates

Videos that are in the library more than once: clips (videos Stash lists as images), scenes and markers. What to do with the copies (tag, hide, delete) is up to your plugin.

Without arguments it compares clips with clips:

```js
await ask({ mode: 'duplicates' });
// { groups: [{ keep: '12', others: ['34', '56'] }] }
```

A group is copies of one clip, or a clip and shorter cuts of it. `keep` is the longest clip, then the best copy: highest resolution, then bitrate, file size and length.

**Other types.** `of` and `against` say what to compare: `image` (clips), `scene` and `marker`. Only pairs with one side in `of` and the other in `against` are compared, so nothing else is read. Give one and the other is the same list.

```js
await ask({ mode: 'duplicates', of: ['image'], against: ['image', 'scene', 'marker'] });
// { groups: [{ keep: { type: 'scene', id: '5' },
//              copies: [{ type: 'image', id: '34' }],
//              cuts: [{ type: 'image', id: '56', at: 12.5 }],
//              markers: [{ type: 'marker', id: '7' }] }] }
```

- `keep` is chosen as above; between a scene and a clip that are otherwise equal, the scene.
- `copies` are within 10 % of the length of `keep`. `cuts` are shorter and start `at` seconds into `keep`.
- `markers` show the same moment. A marker is never kept, a copy or a cut: it's part of its scene. A group of only markers has `keep: null`.
- A marker is never compared with its own scene or with other markers of that scene.

**One item.** `item` (`{type, id}` or a Stash link) answers how other items relate to that one. `against` defaults to the item's own type.

```js
await ask({ mode: 'duplicates', item: { type: 'image', id: '12' }, against: ['scene', 'marker'] });
// { copies: [{ type: 'scene', id: '5' }],
//   cut_of: [{ type: 'scene', id: '9', at: 23.5 }],   // this item starts 23.5 s into scene 9
//   cuts: [],                                          // items that are cuts of this one, with `at`
//   markers: [{ type: 'marker', id: '7' }] }
```

It answers `{error: 'not in the search index'}` for an item added since the last index update, and `{error: 'not a video: ...'}` for a still image or a scene without a file.

Needs the search index. *Update search index* reads what this mode needs, for clips against clips and for each `of`/`against` a caller has asked for before, so a call only compares what's saved and answers in seconds. The first call for new types reads what it needs itself, and takes longer. Items added since the last index update aren't in the result yet. A cut is found only when it starts within the first 10 seconds of the longer item, so a short scene cut from the middle of a long one isn't found yet. How it decides: [Duplicates](../features/duplicate-clips.md).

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

Returns `{problem, ml_url, performers, faces, built_at, external: [{site, performers}], people, version, capabilities, search, auto_update: {hours, next_at}}`. When **Auto-update every N hours** is on and the last update is that old, `health` also starts one; `next_at` is when the next is due (Unix time). `problem` is `null` when faces work, otherwise the first broken link:

| problem | Meaning |
|---|---|
| `ml_unreachable` | Immich ML isn't reachable at `ml_url`. |
| `gallery_empty` | No faces learned yet; run *Update face gallery*. |
| `needs_numpy` | numpy couldn't be installed for the plugin. |

### Capabilities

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

A name is added whenever a mode, argument or result field is added that callers may rely on. Names are never reused, and one is only removed with its mode.

---

## refresh

`{mode: 'refresh'}` updates the face gallery, like the task, and returns `{performers, faces, new, failed}`. Prefer starting the task, since an update can take a while.
