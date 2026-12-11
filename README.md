<p align="center"><img src="docs/logo.svg" alt="StashNet" width="420"></p>

<p align="center">A <a href="https://stashapp.cc">Stash</a> backend plugin that answers "who is in this image / video / scene?" for other plugins.<br>Runs on your own GPU or CPU; nothing leaves your network.</p>

<p align="center"><b><a href="https://evolite.github.io/stashnet/">Documentation</a></b></p>

<img src="docs/overview.svg" alt="Your library (through learning) and outside sources feed one people database; each image or clip is compared with it to give a suggestion" width="100%">

## Why use it in your plugin

- **One call, names back.** Send a frame, get the faces in it with the best-matching performers and scores.
- **Builds its face database for you.** It learns your performers from their profile pictures and the scenes you've already tagged; nothing extra to prepare.
- **Better on video.** Pass the scene and it checks several frames, not just one.
- **Finds new people too.** Turn on [external sources](https://evolite.github.io/stashnet/features/external-sources/) (StashDB and FansDB female performers) to get suggestions for people not in your Stash yet.
- **No ML setup.** Works on any GPU or CPU through [Immich ML](https://github.com/immich-app/immich/pkgs/container/immich-machine-learning).
- **Visual search.** Find markers, images and scene moments by describing them ("red dress", "beach at sunset"), or ask for more that look like one you're watching.
- **Duplicate clips.** Tags lesser copies and shorter cuts of clips that are in your library more than once (*Tag duplicate clips*), keeping the longest, best copy.
- **Read-only.** It never changes the library, except that one task, which only adds a tag.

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
4. For visual search, also run *Tasks → StashNet: Update search index*. Rerun after adding scenes, markers or images; only new ones are read.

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

## Visual search

<img src="docs/search.svg" alt="How visual search works. Build: markers, images and scenes (from their scrubber tiles) go through Immich ML's CLIP model, which describes each picture as numbers saved in the search index. Search: words go through the same model, or More like this uses the saved entry of what you're watching; they are compared with every picture and the closest come back first, a scene at its best moment" width="100%">

Find markers, images and scene moments by describing them, or ask for more like the one you're watching. Run *Update search index* first.

```js
await ask({ mode: 'search', text: 'red dress', types: ['marker', 'scene'] });  // types optional
await ask({ mode: 'similar', item: { type: 'scene', id: '123', at: 312 } });   // or a marker / image
// { problem: null | "index_empty" | "ml_unreachable", results: [{ type, id, score, at? }] }, closest first
```

It works best on things you can see: colours, clothing, setting, lighting, pose and camera angle. How it works, sizes and limits: [Visual search](https://evolite.github.io/stashnet/features/visual-search/).

## Duplicate clips

*Tasks → StashNet: Tag duplicate clips* finds clips (videos Stash lists as images) that are in the library more than once, or that are a shorter cut of another clip (its opening turns up early in the longer one). It keeps the longest clip, then the copy with the highest resolution, then bitrate, and tags the others `low quality duplicate`. Nothing is deleted. Look-alike clips from the search index are checked frame by frame, so different clips cut from the same video aren't mistaken for copies. Details: [Duplicate clips](https://evolite.github.io/stashnet/features/duplicate-clips/).

```js
await ask({ mode: 'duplicates' });  // read-only: { groups: [{ keep, others: [ids] }] }
```

## Benchmarking Stats

<img src="docs/experiments.svg" alt="Analytics: buffalo_l 92.6% right against 77–81% for FaceNet512 and ArcFace; accuracy rises from 81% with 1 face per performer to 89% with 8, then flat; mirroring, per-face matching and posed photos gave no gain, and more people raised wrong guesses" width="100%">

StashNet is [MIT licensed](LICENSE). The `buffalo_l` face model it uses through Immich is licensed separately, for non-commercial use only.
