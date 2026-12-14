# Optimizations

What got faster, and what we tried and left out. Current numbers: [Performance](performance.md).

## Over time

![Times faster than the first version, now. Performers: indexing new items 1.7 times, updating 5.7 times, calls 1.2 times. Search: indexing new items 6.6 times, updating 4.6 times, calls 21 times. Duplicates: updating 34 times, calls 401 times. Text reading: indexing new items 2.1 times, updating unchanged, calls 37 times.](../speed-timeline.svg)

## What changed

**Performers**

- All faces matched in one step, against each performer's average.
- Frames read in parallel.
- The performer database is rebuilt only when something changed, and reuses saved work.
- Workers default to half the cores Stash can use.

**Search**

- Markers and clips read in one pass; scenes from Stash's sprites.
- Index read from disk in segments, on several threads.
- Each item's average saved with the index.
- Stash asked once per type on each update.

**Duplicates**

- Updates compare only what changed.
- Unchanged answers reused; pairs found once for all types.
- Only the compared frames are decoded.

**Text reading**

- Frames averaged in numpy.
- Names found in one pass.

## Tried and left out

![Fewer text reads per video, studio named right of 66 videos: now 39 with 3.0 reads; skip frames if the average is empty 39 with 2.4 reads and less text; average then frames side by side 37 with 1.4 reads; frames side by side 26 with 1 read. Several pictures per ML call, ms per picture on a GPU: one at a time, now, 9.3 ms; batches of 8, 7.3 ms, with a 2 minute model build per size.](../speed-tried.svg)

- **Fewer text reads:** misses studios or text.
- **Several pictures per ML call:** too small a gain for its cost, and only with [stashnet-ml](https://evolite.github.io/stashnet-ml/).
- **More threads for studio suggestions:** no gain.
- **Rebuilding performers piece by piece:** the full rebuild takes ~3 s.
