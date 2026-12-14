# Speed Improvements

What got faster and what it means for you. Current numbers: [Performance](performance.md).

## Performers

- **Matching runs in one step.** All examples in a request are compared with every performer at once.
- **`identify` reads a clip's frames in parallel.**
- **Matching uses each performer's average,** so more examples per performer don't slow it down.
- **An update with nothing new skips the performer database rebuild.** It rebuilds only when the gallery, performer names, aliases or Stash IDs, or the performer indexes change.
- **Workers use what Stash can spare.** The default is half the cores Stash may use (in Docker, within its CPU limit), so updates don't starve Stash on a NAS.

## Search

- **Indexing reads markers and clips in one pass.** A marker's first 20 s come from Stash's preview. A clip, or up to 30 s of a scene, comes from one ffmpeg run over its keyframes. Clips need much less CPU.
- **Scenes use their scrubber sprite.** Stash already makes these tiles, so no video decoding is needed and more of the scene is covered.
- **The index is memory-mapped in segments.** Searches read vectors from disk in chunks, using far less memory. Updates write a new segment instead of rewriting the index.
- **Searches use several threads,** up to the Workers setting.
- **Tag learning, duplicates and For you average frames faster.**

## Duplicates

- **Updates compare only what changed.** Update search index keeps the pairs it has found and compares only new and changed items.
- **The first `duplicates` call doesn't read clips.** Update search index already reads each new clip and saves its fingerprints; the call only compares them.
- **Only the compared frames are decoded.**

## Text reading

- **Frames are averaged in numpy.** The keyframes are averaged into one picture instead of using ffmpeg's mix filter. The same frames are reused when read one by one.
- **Names are found in one pass.** Each text is read once, not once per name.
