# Installation

StashNet has two parts: the Immich machine-learning container, which finds faces and turns them into vectors, and the plugin in Stash, which learns your performers and matches faces against them.

## Prerequisites

- A running Stash.
- Docker or Podman on the same network as Stash.

See [System requirements](requirements.md) for CPU, GPU, memory and disk.

---

## 1. Run Immich ML

Pick the image tag for your hardware:

| Tag | Hardware |
|---|---|
| `release` | CPU |
| `release-cuda` | NVIDIA |
| `release-rocm` | AMD |
| `release-openvino` | Intel |

```sh
docker run -d --name immich-ml --network <stash network> \
  -v immich-ml-cache:/cache ghcr.io/immich-app/immich-machine-learning:release
```

CPU only works fine; a GPU mostly speeds up the first update. See [Performance](../reference/performance.md). GPU images need the device passed in; see Immich's [hardware acceleration guide](https://docs.immich.app/features/ml-hardware-acceleration/). If you already run Immich, you can reuse its machine-learning container.

!!! tip
    The first request downloads the `buffalo_l` model into the cache volume, so it takes a little longer.

---

## 2. Install the plugin

1. In Stash, open **Settings → Plugins → Available Plugins** and add the source `https://surging9143.codeberg.page/index.yml`.
2. Install **StashNet**.
3. If Immich ML isn't reachable at `http://immich-ml:3003`, set **Immich ML address** in the plugin's settings. See [Configuration](configuration.md).

---

## 3. Build the face gallery

Run **Settings → Tasks → StashNet: Update face gallery**. It learns every performer with a profile picture, then the scenes and images they're tagged in. See [Face Learning](../features/face-learning.md).

The first run takes a while on a large library. Later runs only read what's new, so rerun it after adding performers or tagging scenes.

!!! success "Check it works"
    Other plugins call `health`, which returns `problem: null` when everything is ready. See [Troubleshooting](../reference/troubleshooting.md) if it reports a problem.
