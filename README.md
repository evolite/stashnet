<p align="center"><img src="docs/logo.svg" alt="StashNet" width="420"></p>

<p align="center">A <a href="https://stashapp.cc">Stash</a> backend plugin that answers "who is in this image / video / scene?" for other plugins.<br>Runs on your own GPU or CPU; nothing leaves your network.</p>

<p align="center"><b><a href="https://evolite.github.io/stashnet/">Documentation</a></b></p>

<img src="docs/overview.svg" alt="Your library (through learning) and outside sources feed one people database; each image or clip is compared with it to give a suggestion" width="100%">

## Why use it in your plugin

- **One call, names back.** Send a frame, get the faces in it with the best-matching performers and scores.
- **No database to build.** It handles the task of learning performers from profile pictures and tagged scenes in your own stash.
- **Better on video.** Pass the scene and it checks several frames, not just one.
- **Finds new people too.** Import Premade databases and suggest people not in Stash
- **No ML setup.** Works on any GPU or CPU through [Immich ML](https://github.com/immich-app/immich/pkgs/container/immich-machine-learning).
- **Search by look.** Find markers, images and scene moments by describing them ("red dress", "beach at sunset"), or ask for more that look like one you're watching.
- **Read-only.** It never changes the library.

<img src="docs/learning.svg" alt="How a face is learned: a scene or image with performers added in Stash; large, clear faces in its frames; a face fits the tag when it looks like a tagged performer, clearly more than the others tagged, with no untagged look-alike; then it is learned, up to 16 per performer without near-copies. A new performer starts from faces that agree across 3 or more solo frames" width="100%">


Used by [StashGifs](https://github.com/evolite/stashgifs) for its AI performer suggestions.

## Install

1. Run Immich ML next to Stash. Tags: `release` (CPU), `release-cuda`, `release-rocm`, `release-openvino` ([GPU setup](https://docs.immich.app/features/ml-hardware-acceleration/)).
   ```sh
   docker run -d --name immich-ml --network <stash network> \
     -v immich-ml-cache:/cache ghcr.io/immich-app/immich-machine-learning:release
   ```
2. Add the plugin source `https://surging9143.codeberg.page/index.yml` in Stash and install **StashNet**.
3. Run *Tasks → StashNet: Update face gallery*. Rerun after adding performers.
4. For search by look, also run *Tasks → StashNet: Update search index*. Rerun after adding scenes, markers or images; only new ones are read.

Settings are in Stash → Settings → Plugins → StashNet; the defaults work with the command above.

## Use it from another plugin

```js
const ask = args => fetch('/graphql', {
  method: 'POST',
  headers: { 'Content-Type': 'application/json' },
  body: JSON.stringify({
    query: 'mutation($a: Map) { runPluginOperation(plugin_id: "stashnet", args: $a) }',
    variables: { a: args },
  }),
}).then(r => r.json()).then(j => j.data.runPluginOperation);

await ask({ mode: 'health' });   // { problem: null | "ml_unreachable" | "gallery_empty" | "needs_numpy", ... }

// Simplest: just the scene or image, as an object or a Stash link
await ask({ mode: 'identify', item: 'http://localhost:9999/scenes/123?t=312' });

// Or send the frame on screen too; it counts double
await ask({
  mode: 'identify',
  image: jpegBase64,                          // plain base64, no "data:" prefix
  item: { type: 'scene', id: '123', at: 312 }, // optional: also read frames around `at`
  exclude_ids: ['45'],                        // optional: performers already on the item
});
// { faces: [{ box, matches: [{ id, name, score, local, stash_ids }] }] }
```

`box` is only filled when you send an image. `local: false` means the person isn't in Stash yet; use `stash_ids` to offer creating them.

## Search by look

<img src="docs/search.svg" alt="Update search index: each marker's screenshot, each image's thumbnail and the 81 sprite tiles of each scene go through Immich ML's CLIP image encoder, which turns every picture into 768 numbers saved in the search index. Searching: words go through CLIP's text encoder into the same 768 numbers, or a post uses its own saved numbers; they are compared with every saved picture and the closest come first, a scene once at its best moment" width="100%">

*Update search index* turns every marker screenshot, image thumbnail and scene sprite tile (81 per scene, the scrubber's own thumbnails) into 768 numbers that describe what the picture shows, using the CLIP model `ViT-B-16-SigLIP-384__webli` in Immich ML. Words go through the same model's text side, so "red dress" lands near pictures of red dresses. No tags are used.

```js
await ask({ mode: 'search', text: 'red dress', types: ['marker', 'scene'] });  // types optional
await ask({ mode: 'similar', item: { type: 'scene', id: '123', at: 312 } });   // or marker / image
// { problem: null | "index_empty" | "ml_unreachable",
//   results: [{ type, id, score, at? }] }   closest first; `at` = the scene's best moment in seconds
```

It's best at things you can see: colours, clothing, setting, lighting, pose and camera angle. A library of ~24,000 markers and images plus ~800 scenes makes about 80,000 pictures, a 131 MB index, and a search takes about a second.

## Add more faces

- **Drop folder:** photos in `<stash config>/stashnet/faces/<Performer name>/`, added on the next update.
- **External sources:** turn on *Fetch external sources: StashDB (female)* or *FansDB (female)* in the plugin settings to add that site's female performer database (StashDB about 25 MB, growing to about 110 MB; FansDB about 11 MB) while Stash is connected to that site under Metadata Providers, updated weekly and fetched again only when changed. Turning one off removes it. It holds face vectors, not images, for personal, non-commercial use. To have a performer removed, [open an issue](https://github.com/evolite/stashnet/issues) with her StashDB or FansDB id.
- **Premade databases:** `.zip` links in the plugin settings, made with the same face model.

<details>
<summary>Database format</summary>

```
external/<name>/
  manifest.json     {"format": 1, "model": "buffalo_l", "dim": 512, "site": "<name>",
                     "performers": N, "faces": F, "updated_at": <unix time>,
                     "endpoint": "https://stashdb.org/graphql"?}
  centroids.jsonl   one line per performer: {"name", "offset", "count",
                     "stash_id"? or "id"?, "disambiguation"?, "image_url"?, "aliases"?}
  vectors.f16       F × dim little-endian float16 face vectors from Immich ML (same model),
                     each performer's faces at rows offset … offset+count-1
```

Write the manifest last.

</details>

## Benchmarking Stats

<img src="docs/experiments.svg" alt="Analytics: buffalo_l 92.6% right against 77–81% for FaceNet512 and ArcFace; accuracy rises from 81% with 1 face per performer to 89% with 8, then flat; mirroring, per-face matching and posed photos gave no gain, and more people raised wrong guesses" width="100%">

StashNet is [MIT licensed](LICENSE). The `buffalo_l` face model it uses through Immich is licensed separately, for non-commercial use only.
