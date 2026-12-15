# Performance

How long things take on a GPU and on CPU alone. Measured with Immich ML on a Ryzen 7 3700X and a Radeon RX 9070 XT.

## First updates

**Performer gallery**

![Performer gallery, how long the first update takes, worked out from the measured rates: 1,000 performers take 1.8 h on 4 CPU cores, 1.1 h on 8 CPU cores, 10 min on GPU.](../first-update-performers.svg)

**Search index**

![Search index, how long the first update takes, worked out from the measured rates: 100,000 pictures take 14.6 h on 4 CPU cores, 9.3 h on 8 CPU cores, 19 min on GPU.](../first-update-search.svg)

- **Low** (one scene per performer): ~12 min for 1,000 performers on 4 CPU cores.
- Scenes with a [scrubber sprite](../getting-started/requirements.md#your-stash-library) need no video decoding.
- An interrupted update carries on where it stopped.

## Suggestions and search

**`identify`**

![Performer suggestions, seconds from Stash, typical; the tick is the slowest run: 4 CPU cores 1.8 s (slowest 2.3 s), 8 CPU cores 1.5 s (slowest 1.8 s), GPU 0.6 s (slowest 0.8 s); lower is better.](../performance-suggestions.svg)

**Search**

![Search, seconds from Stash, on 158,000 pictures: 4 CPU cores 0.69 s, 8 CPU cores 0.38 s, GPU 0.35 s; lower is better.](../performance-search-time.svg)

## Updates

**Performer gallery update**

![Performer gallery update, frames per second: 4 CPU cores 7.1, 8 CPU cores 11.2, GPU 74, ~10 times faster on a GPU.](../performance-performers.svg)

**Search index update**

![Search index update, pictures per second: 4 CPU cores 1.9, 8 CPU cores 3, GPU 90, ~45 times faster on a GPU.](../performance-search.svg)

- More **Workers** make CPU updates ~40% faster, but take more of the machine.
- NAS CPUs manage about half: use **Low** for both Performers and Visual search.

## Big libraries

Updates read the library a page of 2,000 items at a time and read what's new in each page right away, so they start within seconds and use about the same memory on any library. Measured with a faked Stash and ML server, so it's StashNet's own cost:

| 2,000,000 images | Time | Peak memory |
|---|---|---|
| First item read | under a second | |
| Full update, faked reading | 140 s (14,000 items/s) | 535 MB |
| Full update, nothing new | 8 s | 535 MB |
| Learning tags | 19 s | 623 MB |

- Learning tags uses a sample of at most 50,000 tagged items, with the counts of the whole library.
- Reading the pictures still takes its time: at 90 pictures/s, 2 million images take about 6 hours on a GPU.

**After an edit**

Run by auto-update, each update asks Stash only for what changed since it last listed everything, so an edit costs seconds whatever the size. Measured on a 16,900-item library with nothing new:

| Update | Everything | What changed |
|---|---|---|
| Update performer gallery | 6.9 s | 0.2 s |
| Update search index | 3 s | 0.1–1.4 s |
| Read text | 1.4 s | under 0.1 s |

- **Everything** runs once a day, when you run an update yourself, and after a change of what it reads (level, model, Performers or text options).
- The gallery also reads every item of a performer whose profile pictures changed; the search index and Read text forget the items deleted since.

## Searching

- ~1 s per million pictures, on up to 4 CPU cores and ~200 MB.
- Free RAM the size of the index (1.5 GB per million pictures) keeps it fast.

## Slow disks and little RAM

A NAS with a hard disk is fast while StashNet's files stay in RAM after the first call. When there's too little free RAM to keep them, each call reads them from the disk again. Measured on a 17,000-item library (160,000 pictures): each call with StashNet's files in RAM, on a slow CPU, and read from a disk at 120 MB/s.

![Seconds per call with StashNet's files in RAM, on a slow CPU (4 cores at 40%) with the files in RAM, and with the files read from a disk at 120 MB/s: Similar and Search 0.3 s, 0.6 s, 2.3 s reading 250 MB; For you 0.7 s, 1.8 s, 2.6 s reading 280 MB; Performer suggestions 0.8 s, 1.4 s, 1.3 s reading 57 MB; Studio of one item 0.3 s, 0.4 s, 0.8 s reading 27 MB; Text of one item 0.2 s, 0.2 s, 0.3 s reading 5 MB.](../performance-slow-disks.svg)

- **Leave free RAM** the size of `<stash config>/stashnet/search` plus `index` (here 300 MB) and the disk is read only once.
- **Visual search level Low** keeps fewer pictures per scene and clip, so a smaller index to read.
- A slower CPU matters less: on 4 cores at 40% of this machine's speed, with the files in RAM, calls took at most two and a half times as long (For you 1.8 s, Similar 0.6 s).

## Duplicate clips

![Duplicate clips, time on 13,000 clips, 795 scenes, 2,768 markers, log scale. Clips against clips: first time ~15 minutes, during Update search index; after that ~7 s. Clips against clips, scenes and markers: first time 78 s; after that ~9 s. Scenes against scenes: first time ~2 minutes; after that ~16 s.](../performance-duplicates.svg)

- The slow first run happens during **Update search index**.

## Text reading

![Text reading, seconds per item, one at a time, 30 items; OCR call median 0.27, 0.24, 0.06 s: 4 CPU cores 2 s, 8 CPU cores 1.96 s, GPU 1.51 s; lower is better.](../performance-text-reading.svg)

- ffmpeg takes ~0.7 s per item either way, so a GPU helps less.
- Text search answers in about a second; **studio** suggestions in a few.
- On ROCm, the OCR model holds ~3 GB of GPU memory while loaded.

## Memory when idle

![The ML server's memory over time with the default 5-minute timeout, Immich ML on an AMD GPU, measured: 2.4 GB at start with the performer models loaded; about 6 GB after a search loads the search model, the first search waiting about 5 to 8 seconds; 0.7 GB after 5 idle minutes with both unloaded; back to 2.4 GB when a performer suggestion loads the performer models, waiting about 1 to 2 seconds.](../idle-memory.svg)

- Models unload after 5 idle minutes; the next call waits while they load.

| Server | Setting | Default |
|---|---|---|
| Immich ML | `MACHINE_LEARNING_MODEL_TTL` (seconds) | 300 |
| stashnet-ml | `--model-ttl` or `STASHNET_ML_MODEL_TTL` | 300 |

- **Raise it** (say to 600) if you often pause between searches.
- **`0`** keeps models loaded: instant answers, most RAM all the time.

## Profiling a call

For developers: create an empty file `profile.on` in `<stash config>/stashnet/`, and while it's there each call adds a line to `profile.jsonl` beside it.

- **What's in a line:** the mode and its arguments, the seconds the call took, the seconds its process ran (Python starting and imports too), its peak memory (`peak_mb`), and the 15 slowest functions, counted with what they called (`total`) and on their own (`own`).
- **Cost:** calls run a little slower while it's on. Delete `profile.on` when done.
- **Size:** past 20 MB the log moves to `profile.jsonl.1`.

## How it got faster

What got faster, and what was tried and left out.

### Over time

![Times faster than the first version, now. Performers: indexing new items 1.7 times, updating 5.7 times, calls 1.2 times. Search: indexing new items 6.6 times, updating 4.6 times, calls 21 times. Duplicates: updating 34 times, calls 401 times. Text reading: indexing new items 2.1 times, updating unchanged, calls 37 times.](../speed-timeline.svg)

### What changed

**Performers**

- All faces matched in one step, against each performer's average.
- Frames read in parallel.
- The performer database is rebuilt only when something changed, and reuses saved work.
- Workers default to half the cores Stash can use.
- The people index's average faces stored as float16: half the reads, same matches.
- While the people index is rebuilt, suggestions use the one there instead of waiting for the build.
- Its name lookup is built with the index, once, not in the first text or studio call after it.
- Auto-update runs only for edits it reads (not ratings or favourites), at most every 5 minutes.

**Search**

- Markers and clips read in one pass; scenes from Stash's sprites.
- Index read from disk in segments, on several threads.
- Each item's average saved with the index, as float16: half the reads.
- Stash asked once per type on each update.

**Duplicates**

- Updates compare only what changed.
- Unchanged answers reused; pairs found once for all types.
- Only the compared frames are decoded.

**Text reading**

- Frames averaged in numpy.
- Names found in one pass.
- One item's studio asks Stash only for it and its look-alikes.
- Performers and their name keys kept between calls until one changes.
- The studios' keys, the known-studios list's too, kept between calls until a studio, the list or the hosts change.

**Every call**

- Stash and the ML server opened without setting up HTTPS when their address is `http://`.

### Tried and left out

![Fewer text reads per video, studio named right of 66 videos: now 39 with 3.0 reads; skip frames if the average is empty 39 with 2.4 reads and less text; average then frames side by side 37 with 1.4 reads; frames side by side 26 with 1 read. Several pictures per ML call, ms per picture on a GPU: one at a time, now, 9.3 ms; batches of 8, 7.3 ms, with a 2 minute model build per size.](../speed-tried.svg)

- **Fewer text reads:** misses studios or text.
- **Several pictures per ML call:** too small a gain for its cost, and only with [stashnet-ml](https://evolite.github.io/stashnet-ml/).
- **More threads for studio suggestions:** no gain.
- **Rebuilding performers piece by piece:** the full rebuild takes ~3 s.
