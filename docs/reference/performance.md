# Performance

How long things take with a GPU and on CPU alone, and how much memory StashNet uses. Measured with Immich ML v3.4 on a Ryzen 7 3700X (4 or 8 cores) and a Radeon RX 9070 XT.

## First updates

**Performer gallery**

![Performer gallery, how long the first update takes, worked out from the measured rates: 1,000 performers take 1.8 h on 4 CPU cores, 1.1 h on 8 CPU cores, 10 min on GPU.](../first-update-performers.svg)

**Search index**

![Search index, how long the first update takes, worked out from the measured rates: 100,000 pictures take 14.6 h on 4 CPU cores, 9.3 h on 8 CPU cores, 19 min on GPU.](../first-update-search.svg)

- **Performer gallery:** with **One scene per performer**, 1,000 performers take about 12 min on 4 CPU cores. With **Performer indexes only**, nothing is read ([Speed or accuracy](../features/performer-learning.md#speed-or-accuracy)).
- **Search index:** on a large library, ffmpeg decoding of marker and clip frames adds hours. Scenes with a scrubber sprite need none (see [Your Stash library](../getting-started/stash-library.md)).

An interrupted update carries on where it stopped.

## Suggestions and search

How long an answer takes, from Stash.

**`identify`**

![Performer suggestions, seconds from Stash, typical; the tick is the slowest run: 4 CPU cores 1.8 s (slowest 2.3 s), 8 CPU cores 1.5 s (slowest 1.8 s), GPU 0.6 s (slowest 0.8 s); lower is better.](../performance-suggestions.svg)

**Search**

![Search, seconds from Stash, on 158,000 pictures: 4 CPU cores 0.69 s, 8 CPU cores 0.38 s, GPU 0.35 s; lower is better.](../performance-search-time.svg)

## Updates

**Performer gallery update**

![Performer gallery update, frames per second: 4 CPU cores 7.1, 8 CPU cores 11.2, GPU 74, ~10 times faster on a GPU.](../performance-performers.svg)

**Search index update**

![Search index update, pictures per second: 4 CPU cores 1.9, 8 CPU cores 3, GPU 90, ~45 times faster on a GPU.](../performance-search.svg)

- **Workers:** the default is half the CPU cores Stash can use (in Docker, within its CPU limit). More workers speed up CPU index updates by ~40%, but take more of the machine.
- **NAS CPUs** (Ryzen V1500B, Celeron) manage about half these numbers. Use **One scene per performer** or **Performer indexes only** for performers, and **Quick** for visual search.

## Searching

The comparison runs on up to 4 CPU cores with ~200 MB of memory: ~1 second per million pictures, plus ~0.2 s per search for Stash starting the plugin. Free RAM the size of the index (1.5 GB per million pictures) keeps it in the file cache.

## Duplicate clips

![Duplicate clips, time on 13,000 clips, 795 scenes, 2,768 markers, log scale. Clips against clips: first time ~15 minutes, during Update search index; after that ~7 s. Clips against clips, scenes and markers: first time 78 s; after that ~9 s. Scenes against scenes: first time ~2 minutes; after that ~16 s.](../performance-duplicates.svg)

The first run of **Clips against clips** is the slow one: it is built during **Update search index**.

## Text reading

![Text reading, seconds per item, one at a time, 30 items; OCR call median 0.27, 0.24, 0.06 s: 4 CPU cores 2 s, 8 CPU cores 1.96 s, GPU 1.51 s; lower is better.](../performance-text-reading.svg)

- The chart times one item at a time. **Read text** runs several at once.
- Frame extraction with ffmpeg takes ~0.7 s either way, so a GPU helps less than for performers or search, and 8 CPU cores are no faster than 4.
- **Nothing new:** **Read text** asks Stash for its scenes and images, compares them with what's read, and writes nothing. No model is loaded.
- **Text search** answers in about a second for a whole library; **studio** suggestions in a few seconds.
- **Memory:** on Immich ML with ROCm, the OCR model holds about 3 GB of GPU memory while loaded, then unloads after the idle timeout ([Memory when idle](#memory-when-idle)). On ROCm, the first use, and each new picture size, takes a few minutes to prepare.

## Memory when idle

![The ML server's memory over time with the default 5-minute timeout, Immich ML on an AMD GPU, measured: 2.4 GB at start with the performer models loaded; about 6 GB after a search loads the search model, the first search waiting about 5 to 8 seconds; 0.7 GB after 5 idle minutes with both unloaded; back to 2.4 GB when a performer suggestion loads the performer models, waiting about 1 to 2 seconds.](../idle-memory.svg)

Models unload after 5 minutes without a call and load again on the next one. RAM stays low between updates; the cost is a wait on the first performer suggestion or search after a pause.

| Server | Setting | Default |
|---|---|---|
| Immich ML | `MACHINE_LEARNING_MODEL_TTL` (seconds, in the compose file's `environment`) | 300 |
| stashnet-ml | `--model-ttl` or `STASHNET_ML_MODEL_TTL` (Immich ML's name works too) | 300 |

- **Raise it** (for example to 600) if you often pause a few minutes between suggestions or searches.
- **`0` keeps the models loaded** for good: instant answers, but the server keeps its most RAM all the time, and on a GPU it can grow over days as it holds on to buffers from big updates.

On a GPU, the first load after a server update can take minutes while the models are prepared again. Later loads use its cache.
