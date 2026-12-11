# System requirements

Best guesses from a library of about 800 scenes, 12,800 images and 2,800 markers. Faces and visual search are separate features, and you can use either or both.

Stash needs Python 3 available to plugins. The CPU must be 64-bit with 4+ cores: x86-64 from about 2012 on, or ARM64.

| | Faces (performer suggestions) | Visual search | Both |
|---|---|---|---|
| **RAM, Immich ML** | 0.5–1.5 GB | 1–2 GB | 1.5–3.5 GB |
| **RAM, StashNet** | ~100 MB | ~200 MB during a search | ~200 MB |
| **RAM total** | **about 1–2 GB** | **about 1–2 GB** | **about 2–4 GB** |
| **Disk, Immich ML image** | 0.75 GB | 0.75 GB | 0.75 GB |
| **Disk, models** | 0.6 GB | 1.8 GB | 2.4 GB |
| **Disk, StashNet data** | ~60 MB | ~1.7 KB per picture | ~60 MB + ~1.7 KB per picture |
| **Disk total** | **about 1.5 GB** | **about 2.5 GB** | **about 3.5 GB** |
| **GPU memory (optional)** | ~1 GB | ~1.1 GB | ~2.1 GB |

- **GPU:** optional, recommended for visual search. NVIDIA (driver 545+), AMD (ROCm) or Intel (OpenVINO). It mostly speeds up the first update.
- **GPU images are much bigger:** `release-rocm` is about 23 GB and needs 35 GB free to pull. Use that instead of the 0.75 GB image in the disk total.
- **Scales with your library:** a search reads the index a chunk at a time, so RAM stays at about 200 MB however many pictures it holds. Only disk grows (about 1.7 KB per picture, so 80,000 pictures take about 131 MB) and searches take longer: about 0.8 seconds per million pictures on 4 cores, with the index in the file cache. Free RAM for that cache makes searches faster. Later updates only read what's new. See [Performance](../reference/performance.md).
- **First update:** minutes with a GPU, hours on a CPU. Later updates only read what's new. See [Performance](../reference/performance.md).

Immich's own pages cover the container in more detail: [requirements](https://docs.immich.app/install/requirements/#hardware) and [GPU acceleration](https://docs.immich.app/features/ml-hardware-acceleration/).
