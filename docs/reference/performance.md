# Performance

Speed on a GPU and on CPU only.

| Immich ML v3.4 | Ryzen 7 3700X, 4 cores | Ryzen 7 3700X, 8 cores | Radeon RX 9070 XT |
|---|---|---|---|
| **Face gallery update** (frames per second) | 7.1 | 11.2 | 74 |
| **Identify**, from Stash, typical (slowest) | 1.8 s (2.3 s) | 1.5 s (1.8 s) | 0.6 s (0.8 s) |
| **Search index update** (pictures per second) | 1.9 | 3.0 | about 90 |
| **Search**, from Stash, on 158,000 pictures | 0.69 s | 0.38 s | 0.35 s |

- **Updates:** a GPU is about 10× faster for faces and 45× for visual search.
- **Identify and search** are timed end to end, from Stash to Immich ML.
- **Workers:** the default is half the CPU cores Stash can use (in Docker, within its CPU limit). More speeds up CPU index updates by about 40 %, but takes more of the machine.
- **NAS CPUs** (Ryzen V1500B, Celeron) manage about half these numbers.

## First updates

- **Face gallery:** about 50 frames per performer (their picture, up to 8 scenes at 5 frames, up to 12 images). A few thousand performers take hours on 4 CPU cores and minutes on a GPU.
- **Search index:** 80,000 pictures take about 15 minutes on a GPU and about 12 hours on 4 CPU cores. On a large library, ffmpeg decoding of marker and clip frames adds hours; scenes with a scrubber sprite need none (see [Your Stash library](../getting-started/stash-library.md)).

An interrupted update carries on where it stopped.

## Searching

The comparison runs on up to 4 CPU cores with about 200 MB of memory: about 1 second per million pictures. Stash starting the plugin adds about 0.2 s per search. Free RAM about the size of the index (1.5 GB per million pictures) keeps it in the file cache and searches fast.

## Duplicate clips

| On 13,000 clips, 795 scenes, 2,768 markers | First time | After that |
|---|---|---|
| Clips against clips | about 15 minutes, during *Update search index* | about 7 s |
| Clips against clips, scenes and markers | 78 s | about 9 s |
| Scenes against scenes | about 2 minutes | about 16 s |
