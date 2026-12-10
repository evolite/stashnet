<p align="center"><img src="docs/logo.svg" alt="StashNet" width="420"></p>

<p align="center">A <a href="https://stashapp.cc">Stash</a> backend plugin that answers "who is in this frame?" for other plugins.<br>It runs on your own GPU; nothing leaves your network.</p>

## What it does

StashNet has no UI and never scans your library on its own. It does two things:

- **Builds a face database** of your performers when you run *Rebuild face gallery*. It learns from profile pictures and from the scenes and images you've tagged, which is probably the biggest factor in making robust suggestions.
- **Answers questions from other plugins**: give it a frame and it returns the faces in it, each with the top 3 matching performers and scores. If the caller says which scene or clip the frame came from, it also reads about 7 frames around that moment and averages over them, which is steadier than one frame.
- **Read-only**: it suggests names; adding a performer is up to you or the plugin that asked. [StashGifs](https://github.com/evolite/stashgifs) uses it for its AI performer suggestions.

## How it works

<img src="docs/overview.svg" alt="Your library (through learning) and outside sources feed one people database; each image or clip is compared with it to give a suggestion" width="100%">

<img src="docs/learning.svg" alt="How a face is learned: a scene or image with performers added in Stash; large, clear faces in its frames; a face fits the tag when it looks like a tagged performer, clearly more than the others tagged, with no untagged look-alike; then it is learned, up to 16 per performer without near-copies. A new performer starts from faces that agree across 3 or more solo frames" width="100%">

## Why this apparoach

Using Immich ML and buffalo_l allows us to walk on shoulders of giants, simple adoption for users and no maintenance of our own sidecar or tooling.
I have done a lot of testing on a real library and buffalo_l is a good model, then the trick is to get enough faces from scenes per performer in "action". Mirroring, per-face matching, extra posed photos and larger databases didn't help.

<img src="docs/experiments.svg" alt="Analytics: buffalo_l 92.6% right against 77–81% for FaceNet512 and ArcFace; accuracy rises from 81% with 1 face per performer to 89% with 8, then flat; mirroring, per-face matching and posed photos gave no gain, and more people raised wrong guesses" width="100%">


## Add Other faces / sources

**Drop folder.** Put photos in `<stash config>/stashnet/faces/<Performer name>/`. The next *Rebuild face gallery* runs them through Immich and adds them: a folder named after one of your performers (name or alias) adds to her faces, any other name becomes a new person StashNet can suggest. You could automate collection like that, or;

**Premade databases.** A ready-made set of faces, for example one someone shared or you scraped and generated on your own, merged into the people database as long as it was made with the same Immich model. Add its link (a `.zip`) under *Premade databases* in StashNet's settings and each rebuild downloads new versions, or unzip it into `<stash config>/stashnet/external/` yourself.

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

With an `endpoint` and `stash_id`s (a stash-box site), people link to your performers by Stash ID; otherwise by name and face. Write the manifest last.

</details>

## Install

1. Run the Immich machine-learning container next to Stash ([GitHub](https://github.com/immich-app/immich/pkgs/container/immich-machine-learning) · [Docker Hub](https://hub.docker.com/r/altran1502/immich-machine-learning)). Pick the tag for your hardware: `release-rocm` (AMD), `release-cuda` (NVIDIA), `release-openvino` (Intel) or `release` (CPU).

   ```sh
   docker run -d --name immich-ml --network <stash network> \
     -v immich-ml-cache:/cache ghcr.io/immich-app/immich-machine-learning:release-rocm
   ```
2. In Stash → Settings → Plugins, add the source `https://surging9143.codeberg.page/index.yml` and install **StashNet**.
3. Run *Tasks → StashNet: Rebuild face gallery*. Run it again after adding performers; it only reads what's new.

## Settings

Stash → Settings → Plugins → StashNet:

| Setting | Default |
|---|---|
| Immich ML address | `http://immich-ml:3003` |
| Match threshold (raise to `0.40` for fewer, surer names) | `0.25` |
| Face model | `buffalo_l` |

The `buffalo_l` face model is licensed for non-commercial use.

## Use it from another plugin

Call it through Stash's GraphQL API with `runPluginOperation`, `plugin_id: "stashnet"` and an `args.mode`:

```js
const ask = async args => {
  const res = await fetch('/graphql', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      query: 'mutation($a: Map) { runPluginOperation(plugin_id: "stashnet", args: $a) }',
      variables: { a: args },
    }),
  });
  const json = await res.json();
  if (json.errors) throw new Error(json.errors[0].message);
  return json.data.runPluginOperation;
};

// Is it ready? problem is null, or "ml_unreachable", "gallery_empty" or "needs_numpy".
const { problem } = await ask({ mode: 'health' });

// Who is in this frame?
const { faces } = await ask({
  mode: 'identify',
  image: jpegBase64,                                          // plain base64 JPEG, no "data:" prefix
  item: { type: 'scene', id: '123', start: 0, end: 600, at: 312.5 }, // optional: also read frames around `at`
  exclude_ids: ['45'],                                        // optional: performers already on the item
  top_k: 3,                                                   // optional
});
// faces: [{ box: [x1, y1, x2, y2], matches: [{ id, name, score, local, stash_ids, disambiguation }] }]
```

- `box` is the clearest face, in pixels of the image you sent.
- `local: true` means `id` is one of your performers. `local: false` is someone from a premade database, not in your Stash yet: `id` is `person:<site>:<stash id>`, and `stash_ids` and `image_url` let you offer to create them.
- StashNet never writes to the library; adding the performer (e.g. `sceneUpdate`) is up to your plugin.
- To rebuild the gallery from your plugin, start it as a job: `runPluginTask(plugin_id: "stashnet", task_name: "Rebuild face gallery")`.
- Check it's installed and new enough with Stash's `plugins { id enabled version }` query before calling.

## FAQ

**Why Immich ML?**<br>
It's a ready-made container that runs face detection and recognition on your GPU (AMD, NVIDIA, Intel) or CPU, behind one HTTP call. No CUDA or ONNX setup in Stash, and if you already run Immich you can reuse its container.

**Why not call Immich ML directly from my plugin?**<br>
Immich ML only turns a face into 512 numbers; it doesn't know who anyone is. StashNet is the part that does: it builds and keeps the face database from your performers (checking that a face from a tagged scene really is that performer and not a co-star), merges premade databases and links them by Stash ID, matches with tuned thresholds, and pulls extra frames from the video file on the server, which a plugin running in the browser can't do. Every plugin that asks gets the same answers from one shared database instead of each building its own.

**Why buffalo_l and not a newer model?**<br>
It beat the alternatives in my tests (see the chart above), and Immich runs it out of the box. Battle tested. Newer research models gain about half a point on benchmarks but need their own runtime.

**Why numpy?**<br>
Matching is one matrix multiply: a frame's faces against everyone's average face. numpy does that in milliseconds. It's the only dependency, installed once with pip into StashNet's data folder, so it never touches Stash's own Python.

**Why not a vector database?**<br>
It's too small to need one. A few thousand people at 512 numbers each is about 10 MB, searched in full in a few milliseconds. Stash also starts the plugin fresh for every request, so a database server would be one more thing to run for no gain.

**Why one average face per person?**<br>
Averages are steadier and faster, In my tests, matching every stored face or mirrored faces did no better.

**Why not add every performer from StashDB?**<br>
More people means more look-alikes. Going from 1.1k to 4.6k people already raised wrong guesses from 4.8% to 8.1%. In my tests with other models, 100k+ people made most guesses wrong. People you tag teach it far more than strangers' profile photos.

**Why is someone never suggested?**<br>
They need a face it has learned: a profile picture with a clear face, or a tagged scene or image where their face is at least 90 px tall. Tag them on a few scenes and rebuild.

**Why a wrong name?**<br>
Look-alikes, or someone it doesn't know yet. The top 3 are shown so you can pick; raise the match threshold to `0.40` for fewer, surer names.

**How long does a suggestion take?**<br>
About half a second for 1080p, up to two seconds for 4K. A clip reads 8 frames from the part being played, which is steadier than one frame.

**Does anything leave my network?**<br>
No frames or faces. Frames go only to your Immich container. It only goes online to install numpy on the first run and to download a premade database, if you add one.

**Does it change my library?**<br>
No, it only reads. Adding a suggested performer is done by you in Stash, or by compatible Stash Plugins like https://github.com/evolite/stashgifs.
