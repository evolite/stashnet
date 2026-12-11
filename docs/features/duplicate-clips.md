# Duplicate Clips

Short clips (videos Stash lists as images) often end up in a library more than once, sometimes at another resolution or bitrate, or as a shorter cut of a longer clip. StashNet finds them for other plugins: the [`duplicates` mode](../developers/plugin-api.md#duplicates) returns each group of copies with the best one first. StashNet has no task or button for this, and doesn't tag or delete anything; what to do with the copies is up to the plugin that asks.

## Prerequisites

- A search index: run **Tasks → StashNet: Update search index** first. Clips added since then aren't checked.
- ffmpeg, which Stash already has.
- Thumbnails for images generated in Stash: candidate pairs come from the search index, which reads each clip's thumbnail. Nothing else from **Generate** is used; the frames are read from the clip files. See [What StashNet needs from your library](../getting-started/stash-library.md).

---

## How it works

1. **Look-alike clips are paired.** From the search index, every two clips whose thumbnails look alike (CLIP likeness above 0.92) become a candidate pair.
2. **Their openings are compared.** StashNet reads the first 10 seconds of each candidate clip at 4 frames a second, shrinks each frame to 9×8 grey pixels and keeps a 64-bit fingerprint of it. Two frames match when at most 10 of 64 bits differ, which holds across resolutions and bitrates. A pair goes on when the shorter clip's opening 3 seconds turn up in the longer clip's first 10 seconds (8 in 10 frames matching). The shorter clip may start a few seconds into the longer one; clips of the same length start at 0. Clips shorter than 3 seconds are never matched.
3. **Pairs that open alike are checked further in.** Many clips share only an opening: a compilation that starts with another clip, or another cut from the same shoot. So for these pairs only, StashNet reads 2 seconds at 35 % and at 75 % of the shorter clip, and the same moments of the longer clip (with a second of slack either way). Both must match, on average within 9 bits. When either clip has black bars (a portrait clip in a wide frame, say), a point that matches is checked again on the picture inside the bars: in a clip that's mostly bars, the fingerprint of the whole frame is mostly the bars, so different clips with the same bars and the same ad spliced in would otherwise match. Clips without bars aren't read again.
4. **Copies are grouped and the best one comes first.** Copies of copies form one group. `keep` is the longest clip; among clips within 10 % of the longest, it's the one with the highest resolution, then bitrate, then file size, then length. The rest are `others`.

Fingerprints and the result of each further-in check are kept in `stashnet/search/frames.json`, so later calls only read new or changed clips.

## Why not just "looks alike"?

Look-alike isn't the same as duplicate. On a test library of 13,000 clips, 7,684 pairs looked very alike, but most were *different* clips cut from the same video: same folder and look, different moments. 369 pairs opened alike; checked by eye, about a third of those were only sharing an opening. The check further in keeps 245 of them, which form 200 groups with 228 copies. Stash's own video fingerprint (phash) doesn't help on clips this short: most pairs it calls close look unrelated.

## Speed

The reading happens in **Update search index**, which reads every new clip anyway: at its end it reads the first 10 seconds of each new or changed look-alike clip (about 1.75 seconds of work per clip) and checks pairs that open alike further in. The first update after installing StashNet 0.11.1 reads every look-alike clip once, roughly a quarter of an hour for 4,000 of them, more from a slow drive; later updates only read what changed. The `duplicates` call then only compares saved fingerprints and answers in about 10 seconds.
