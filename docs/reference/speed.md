# Optimizations

What got faster and what it means for you, and what was tried and left out. Current numbers: [Performance](performance.md).

## Over time

How many times faster each part got than the first version, change by change. Each line multiplies the speed-ups measured for it, so read it as a rough guide.

![Times faster than the first version, now. Performers: indexing new items 1.7 times, updating 5.7 times, calls 1.2 times. Search: indexing new items 6.6 times, updating 4.6 times, calls 21 times. Duplicates: updating 34 times, calls 401 times. Text reading: indexing new items 2.1 times, updating unchanged, calls 37 times.](../speed-timeline.svg)

??? note "The same numbers as a table"

    | Feature | Part | Change | Before → after |
    |---|---|---|---|
    | Performers | Calls | `identify` reads a clip's frames in parallel | 0.65 → 0.55 s |
    | Performers | Updating | An update with nothing new skips the people database rebuild | 9 → 3 s |
    | Performers | Updating | The rebuild reuses saved sums of the performer indexes | 10.4 → 5.4 s, one new item |
    | Performers | Indexing new items | Same rebuild, after learning 20 new items | 11.2 → 6.6 s |
    | Search | Indexing new items | Markers and clips in one ffmpeg pass | 951 → 344 s |
    | Search | Indexing new items | Saved item averages, shared duplicates work, Stash asked once | 27.4 → 11.5 s, 20 new items |
    | Search | Updating | Same changes | 20.6 → 4.4 s, one changed item |
    | Search | Calls | Search for a learned tag scores frames instead of averaging first | 2.3 → 0.11 s |
    | Duplicates | Calls | Only the frames compared are decoded | 1.46× |
    | Duplicates | Calls | The first call compares saved fingerprints instead of reading clips | 18 min → 7 s |
    | Duplicates | Calls | Openings picked and paired with numpy | 8.6 → 7.2 s |
    | Duplicates | Calls | Saved item averages, saved answers | 3.1 → 2.1 s |
    | Duplicates | Updating | Each update compares only what changed | 572 → 17 s |
    | Text reading | Indexing new items | Frames averaged in numpy, and reused | 90 → 43 s for 30 items |
    | Text reading | Calls | Names found in one pass over the text | 10.4 → 0.28 s |

## Performers

- **Matching runs in one step.** All examples in a request are compared with every performer at once.
- **`identify` reads a clip's frames in parallel.**
- **Matching uses each performer's average,** so more examples per performer don't slow it down.
- **An update with nothing new skips the performer database rebuild.** It rebuilds only when the gallery, performer names, aliases or Stash IDs, or the performer indexes change.
- **The rebuild takes half the time.** Each performer index's summed faces are saved and reused until the index changes, and each name is normalized once: an update with one new item took ~5.7 s instead of ~8.3 s.
- **The rebuild gives the same database every time.** Before, a few people with several names could be merged differently from one rebuild to the next.
- **Workers use what Stash can spare.** The default is half the cores Stash may use (in Docker, within its CPU limit), so updates don't starve Stash on a NAS.

## Search

- **Indexing reads markers and clips in one pass.** A marker's first 20 s come from Stash's preview. A clip, or up to 30 s of a scene, comes from one ffmpeg run over its keyframes. Clips need much less CPU.
- **Scenes use their scrubber sprite.** Stash already makes these tiles, so no video decoding is needed and more of the scene is covered.
- **The index is memory-mapped in segments.** Searches read vectors from disk in chunks, using far less memory. Updates write a new segment instead of rewriting the index.
- **Searches use several threads,** up to the Workers setting.
- **Tag learning, duplicates and For you average frames faster.**
- **Each item's average picture is saved with the index.** Studio suggestions, duplicates and tag learning read it instead of averaging every frame again: about 1.5 s less per call on 160,000 pictures.
- **An update asks Stash for its scenes, images, markers and tags once,** side by side, and every step of it (search, duplicates, tag learning) reads that: ~2 s less waiting on Stash per update.

## Duplicates

- **Updates compare only what changed.** Update search index keeps the pairs it has found and compares only new and changed items.
- **An unchanged answer isn't worked out again.** Each combination of types keeps its answer with a fingerprint of what it came from; when the look-alike pairs, their files and the saved checks are the same, it is reused.
- **Combinations share their work.** An update prepares every combination callers asked for. It finds the look-alike pairs once for all of them, each takes its own, and a pair two of them share is compared once. With one changed clip, an update took ~7.5 s instead of ~25 s, and ~5 s once Stash was asked once per type.
- **The first `duplicates` call doesn't read clips.** Update search index already reads each new clip and saves its fingerprints; the call only compares them.
- **Only the compared frames are decoded.**

## Text reading

- **Frames are averaged in numpy.** The keyframes are averaged into one picture instead of using ffmpeg's mix filter. The same frames are reused when read one by one.
- **Names are found in one pass.** Each text is read once, not once per name.

## Tried and left out

### Several pictures per call to the ML server

Immich ML takes one picture per request, so the search index sends a scene's sprite tiles one by one (4 requests at once). We tried a [stashnet-ml](stashnet-ml.md) that takes many pictures in one call and runs them through the search model together:

- **It works without changing the model file.** Immich's export of the search model takes one picture at a time; stashnet-ml can change that in memory when it loads the model. The vectors are the same as one at a time (differences of about 1e-7), so an index stays valid.
- **The gain is small.** On an AMD RX 9070 (ROCm 7.2), a picture took 9.3 ms one at a time and 7.3 ms in batches of 8: a scene's 81 sprite tiles in 0.59 s instead of 0.75 s. On a CPU, 716 ms instead of 828 ms.
- **It costs a lot.** On AMD GPUs the model is compiled again for each batch size: 129 s and about 5 GB of memory the first time. A second copy of the model sits in GPU memory, stashnet-ml needs another library, and Immich ML doesn't have the call, so only stashnet-ml users would gain.

Not done: about 20% isn't worth that. Reading fewer sprite tiles per scene, skipping ones that look almost the same as their neighbour, would be faster with Immich ML and stashnet-ml alike; it needs an accuracy check first.

### Fewer text reads per video

A video's 5 frames are read as one averaged picture; when that names no studio, each frame is read on its own too, so most videos cost 6 text reads. We tried two cheaper ways, on 66 videos with a known studio:

| Method | Studio named right | Reads per video | Text kept |
|---|---|---|---|
| Now | 39 | 3.0 | 100% |
| Skip the frames when the average reads no text at all | 39 | 2.4 | 94% |
| The 5 frames side by side in one picture, read once | 26 | 1.0 | 45% |
| The average, then the side-by-side picture | 37 | 1.4 | 76% |

- **Side by side loses too much.** Each frame becomes too small for most watermarks.
- **Skipping empty averages names the same studios,** but loses text that text search finds now, and saves only about 20% of reads. A read takes about 65 ms on a GPU, so that isn't worth it.

### More threads for studio suggestions over the whole library

Finding each item's closest neighbours takes about 2 s for the whole library. Running it on more threads didn't make it faster.

### Rebuilding the performer database piece by piece

After a performer change the performer database is rebuilt from files already on disk: no video is read and nothing is downloaded, and your learned faces are kept. It now takes about 3 s with 59,000 people. Rebuilding only the people who changed would have to repeat the merge rules exactly, which is easy to get subtly wrong, so it stays a full rebuild.
