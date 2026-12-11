# Performance

How fast StashNet is on a GPU and on CPU only. Use it to pick the Immich ML image tag and **Workers**, and to know how long a first update takes.

| Immich ML v3.4 | Ryzen 7 3700X, 4 cores (`release`) | Ryzen 7 3700X, 8 cores (`release`) | Radeon RX 9070 XT (`release-rocm`) |
|---|---|---|---|
| **Face gallery update** (frames per second) | 7.1 | 11.2 | 74 |
| **Identify**, from Stash, typical (slowest) | 1.8 s (2.3 s) | 1.5 s (1.8 s) | 0.6 s (0.8 s) |
| **Search index update** (pictures per second) | 1.9 | 3.0 | about 90 |
| **Search**, from Stash, on 158,000 pictures | 0.69 s | 0.38 s | 0.35 s |

- **Updates:** a GPU is about 10× faster for faces and about 45× for visual search. That decides whether a first update takes minutes or hours, and later ones only read what's new.
- **Identify and search** are timed end to end, from Stash through the plugin to Immich ML. Identify reads the picture on screen plus 7 keyframes, decoded by ffmpeg on the same cores as Immich ML.
- **Workers:** the figures use the default, half your CPU cores (2 on 4 cores, 4 on 8). Raising it speeds up search index updates on CPU by about 40% (1.9 to 2.6 pictures per second on 4 cores with 4 workers), but takes more of the machine.
- **Slower CPUs:** NAS processors (Ryzen V1500B, Intel Celeron) manage about half these numbers, and Stash decodes video on the same machine.

## First updates

- **Face gallery:** about 50 frames per performer (their picture, up to 8 scenes at 5 frames, up to 12 images). A few thousand performers take hours on 4 CPU cores and minutes on a GPU.
- **Search index:** 80,000 pictures take about 15 minutes on a GPU and about 12 hours on 4 CPU cores. On a large library, ffmpeg decoding of marker and clip frames adds hours; scenes with a scrubber sprite need none (see [Your Stash library](../getting-started/stash-library.md)).

An interrupted update carries on where it stopped.

## Searching

The comparison runs on the CPU in Stash's plugin process, with about 200 MB of memory however big the index is. The GPU only turns the query text into a vector.

With the index in the file cache, the comparison takes about 1 second per million pictures on 4 cores (2 on 1): 0.17 s on a 158,000-picture index, so 5 million pictures take about 5 seconds. The rest of the time in the table is Stash starting the plugin for each search (about 0.2 s, of which about 0.06 s is loading numpy). It uses up to 4 of the **Workers** cores; more doesn't help because the scan is limited by memory bandwidth, not by how much RAM you have. Spare RAM does help in one way: the system keeps the index in its file cache, so free RAM about the size of the index (about 1.5 GB per million pictures) keeps searches fast.

## Duplicate clips

*Update search index* also reads what `duplicates` needs from each new or changed look-alike clip, about 1.75 seconds of work per clip: a quarter of an hour for 4,000 clips, then only new ones. A `duplicates` call compares saved fingerprints: about 7 seconds for 13,000 clips and 59,000 look-alike pairs.

Scenes and markers are read only when a plugin asks to compare them. On 795 scenes, comparing 129,521 look-alike pairs takes about 16 seconds once their openings are saved; the first call also checked 414 pairs further in, about 2 minutes. See [Duplicates](../features/duplicate-clips.md).
