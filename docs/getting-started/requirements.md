# System requirements

Estimates from a library of ~800 scenes, 12,800 images and 2,800 markers. Faces and visual search are separate features, and you can use either or both.

Stash needs Python 3 available to plugins. The CPU must be 64-bit with 4 or more cores.

| | Faces | Visual search | Both |
|---|---|---|---|
| **RAM** | 1–2 GB | 1–2 GB | 2–4 GB |
| **Disk** | 1.5 GB | 2.5 GB | 3.5 GB |
| **GPU memory** (optional) | ~1 GB | ~1.1 GB | ~2.1 GB |

![Model download size by feature, GB from 0 to 2: faces, buffalo_l, 0.6 GB; visual search, ViT-B-16-SigLIP-384__webli, 1.8 GB; text reading, PP-OCRv5_mobile, 21 MB.](../requirements-models.svg)

Visual search grows with your library: ~1.7 KB of disk per picture, so 80,000 pictures take ~131 MB. The totals include Immich ML, its models and StashNet's data.

Text reading (OCR) is optional and adds a third model of about 21 MB of files. On an AMD GPU (ROCm) its model takes about 5.6 GB of GPU memory while loaded, and unloads with the idle timeout. See [Text reading](../features/text-reading.md).

RAM is for the ML server running on the CPU, with its models loaded. With an AMD GPU (ROCm), Immich ML needs more, as measured below. After 5 idle minutes it unloads the models and drops back down; see [Memory when idle](../reference/performance.md#memory-when-idle).

**Memory when idle, AMD GPU**

![The ML server's memory over time with the default 5-minute timeout, Immich ML on an AMD GPU, measured: 2.4 GB at start with the face models loaded; about 6 GB after a search loads the search model, the first search waiting about 5 to 8 seconds; 0.7 GB after 5 idle minutes with both unloaded; back to 2.4 GB when a face suggestion loads the face models, waiting about 1 to 2 seconds.](../idle-memory.svg)

??? note "Breakdown by part"

    | | Faces | Visual search | Both |
    |---|---|---|---|
    | **RAM, Immich ML** | 0.5–1.5 GB | 1–2 GB | 1.5–3.5 GB |
    | **RAM, StashNet** | ~100 MB | ~200 MB during a search | ~200 MB |
    | **Disk, Immich ML image** | 0.75 GB | 0.75 GB | 0.75 GB |
    | **Disk, models** | 0.6 GB | 1.8 GB | 2.4 GB |
    | **Disk, StashNet data** | ~60 MB | ~1.7 KB per picture | ~60 MB + ~1.7 KB per picture |

## GPU

A GPU is optional. How long the first update takes depends on your library size. With a GPU it's minutes for most libraries. On a CPU a large library can take a day or more. Visual search benefits most.

**First update, face gallery**

![Face gallery, how long the first update takes, worked out from the measured rates: 1,000 performers take 1.8 h on 4 CPU cores, 1.1 h on 8 CPU cores, 10 min on GPU.](../first-update-faces.svg)

**First update, search index**

![Search index, how long the first update takes, worked out from the measured rates: 100,000 pictures take 14.6 h on 4 CPU cores, 9.3 h on 8 CPU cores, 19 min on GPU.](../first-update-search.svg)


- **Linux:** NVIDIA (driver 545 or newer), AMD (ROCm) or Intel (OpenVINO).
- **Windows:** NVIDIA with Immich ML in Docker; AMD and Intel with [stashnet-ml](installation-no-docker.md) (DirectML). See [Installation (Windows)](installation-windows.md).
- **Mac:** Apple silicon GPU and Neural Engine with [stashnet-ml](installation-no-docker.md); Immich ML in Docker uses the CPU. See [Installation (Mac)](installation-mac.md).

GPU images are much bigger. `release-rocm` is ~23 GB and needs 35 GB free to pull.

## Speed

A search reads the index a chunk at a time, so its RAM stays at ~200 MB however many pictures it holds. A search takes ~1 second per million pictures on 4 cores, and runs faster when free RAM can cache the index. Later updates only read what's new. See [Performance](../reference/performance.md).

Immich's own pages cover the container in more detail: [requirements](https://docs.immich.app/install/requirements/#hardware) and [GPU acceleration](https://docs.immich.app/features/ml-hardware-acceleration/).
