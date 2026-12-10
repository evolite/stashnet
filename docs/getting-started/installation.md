# Installation

StashNet has two parts: the Immich machine-learning container, which finds faces and turns them into vectors, and the plugin in Stash, which learns your performers and matches faces against them.

## Prerequisites

- A running Stash.
- Docker or Podman on the same network as Stash.

### System requirements

Best guesses from a library of about 800 scenes, 12,800 images and 2,800 markers. Visual search is optional: without it, only the face column applies.

| | Faces (performer suggestions) | Plus visual search | Notes |
|---|---|---|---|
| **CPU** | 64-bit, 4+ cores | Same | x86-64 from about 2012 on (Immich ML needs x86-64-v2) or ARM64. Slow NAS CPUs work at about half speed. |
| **GPU** | Optional | Optional, recommended | NVIDIA (compute capability 5.2+, driver 545+), AMD (ROCm) or Intel (OpenVINO). Mostly speeds up the first update. |
| **GPU memory** | ~1 GB | ~2.1 GB | With both models loaded (measured on AMD, `release-rocm`). |
| **RAM, Immich ML** | 0.5–1.5 GB | +1–2 GB | The CLIP model is 1.8 GB on disk. |
| **RAM, StashNet** | ~100 MB | ~250 MB during a search | A search loads the whole index for about a second. |
| **Disk, Immich ML image** | 0.75 GB (`release`) | Same | GPU images are larger: `release-rocm` is about 23 GB and needs 35 GB free to pull. |
| **Disk, models** | 0.6 GB (`buffalo_l`) | +1.8 GB (CLIP) | Downloaded into the cache volume on first use. |
| **Disk, StashNet data** | ~60 MB, +45–120 MB with external sources | +~1.7 KB per picture | The search index stores each marker, image and scene moment; 80,000 pictures take 131 MB. |
| **First update** | Minutes (GPU) to hours (CPU) | ~16 min on a GPU for 80,000 pictures | Later updates only read what's new. See [Performance](../reference/performance.md). |

Immich's own pages cover the container in more detail: [requirements](https://docs.immich.app/install/requirements/#hardware) (their RAM figures are for all of Immich, not just the machine-learning container) and [GPU acceleration](https://docs.immich.app/features/ml-hardware-acceleration/) (drivers and setup per GPU).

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
