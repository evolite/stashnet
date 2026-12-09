<p align="center"><img src="docs/logo.svg" alt="StashNet" width="420"></p>

<p align="center">A <a href="https://stashapp.cc">Stash</a> plugin that tells you who is in a scene, image or frame.<br>It runs on your own GPU; nothing leaves your network.</p>

## What it does

- **Finds every face** in an image or clip and names the performer, with a score.
- **Knows your library**: it learns from profile pictures and from the scenes and images you've tagged.
- **Read-only**: it never changes your performers.

## How it works

<img src="docs/lifecycle.svg" alt="StashNet's lifecycle: it learns faces from your library, merges outside sources into one people database, matches images and clips against it, and learns again from what you add or tag" width="100%">

<details>
<summary>Step by step</summary>

**Learning.** *Rebuild face gallery* collects your performers' faces:

<img src="docs/how-it-learns.svg" alt="How StashNet builds its face gallery" width="100%">

**Matching.** Each request is compared with the gallery:

<img src="docs/how-it-matches.svg" alt="How StashNet recognises a face" width="100%">

</details>

## Add your own sources

StashNet can match against people outside your library too, such as performers from a stash-box site. Put each source in its own folder under `<stash config>/stashnet/external/`; the next request merges it in. A source linked to your performers by Stash ID makes them easier to recognise; everyone else can be suggested as someone you don't have yet.

<details>
<summary>Folder format</summary>

```
external/<source>/
  manifest.json     {"format": 1, "model": "buffalo_l", "dim": 512, "site": "stashdb.org",
                     "endpoint": "https://stashdb.org/graphql", "performers": N, "faces": F, "updated_at": <unix time>}
  centroids.jsonl   one line per performer: {"stash_id", "name", "offset", "count",
                     "disambiguation"?, "image_url"?, "aliases"?}
  vectors.f16       F × dim little-endian float16 face vectors from Immich ML (same model),
                     each performer's faces at rows offset … offset+count-1
```

People are joined across sources by Stash ID, or by name and face. Write the manifest last.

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
