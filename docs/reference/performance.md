# Performance

Speed on a GPU and on CPU only. How it got this fast: [Speed Improvements](speed.md).

![Updates on CPU only and on a GPU. Face gallery update, frames per second: 4 CPU cores 7.1, 8 CPU cores 11.2, GPU 74, about 10 times faster. Search index update, pictures per second: 1.9, 3.0 and about 90, about 45 times faster](../performance.svg)

| Immich ML v3.4 | Ryzen 7 3700X, 4 cores | Ryzen 7 3700X, 8 cores | Radeon RX 9070 XT |
|---|---|---|---|
| **Face gallery update** (frames per second) | 7.1 | 11.2 | 74 |
| **Identify**, from Stash, typical (slowest) | 1.8 s (2.3 s) | 1.5 s (1.8 s) | 0.6 s (0.8 s) |
| **Search index update** (pictures per second) | 1.9 | 3.0 | ~90 |
| **Search**, from Stash, on 158,000 pictures | 0.69 s | 0.38 s | 0.35 s |

- **Updates:** a GPU is ~10× faster for faces and 45× for visual search.
- **Identify and search** are timed end to end, from Stash to Immich ML.
- **Workers:** the default is half the CPU cores Stash can use (in Docker, within its CPU limit). More speeds up CPU index updates by ~40 %, but takes more of the machine.
- **NAS CPUs** (Ryzen V1500B, Celeron) manage ~half these numbers.

## First updates

![How long the first update takes, worked out from the measured rates. Face gallery: 1,000 performers take about 1.8 hours on 4 CPU cores, 1.1 hours on 8 and 10 minutes on a GPU. Search index: 100,000 pictures take about 15 hours on 4 CPU cores, 9 hours on 8 and 19 minutes on a GPU](../first-update.svg)


- **Face gallery:** ~45 frames per performer (their picture, up to 8 scenes at 4 frames, up to 12 images). A few thousand performers take hours on 4 CPU cores and minutes on a GPU.
- **Search index:** 80,000 pictures take ~15 minutes on a GPU and ~12 hours on 4 CPU cores. On a large library, ffmpeg decoding of marker and clip frames adds hours; scenes with a scrubber sprite need none (see [Your Stash library](../getting-started/stash-library.md)).

An interrupted update carries on where it stopped.

## Searching

The comparison runs on up to 4 CPU cores with ~200 MB of memory: ~1 second per million pictures. Stash starting the plugin adds ~0.2 s per search. Free RAM the size of the index (1.5 GB per million pictures) keeps it in the file cache and searches fast.

## Duplicate clips

| On 13,000 clips, 795 scenes, 2,768 markers | First time | After that |
|---|---|---|
| Clips against clips | ~15 minutes, during *Update search index* | ~7 s |
| Clips against clips, scenes and markers | 78 s | ~9 s |
| Scenes against scenes | ~2 minutes | ~16 s |

## Memory when idle

![The ML server's memory over time with the default 5-minute timeout, Immich ML on an AMD GPU, measured: 2.4 GB at start with the face models; about 6 GB after a search loads the search model, the first search waiting about 5 to 8 seconds; 0.7 GB after 5 idle minutes; back to 2.4 GB when a face suggestion loads the face models, waiting about 1 to 2 seconds](../idle-memory.svg)


The ML server unloads a model after 5 minutes without a call, and loads it again on the next one. That keeps its RAM low between updates (Immich ML on an AMD GPU: ~0.7 GB idle, ~2.4 GB with the face models, ~6 GB with the search model too), at the cost of a wait for the first face suggestion or search after a pause: on an AMD GPU, ~1–2 seconds for the face models and ~5–8 seconds for a search.

| Server | Setting | Default |
|---|---|---|
| Immich ML | `MACHINE_LEARNING_MODEL_TTL` (seconds, in the compose file's `environment`) | 300 |
| stashnet-ml | `--model-ttl` or `STASHNET_ML_MODEL_TTL` (Immich ML's name works too) | 300 |

- **Raise it** (for example to 600) if you often pause a few minutes between suggestions or searches.
- **`0` keeps the models loaded** for good: instant answers, but the server keeps its most RAM all the time, and on a GPU it can grow over days as it holds on to buffers from big updates.

On a GPU, the first load after an update of the server can take minutes instead of seconds while it prepares the models again; later loads come from its cache.
