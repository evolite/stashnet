# System requirements

Estimates for a library of ~800 scenes, 12,800 images and 2,800 markers. Performers and visual search are separate features. Use either or both.

Stash needs Python 3 for plugins. The CPU must be 64-bit with 4 or more cores.

| | Performers | Visual search | Both | [Text reading](../features/text-reading.md) (optional) |
|---|---|---|---|---|
| **Model** | `buffalo_l`, 0.6 GB | `ViT-B-16-SigLIP-384__webli`, 1.8 GB | 2.4 GB | `PP-OCRv5_mobile`, 21 MB |
| **RAM** | 1–2 GB | 1–2 GB | 2–4 GB | +1 GB |
| **Disk** | 1.5 GB | 2.5 GB | 3.5 GB | +21 MB |
| **GPU memory** (optional) | ~1 GB | ~1.1 GB | ~2.1 GB | +3 GB (AMD, ROCm) |

Visual search disk grows with the library: ~1.7 KB per picture, so 80,000 pictures take ~131 MB. Totals include Immich ML, its models and StashNet's data.

RAM is used by the ML server on the CPU, with its models loaded. An AMD GPU (ROCm) needs more, as the chart below shows. After 5 idle minutes the ML server unloads its models; see [Memory when idle](../reference/performance.md#memory-when-idle).

**Memory when idle, AMD GPU**

![The ML server's memory over time with the default 5-minute timeout, Immich ML on an AMD GPU: 2.4 GB at start with the performer models loaded; about 6 GB after a search loads the search model, the first search waiting about 5 to 8 seconds; 0.7 GB after 5 idle minutes with both unloaded; back to 2.4 GB when a performer suggestion loads the performer models, waiting about 1 to 2 seconds.](../idle-memory.svg)

??? note "Breakdown by part"

    | | Performers | Visual search | Both |
    |---|---|---|---|
    | **RAM, Immich ML** | 0.5–1.5 GB | 1–2 GB | 1.5–3.5 GB |
    | **RAM, StashNet** | ~100 MB | ~200 MB during a search | ~200 MB |
    | **Disk, Immich ML image** | 0.75 GB | 0.75 GB | 0.75 GB |
    | **Disk, models** | 0.6 GB | 1.8 GB | 2.4 GB |
    | **Disk, StashNet data** | ~60 MB | ~1.7 KB per picture | ~60 MB + ~1.7 KB per picture |

## GPU

A GPU is optional. It mainly speeds up visual search.

- With a GPU, the first update takes minutes for most libraries.
- On a CPU, a large library can take a day or more.
- For performers on a NAS or slow CPU, choose **One scene per performer**. It's much faster, with nearly the same accuracy ([Speed or accuracy](../features/performers.md#speed-or-accuracy)).

**First update, performer gallery**

![Performer gallery, how long the first update takes: 1,000 performers take 1.8 h on 4 CPU cores, 1.1 h on 8 CPU cores, 10 min on GPU.](../first-update-performers.svg)

**First update, search index**

![Search index, how long the first update takes: 100,000 pictures take 14.6 h on 4 CPU cores, 9.3 h on 8 CPU cores, 19 min on GPU.](../first-update-search.svg)

- **Linux:** NVIDIA (driver 545 or newer), AMD (ROCm) or Intel (OpenVINO).
- **Windows:** NVIDIA with Immich ML in Docker; AMD and Intel with [stashnet-ml](installation.md) (DirectML). See [Installation (Windows)](installation.md).
- **Mac:** Apple silicon GPU and Neural Engine with [stashnet-ml](installation.md); Immich ML in Docker uses the CPU. See [Installation (Mac)](installation.md).

GPU images are much bigger. `release-rocm` is ~23 GB and needs 35 GB free to pull.

## Speed

Search RAM stays at ~200 MB however many pictures the index holds. A search takes ~1 second per million pictures on 4 cores, and runs faster when free RAM can cache the index. Later updates only read what's new. See [Performance](../reference/performance.md).

Immich's own docs: [requirements](https://docs.immich.app/install/requirements/#hardware) and [GPU acceleration](https://docs.immich.app/features/ml-hardware-acceleration/).

## Your Stash library

StashNet doesn't make sprites, covers, previews or thumbnails. It reads the ones Stash has made. Where it reads your files instead, see [How each item is read](#how-each-item-is-read). On a NAS, that means reading over the network.

To make the missing ones, use Stash's **Tasks → Generate** (it skips existing ones). Tick the same options under **Scan** so new files get them:

| Generate | Used for | Without it |
|---|---|---|
| **Scrubber sprites** | Visual search reads each scene from its sprite tiles. | Much slower, and fewer moments found. The most important one. |
| **Scene covers** | Performers reads them as a scene's first frame. | Slower. |
| **Previews** (scenes and clips) | Performers reads its scene frames from them, instead of the video files. | The video file is read instead. |
| **Image thumbnails** | Visual search reads each image from its thumbnail. | Slower first update. |
| **Markers** (previews) | Visual search and duplicates read a marker's start from them. | Slower. |
| **Marker screenshots** | A marker's first picture, also used by Performers. | A marker of a scene without a video file can't be read. |

[Tools → StashNet](../features/stashnet-page.md) shows how many are missing. Its **Generate missing** button runs the same Stash task for them. It appears under **Settings → Tasks**.

### How each item is read

| Item | Visual search | Performers | Text reading |
|---|---|---|---|
| Scene | Sprite tiles: 81, 27 (Fewer frames) or 9 (Quick); 3–12 frames of the file without a sprite | Cover, up to 4 marker screenshots, then frames of its preview (of the file with All, full size): 5 in all | 5 frames of the file (of its preview with Previews) |
| Marker | Screenshot, plus a frame every 4 seconds to its end (3–8) | Through its scene | – |
| Clip | A frame every 4 seconds of the file (3–8; at most 3 with Fewer frames, 2 with Quick) | 4 frames of its preview (of the file with All, full size) | 5 frames of the file |
| Still image | Thumbnail | Thumbnail (the file with All, full size) | The file (its thumbnail with Previews) |

Any file Stash can play works. A slow drive mostly slows the first update.
