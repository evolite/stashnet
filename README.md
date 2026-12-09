<p align="center"><img src="docs/logo.svg" alt="StashNet" width="420"></p>

<p align="center">A <a href="https://stashapp.cc">Stash</a> plugin that tells you who is in a scene, image or frame.<br>It runs on your own GPU; nothing leaves your network.</p>

<p align="center"><img src="docs/how-it-works.svg" alt="How StashNet recognises a face" width="100%"></p>

## What it does

<img src="docs/result.svg" alt="Two faces found: one performer from your Stash, one from StashDB" width="620">

- **Finds every face** in an image or clip and names the performer, with a score.
- **Knows your library**: it learns from profile pictures and from the scenes and images you've tagged.
- **Knows StashDB and FansDB** too, so it can name performers you don't have yet, with their Stash IDs.
- **Read-only**: it never changes your performers.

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
