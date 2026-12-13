# Performance

How fast StashNet runs with a GPU, and on CPU alone. How it got this fast: [Speed Improvements](speed.md).

## First updates

**Face gallery**

![Face gallery, how long the first update takes, worked out from the measured rates: 1,000 performers take 1.8 h on 4 CPU cores, 1.1 h on 8 CPU cores, 10 min on GPU.](../first-update-faces.svg)

**Search index**

![Search index, how long the first update takes, worked out from the measured rates: 100,000 pictures take 14.6 h on 4 CPU cores, 9.3 h on 8 CPU cores, 19 min on GPU.](../first-update-search.svg)


- **Face gallery:** about 53 frames per performer: 1 for their picture, 5 for each of up to 8 scenes, and up to 12 images. With **One scene per performer**, about 6: 1,000 performers take ~12 min on 4 CPU cores. With **Face databases only**, nothing is read ([Speed or accuracy](../features/face-learning.md#speed-or-accuracy)).
- **Search index:** On a large library, ffmpeg decoding of marker and clip frames adds hours; scenes with a scrubber sprite need none (see [Your Stash library](../getting-started/stash-library.md)).

An interrupted update carries on where it stopped.

## Identify and search

How long an answer takes, from Stash.

**Identify**

![Identify, seconds from Stash, typical; the tick is the slowest run: 4 CPU cores 1.8 s (slowest 2.3 s), 8 CPU cores 1.5 s (slowest 1.8 s), GPU 0.6 s (slowest 0.8 s); lower is better.](../performance-identify.svg)

**Search**

![Search, seconds from Stash, on 158,000 pictures: 4 CPU cores 0.69 s, 8 CPU cores 0.38 s, GPU 0.35 s; lower is better.](../performance-search-time.svg)

## Updates

How fast updates read your library.

**Face gallery update**

![Face gallery update, frames per second: 4 CPU cores 7.1, 8 CPU cores 11.2, GPU 74, ~10 times faster on a GPU.](../performance-faces.svg)

**Search index update**

![Search index update, pictures per second: 4 CPU cores 1.9, 8 CPU cores 3, GPU 90, ~45 times faster on a GPU.](../performance-search.svg)

**Text reading**

![Text reading, seconds per item, one at a time, 30 items; OCR call median 0.27, 0.24, 0.06 s: 4 CPU cores 2 s, 8 CPU cores 1.96 s, GPU 1.51 s; lower is better.](../performance-text-reading.svg)

- **Measured** with Immich ML v3.4 on a Ryzen 7 3700X (4 or 8 cores) and a Radeon RX 9070 XT.
- **Identify and search** are timed end to end, from Stash to Immich ML.
- **Workers:** the default is half the CPU cores Stash can use (in Docker, within its CPU limit). More workers speed up CPU index updates by ~40%, but takes more of the machine.
- **NAS CPUs** (Ryzen V1500B, Celeron) manage ~half these numbers. Choose **One scene per performer** or **Face databases only** for faces, and **Quick** for visual search, there.

## Searching

The comparison runs on up to 4 CPU cores with ~200 MB of memory: ~1 second per million pictures. Stash starting the plugin adds ~0.2 s per search. Free RAM the size of the index (1.5 GB per million pictures) keeps it in the file cache and searches fast.

## Duplicate clips

![Duplicate clips, time on 13,000 clips, 795 scenes, 2,768 markers, log scale. Clips against clips: first time ~15 minutes, during Update search index; after that ~7 s. Clips against clips, scenes and markers: first time 78 s; after that ~9 s. Scenes against scenes: first time ~2 minutes; after that ~16 s.](../performance-duplicates.svg)

## Text reading

Where the time goes, per item on the GPU:

![Text reading, seconds per item, one at a time, Immich ML on the GPU, average of 30 items: ffmpeg gets 5 keyframes 0.70 s; averaged into one picture 0.07 s; OCR on it 0.26 s; frames one by one, for the 19 of 30 where the average named no studio, 0.48 s; 1.51 s in all.](../performance-text.svg)

- **Reading** takes about 1.5 s per item on a GPU and 2 s on a CPU, one at a time; **Read text** reads several at once. Getting the frames with ffmpeg takes ~0.7 s either way, so a GPU helps less than for faces or search, and 8 CPU cores are no faster than 4.
- **Nothing new:** **Read text** asks Stash for its scenes and images, compares them with what's read, and writes nothing. No model is loaded.
- **An OCR call** takes 0.06 s on the GPU and ~0.25 s on a CPU (medians). On ROCm the first pictures of a new size take longer while the model is prepared for them.
- **Text search** answers in about a second for a whole library; **studio** suggestions in a few seconds.
- **Memory:** on Immich ML with ROCm, the OCR model takes about 3 GB of GPU memory while loaded, and unloads after the idle timeout ([Memory when idle](#memory-when-idle)). The first use takes a few minutes to prepare on ROCm, again for each new picture size.

## Memory when idle

![The ML server's memory over time with the default 5-minute timeout, Immich ML on an AMD GPU, measured: 2.4 GB at start with the face models loaded; about 6 GB after a search loads the search model, the first search waiting about 5 to 8 seconds; 0.7 GB after 5 idle minutes with both unloaded; back to 2.4 GB when a face suggestion loads the face models, waiting about 1 to 2 seconds.](../idle-memory.svg)


The ML server unloads a model after 5 minutes without a call, and loads it again on the next one. That keeps its RAM low between updates, at the cost of a wait for the first face suggestion or search after a pause.

| Server | Setting | Default |
|---|---|---|
| Immich ML | `MACHINE_LEARNING_MODEL_TTL` (seconds, in the compose file's `environment`) | 300 |
| stashnet-ml | `--model-ttl` or `STASHNET_ML_MODEL_TTL` (Immich ML's name works too) | 300 |

- **Raise it** (for example to 600) if you often pause a few minutes between suggestions or searches.
- **`0` keeps the models loaded** for good: instant answers, but the server keeps its most RAM all the time, and on a GPU it can grow over days as it holds on to buffers from big updates.

On a GPU, the first load after an update of the server can take minutes instead of seconds while it prepares the models again; later loads come from its cache.
