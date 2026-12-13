# Speed Improvements

We keep looking for ways to make every step of StashNet faster, and write down what we find here, including what didn't work. Each change is measured before and after on a real library: ~13,000 clips, 795 scenes, 2,768 markers and ~158,000 indexed pictures. For how fast it is today, see [Performance](performance.md).


## Faces

![Faces, how many times faster, before divided by after: Match every face in one multiply: 3.3 times, 315 → 95 ms; Identify a 4K clip: 1.5 times, 1.6 → 1.1 s; Identify a 1080p clip: 1.2 times, 0.65 → 0.55 s.](../speed-faces.svg)

- **Match every face in one multiply.** All the faces in a request are compared with every person at once, instead of one face at a time. Same scores. Measured at 100,000 people (8 frames with 16 faces).
- **Identify reads its frames at once.** The 8 frames of a clip are read in parallel, instead of sharing the face gallery's 3 workers.
- **Matching uses each performer's average face**, one per performer, so keeping more faces per performer doesn't slow it down.
- **An update with nothing new doesn't rebuild the people database.** It's rebuilt only when the gallery, your performers' names, aliases or Stash IDs, or the external databases changed. On 59,000 people that was 6 of the 9 s of every face update.
- **Workers count what Stash can use.** The default is half the cores Stash is allowed (in Docker, within its CPU limit), not half of every core on the host, so updates don't starve Stash on a NAS.

## Search

![Search, how many times faster, before divided by after: Index markers and clips: 2.8 times, 951 → 344 s; Search for a learned tag: 21 times, 2.3 → 0.11 s; Less memory per search: 4.0 times, 800 → 200 MB.](../speed-search.svg)

- **Indexing reads markers and clips in one go.** A marker's first 20 s come from Stash's preview, and a clip, or up to 30 s of a scene, from one ffmpeg run over its keyframes, instead of one run per frame: ~3× less CPU for clips. Frames are decoded at 448 px, since the model sees 384, which saves ~15% of ffmpeg's CPU. Indexing markers also had 1 failure instead of 26.
- **Scenes come from their scrubber sprite.** Stash already made 81 tiles of each scene; reading them needs no video decoding and covers ~7× more of the scene than the 3–12 decoded frames before.
- **The index is memory-mapped, in segments.** A search no longer loads and parses the whole index: it scores the vectors straight from disk, 64,000 rows at a time, and picks the top items without sorting every score. So a search uses far less memory. Updates write a new segment instead of rewriting the whole index.
- **Searches use several threads**, up to the Workers setting, so the comparison takes ~1 second per million pictures.
- **Each item's frames are added up by length:** items with the same number of frames are summed together, instead of numpy's `reduceat` over every row. Averaging all 16,000 items' frames (tag learning, duplicates, For You) went from 2.4–3.1 s to 1.4–1.6 s in Stash's container.
- **Search for a learned tag** scores each item by the average of its frames' scores instead of averaging its 768 numbers first. It ranks about as well: average precision 0.263, against 0.268 before.

## Duplicates

![Duplicates, how many times faster, before divided by after: First call, 13,000 clips: ~150 times, 18 min → ~7 s; Compare 58,773 openings: 5.2 times, 10.9 → 2.1 s; Scenes against scenes: 2.6 times, 42 → 16 s; Decode only the frames compared: 1.5 times, every frame → the ones compared; Clips against clips: 1.2 times, 8.6 → 7.2 s.](../speed-duplicates.svg)

- **Each update compares only what changed.** Update search index used to find every look-alike pair from scratch, and compare the openings of every pair, for each combination of types plugins asked for: about a minute on 16,000 items even with nothing new. It now keeps the pairs, and which pairs don't open alike, and compares only new and changed items: 572 s → 17 s on a slow machine, with nothing new or one item changed.
- **The first call no longer reads clips.** The first `duplicates` call used to read the opening of every look-alike clip itself. Update search index reads each new clip anyway, so it now saves the fingerprints, and the call only compares them.
- **58,773 openings are compared in one numpy step.** Each clip's fingerprints are parsed once, not once per pair, and every offset is compared at once. Same distances.
- **Scenes against scenes, and clips against clips,** pick and pair their openings with numpy instead of Python loops.
- **Only the frames that are compared are decoded.** Hashes come out within 7 bits (0.4 bits on average) of decoding every frame, well under the 10 that count as the same.

## Text reading

![Text reading, how many times faster, before divided by after: Find names in 13,000 texts: 37 times, 10.4 → 0.28 s; Average the 5 frames: 3.9 times, ~190 → 49 ms per video; Get the frames once: 2.1 times, 1.5 → 0.7 s per video; Read 30 items, end to end: 2.1 times, 90 → 43 s.](../speed-text.svg)

- **Averaging frames in numpy.** The five keyframes are averaged into one picture in numpy instead of ffmpeg's mix filter, and the same frames are reused when they're read one by one: 90 s → 43 s for 30 items, about 2 times faster.
- **Finding names in one pass over the text.** Names are indexed by their first 5 letters, so each text is read once instead of checking every name against it. On this library's 11,310 studio and performer names against 13,000 texts: 10.4 s → 0.28 s, 37 times faster, with the same answers.

## Tried and rejected

- **A higher look-alike bar** (0.95 instead of 0.92) would read fewer clips, but the lowest real duplicate scored 0.9233: 16 of 286 duplicates would be lost.
- **A neural net for your tags** would score 0.01–0.02 higher, but would run on every frame of every search ([Accuracy](accuracy.md)).
