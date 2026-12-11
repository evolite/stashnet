# System requirements

Best guesses from a library of about 800 scenes, 12,800 images and 2,800 markers. Visual search is optional: without it, only the face column applies.

| | Faces (performer suggestions) | Plus visual search | Notes |
|---|---|---|---|
| **Stash** | Python 3 available to plugins | Same | numpy is installed into StashNet's folder on the first run. |
| **CPU** | 64-bit, 4+ cores | Same | x86-64 from about 2012 on (Immich ML needs x86-64-v2) or ARM64. Slow NAS CPUs work at about half speed. |
| **GPU** | Optional | Optional, recommended | NVIDIA (compute capability 5.2+, driver 545+), AMD (ROCm) or Intel (OpenVINO). Mostly speeds up the first update. |
| **GPU memory** | ~1 GB | ~2.1 GB | With both models loaded (measured on AMD, `release-rocm`). |
| **RAM, Immich ML** | 0.5–1.5 GB | +1–2 GB | The CLIP model is 1.8 GB on disk. |
| **RAM, StashNet** | ~100 MB | ~200 MB during a search | A search reads the index a chunk at a time, so this stays the same however big it gets. |
| **Disk, Immich ML image** | 0.75 GB (`release`) | Same | GPU images are larger: `release-rocm` is about 23 GB and needs 35 GB free to pull. |
| **Disk, models** | 0.6 GB (`buffalo_l`) | +1.8 GB (`ViT-B-16-SigLIP-384__webli`) | Downloaded into the cache volume on first use. |
| **Disk, StashNet data** | ~60 MB, +45–120 MB with external sources | +~1.7 KB per picture | The face gallery is about 1 KB per face, the people database about 2.3 KB per person. The search index keeps every picture it read; 80,000 pictures take 131 MB, plus up to a quarter more for replaced pictures until they're cleared out. |
| **First update** | Minutes (GPU) to hours (CPU) | Hours on a large library | Later updates only read what's new. See [Performance](../reference/performance.md). |

Immich's own pages cover the container in more detail: [requirements](https://docs.immich.app/install/requirements/#hardware) (their RAM figures are for all of Immich, not just the machine-learning container) and [GPU acceleration](https://docs.immich.app/features/ml-hardware-acceleration/) (drivers and setup per GPU).
