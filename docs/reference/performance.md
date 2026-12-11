# Performance

How fast StashNet is on a GPU and on CPU only. Use it to pick the Immich ML image tag and **Workers**, and to know how long a first update takes.

Measured with Immich ML v3.4 on a Ryzen 7 3700X (`release` image limited to 4 or 8 cores) and a Radeon RX 9070 XT (`release-rocm`), using `buffalo_l` for faces and `ViT-B-16-SigLIP-384__webli` for visual search.

| | CPU, 4 cores | CPU, 8 cores | GPU |
|---|---|---|---|
| **Face gallery update** (frames per second) | 7.7 | 11.2 | 74 |
| **Identify** (typical, slowest) | 1.6 s (2.1 s) | 1.0 s (1.4 s) | 0.3 s (0.5 s) |
| **Search index update** (pictures per second) | 2.6 | 3.9 | about 90 |
| **Search**, query text to vector | 0.04 s | 0.04 s | 0.006 s |

- **Updates:** a GPU is about 10× faster for faces and about 35× for visual search. That decides whether a first update takes minutes or hours, and later ones only read what's new.
- **Identify** reads the picture on screen plus 7 keyframes, decoded by ffmpeg on the same cores as Immich ML.
- **Workers:** the figures use the best count: 3 on 4 cores and 4 on 8 cores for faces, 4 and 8 for the search index. More only makes each frame wait. The default, half your CPU cores, suits most machines.
- **Slower CPUs:** NAS processors (Ryzen V1500B, Intel Celeron) manage about half these numbers, and Stash decodes video on the same machine.

## First updates

- **Face gallery:** about 50 frames per performer (their picture, up to 8 scenes at 5 frames, up to 12 images). A few thousand performers take hours on 4 CPU cores and minutes on a GPU.
- **Search index:** 80,000 pictures take about 15 minutes on a GPU and most of a day on 4 CPU cores. On a large library, ffmpeg decoding of marker and clip frames adds hours; scenes with a scrubber sprite need none (see [Your Stash library](../getting-started/stash-library.md)).

An interrupted update carries on where it stopped.

## Searching

The comparison runs on the CPU in Stash's plugin process, with about 200 MB of memory however big the index is. The GPU only turns the query text into a vector.

With the index in the file cache, a search takes about 1 second per million pictures on 4 cores (2 on 1): 0.17 s on a 158,000-picture index (0.33 s on 1 core), including the query vector, so 5 million pictures take about 5 seconds. It uses up to 4 of the **Workers** cores; more doesn't help because the scan is limited by memory bandwidth, not by how much RAM you have. Spare RAM does help in one way: the system keeps the index in its file cache, so free RAM about the size of the index (about 1.5 GB per million pictures) keeps searches fast.

## Duplicate clips

*Update search index* also reads what `duplicates` needs from each new or changed look-alike clip, about 1.75 seconds of work per clip: a quarter of an hour for 4,000 clips, then only new ones. A `duplicates` call compares saved fingerprints: about 7 seconds for 13,000 clips and 59,000 look-alike pairs.

Scenes and markers are read only when a plugin asks to compare them. On 795 scenes, comparing 129,521 look-alike pairs takes about 16 seconds once their openings are saved; the first call also checked 414 pairs further in, about 2 minutes. See [Duplicates](../features/duplicate-clips.md).
