# Speed Improvements

How StashNet got faster, measured before and after on a real library: ~13,000 clips, 795 scenes, 2,768 markers and ~158,000 indexed pictures. For how fast it is today, see [Performance](performance.md).

[![Made faster, before and after: matching every face in one multiply 3.3× faster, identify 1.2–1.5× faster, indexing markers and clips 2.8× faster, scenes read from their sprite with 7× more frames and no decoding, tag queries 20× faster, ranking with 4× less memory, the first duplicates call ~150× faster, comparing openings 5.2× faster, scenes against scenes 2.6× faster, and decoding only the frames compared 1.46× faster](../speed.svg)](../speed.svg){ target="_blank" title="Open full size" }

## Faces

- **Match every face in one multiply.** All the faces in a request are compared with every person at once, instead of one face at a time. Same scores, 315 ms → ~95 ms at 100,000 people (8 frames with 16 faces).
- **Identify reads its frames at once.** The 8 frames of a clip are read in parallel, instead of sharing the face gallery's 3 workers: a 4K clip 1.6 s → 1.1 s, a 1080p clip 0.65 s → 0.55 s.
- **Matching uses each performer's average face**, one per performer, so keeping more faces per performer doesn't slow it down.
- **Workers count what Stash can use.** The default is half the cores Stash is allowed (in Docker, within its CPU limit), not half of every core on the host, so updates don't starve Stash on a NAS.

## Search

- **Markers and clips are read in one go.** A marker's first 20 s come from Stash's preview, and a clip, or up to 30 s of a scene, from one ffmpeg run over its keyframes, instead of one run per frame: ~3× less CPU for clips. Frames are decoded at 448 px, since the model sees 384, which saves ~15% of ffmpeg's CPU. An index of markers took 344 s instead of 951 s, with 1 failure instead of 26.
- **Scenes come from their scrubber sprite.** Stash already made 81 tiles of each scene; reading them needs no video decoding and covers ~7× more of the scene than the 3–12 decoded frames before.
- **The index is memory-mapped, in segments.** A search no longer loads and parses the whole index: it scores the vectors straight from disk, 64,000 rows at a time (~200 MB instead of 800 MB), and picks the top items without sorting every score. Updates write a new segment instead of rewriting the whole index.
- **Searches use several threads**, up to the Workers setting, so the comparison takes ~1 second per million pictures.
- **Your tags as a query** score each item by the average of its frames' scores instead of averaging its 768 numbers first: 2.3 s → 0.11 s on 157,000 pictures, ranking about as well (0.263 against 0.268).

## Duplicates

- **The reading moved to Update search index.** The first `duplicates` call used to read the opening of every look-alike clip itself: 18 minutes on 13,000 clips. Update search index reads each new clip anyway, so it now saves the fingerprints, and the call only compares them: ~7 s.
- **Openings are compared in one numpy step.** Each clip's fingerprints are parsed once, not once per pair, and every offset is compared at once: 58,773 pairs in 2.1 s instead of 10.9 s, same distances.
- **Openings are picked and paired with numpy**, instead of Python loops: scenes against scenes 42 s → 16 s, clips against clips 8.6 s → 7.2 s.
- **Only the frames that are compared are decoded**: 1.46× faster, with hashes within 7 bits (0.4 on average) of decoding every frame, well under the 10 that count as the same.

## Tried and rejected

- **A higher look-alike bar** (0.95 instead of 0.92) would read fewer clips, but the lowest real duplicate scored 0.9233: 16 of 286 duplicates would be lost.
- **A neural net for your tags** would rank 0.01–0.02 better, but run on every frame of every search ([Accuracy](accuracy.md)).
