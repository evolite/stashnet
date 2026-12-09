<p align="center"><img src="docs/logo.svg" alt="StashNet" width="420"></p>

<p align="center">A <a href="https://stashapp.cc">Stash</a> plugin that tells you who is in a scene, image or frame.<br>It runs on your own GPU; nothing leaves your network.</p>

## What it does

- **Finds every face** in frames from across a video (or a single image) and names the performer, with a score.
- **Knows your library**: it learns from profile pictures and from the scenes and images you've tagged. This is probably the biggest factor in making a robust reccomendation
- **Read-only**

## How it works

<img src="docs/overview.svg" alt="Your library (through learning) and outside sources feed one people database; each image or clip is compared with it to give a suggestion" width="100%">

<img src="docs/learning.svg" alt="How a face is learned: a scene or image with performers added in Stash; large, clear faces in its frames; a face fits the tag when it looks like a tagged performer, clearly more than the others tagged, with no untagged look-alike; then it is learned, up to 16 per performer without near-copies. A new performer starts from faces that agree across 3 or more solo frames" width="100%">

## Why this apparoach

Using Immich ML and buffalo_l allows us to walk on shoulders of giants, simple adoption for users and no maintenance of our own sidecar or tooling.
I have done a lot of testing on a real library and buffalo_l is a good model, then the trick is to get enough faces from scenes per performer in "action". Mirroring, per-face matching, extra posed photos and larger databases didn't help.

<img src="docs/experiments.svg" alt="Analytics: buffalo_l 92.6% right against 77–81% for FaceNet512 and ArcFace; accuracy rises from 81% with 1 face per performer to 89% with 8, then flat; mirroring, per-face matching and posed photos gave no gain, and more people raised wrong guesses" width="100%">


## Add faces

**Drop folder.** Put photos in `<stash config>/stashnet/faces/<Performer name>/`. The next *Rebuild face gallery* runs them through Immich and adds them: a folder named after one of your performers (name or alias) adds to her faces, any other name becomes a new person StashNet can suggest.

**Premade databases.** A ready-made set of faces, for example one someone shared, merged into the people database as long as it was made with the same Immich model. Add its link (a `.zip`) under *Premade databases* in StashNet's settings and each rebuild downloads new versions, or unzip it into `<stash config>/stashnet/external/` yourself.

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
