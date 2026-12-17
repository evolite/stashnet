# System requirements

What StashNet needs, for a library of ~800 scenes, 12,800 images and 2,800 markers. Each feature is optional.

- A 64-bit CPU with 4 or more cores.
- Python 3 for Stash's plugins.
- Stash in a container: an init in that container (`init: true`, `--init` or `RunInit=true`), so finished ffmpeg processes are cleaned up ([Install the plugin](installation.md#2-install-the-plugin)).
- A GPU is optional ([GPU](#gpu)).

| | Performers | Visual search | Both | [Text reading](../features/text-reading.md) |
|---|---|---|---|---|
| **Model** | `buffalo_l`, 0.6 GB | `ViT-B-16-SigLIP-384__webli`, 1.8 GB | 2.4 GB | `PP-OCRv5_mobile`, 21 MB |
| **RAM** | 1–2 GB | 1–2 GB | 2–4 GB | +1 GB |
| **Disk** | 1.5 GB | 2.5 GB | 3.5 GB | +21 MB |
| **GPU memory** | ~1 GB | ~1.1 GB | ~2.1 GB | +3 GB (AMD, ROCm) |

- Totals include Immich ML, its models and StashNet's data.
- The search index grows ~1.7 KB per picture: 80,000 pictures take ~131 MB.
- RAM is the ML server's, with its models loaded. They unload after 5 idle minutes ([Memory when idle](../reference/performance.md#memory-when-idle)).

??? note "Breakdown by part"

    | | Performers | Visual search | Both |
    |---|---|---|---|
    | **RAM, Immich ML** | 0.5–1.5 GB | 1–2 GB | 1.5–3.5 GB |
    | **RAM, StashNet** | ~100 MB | ~200 MB during a search | ~200 MB |
    | **Disk, Immich ML image** | 0.75 GB | 0.75 GB | 0.75 GB |
    | **Disk, models** | 0.6 GB | 1.8 GB | 2.4 GB |
    | **Disk, StashNet data** | ~60 MB | ~1.7 KB per picture | ~60 MB + ~1.7 KB per picture |

## GPU

- Speeds up the first update: minutes instead of hours or a day ([First updates](../reference/performance.md#first-updates)).
- On a NAS or slow CPU, choose Performers **Low** ([Speed or accuracy](../features/performers.md#speed-or-accuracy)).
- No GPU and a big library: [rent one for the first update](rent-a-gpu.md).
- **Linux:** NVIDIA (driver 545 or newer), AMD (ROCm) or Intel (OpenVINO).
- **Windows:** NVIDIA with Immich ML in Docker; AMD and Intel with stashnet-ml (DirectML).
- **Mac:** the Apple GPU and Neural Engine with stashnet-ml; Immich ML in Docker uses the CPU.
- GPU images are big: `release-rocm` is ~23 GB and needs 35 GB free to pull.

More in Immich's [requirements](https://docs.immich.app/install/requirements/#hardware) and [GPU acceleration](https://docs.immich.app/features/ml-hardware-acceleration/) guides. Speed after the first update: [Performance](../reference/performance.md).

## Your Stash library

StashNet reads the sprites, covers, previews and thumbnails Stash has made, not your files ([How each item is read](#how-each-item-is-read)). Make the missing ones with Stash's **Tasks → Generate**, and tick the same options under **Scan** for new files. [The StashNet page](../features/stashnet-page.md) counts what's missing and has a **Generate missing** button.

| Generate | Used for | Without it |
|---|---|---|
| **Scrubber sprites** | Visual search reads each scene from its sprite tiles. | Much slower, and fewer moments found. The most important one. |
| **Scene covers** | Performers reads them as a scene's first frame. | Slower. |
| **Previews** (scenes and clips) | Performers reads its scene frames from them. | The video file is read instead. |
| **Image thumbnails** | Visual search reads each image from its thumbnail. | Slower first update. |
| **Markers** (previews) | Visual search and duplicates read a marker's start from them. | Slower. |
| **Marker screenshots** | A marker's first picture, also used by Performers. | A marker of a scene without a video file can't be read. |

### How each item is read

| Item | Visual search | Performers | Text reading |
|---|---|---|---|
| Scene | Sprite tiles: 81 (High), 27 (Medium) or 9 (Low); 3–12 frames of the file without a sprite | Cover, up to 4 marker screenshots, then frames of its preview (of the file with High): 5 in all | 5 frames of the file (of its preview with Low) |
| Marker | Screenshot, plus a frame every 4 seconds to its end (3–8) | Through its scene | – |
| Clip | A frame every 4 seconds of the file (3–8; at most 3 with Medium, 2 with Low) | 4 frames of its preview (of the file with High) | 5 frames of the file |
| Still image | Thumbnail | Thumbnail (the file with High) | The file (its thumbnail with Low) |

- Any file Stash can play works.
- On a NAS, reading files means reading over the network.
- A slow drive mostly slows the first update.
