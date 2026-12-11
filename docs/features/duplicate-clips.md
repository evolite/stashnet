# Duplicates

Short clips often end up in a library more than once, sometimes at another resolution or bitrate, or as a shorter cut of a longer clip. Some libraries keep clips as images (videos Stash lists as images), others as short scenes, and a marker can show the same moment as a clip. StashNet finds them for other plugins: the [`duplicates` mode](../developers/plugin-api.md#duplicates) returns each group of copies with the best one first, or how other items relate to one item. The plugin chooses what to compare: clips, scenes, markers, or any of them against each other. StashNet has no task or button for this, and doesn't tag or delete anything; what to do with the copies is up to the plugin that asks.

## Prerequisites

- A search index: run **Tasks → StashNet: Update search index**. Items added since the last update aren't checked.
- ffmpeg, which Stash already has. Frames are read from the video files, so nothing from Stash's **Generate** is needed. Marker previews, when generated, make reading markers cheaper.

---

## How it works

The steps are the same for clips, scenes and markers; "clip" below stands for any of them.

1. **Look-alike clips are paired.** From the search index, every two clips that look alike (CLIP likeness of their averaged frames above 0.92) become a candidate pair: only pairs with one side of the types the plugin asked about (`of`) and the other of the types to compare them with (`against`).
2. **Their openings are compared.** StashNet reads the first 10 seconds of each candidate clip at 4 frames a second, shrinks each frame to 9×8 grey pixels and keeps a 64-bit fingerprint of it. Two frames match when at most 10 of 64 bits differ, which holds across resolutions and bitrates. A pair goes on when the shorter clip's opening 3 seconds turn up in the longer clip's first 10 seconds (8 in 10 frames matching). The shorter clip may start a few seconds into the longer one; clips of the same length start at 0. Clips shorter than 3 seconds are never matched.

    Many scenes open with their studio's logo or a fade from black, the same in every scene of that studio. So the opening that's looked for is the first 3 seconds where the picture isn't flat (black, a fade, a plain logo) and changes. An item that still opens like more than 10 others shares an animated intro, and its opening is looked for further in, until its 10 seconds run out. An opening that's flat all the way is no clue at all. On a library of 795 scenes this cut the scene pairs that open alike from 24,648 to 414.
3. **Pairs that open alike are checked further in.** Many clips share only an opening: a compilation that starts with another clip, or another cut from the same shoot. So for these pairs only, StashNet reads 2 seconds at 35 % and at 75 % of the shorter clip, and the same moments of the longer clip (with a second of slack either way). Both must match, on average within 9 bits. When either clip has black bars (a portrait clip in a wide frame, say), a point that matches is checked again on the picture inside the bars: in a clip that's mostly bars, the fingerprint of the whole frame is mostly the bars, so different clips with the same bars and the same ad spliced in would otherwise match. Clips without bars aren't read again.
4. **Copies are grouped and the best one comes first.** Copies of copies form one group. `keep` is the longest clip; among clips within 10 % of the longest, it's the one with the highest resolution, then bitrate, then file size, then length (then a scene before an image). The rest are `others`, or, when the plugin asked with `of`/`against`, split into `copies` (within 10 % of the length of `keep`) and `cuts` (shorter, with where they start), and `markers`.

## Scenes and markers

- **A scene** is compared like a clip, from its video file. Between a scene and a clip that are otherwise equal, the scene is kept.
- **A marker** is the stretch of its scene from its start to its end (20 seconds without an end). Its opening is read from the marker preview Stash makes (small, so cheap to decode), or from the scene's file without one; the checks further in read the scene's file. A marker is never kept or counted as a copy: it's part of its scene, so it's listed as showing the same moment. It's never compared with its own scene, or with other markers of that scene, which look alike anyway.
- **Copies and cuts are told apart.** A copy is within 10 % of the length of the one kept, a cut is shorter and comes with where it starts. A plugin can then hide copies and keep cuts, for libraries that keep short scenes cut from long ones on purpose.
- A cut must start within the first 10 seconds of the longer item, as for clips. A short scene cut from the middle of a long scene isn't found yet.

## What's saved

- `<stash config>/stashnet/search/frames.json`: the fingerprints of each look-alike item's opening and the result of each further-in check, so an item is read again only when its file changes (a marker also when it moves). Entries of items that are gone are dropped. About 6 MB on a library of 13,000 clips, 795 scenes and 2,768 markers. Deleting it is safe: everything is read again.
- `<stash config>/stashnet/search/duplicates.json`: which types plugins have asked to compare besides clips against clips, so **Update search index** prepares those too.

Neither is part of the search index; updating StashNet doesn't need a rebuild.

## Why not just "looks alike"?

Look-alike isn't the same as duplicate. On a test library of 13,000 clips, 7,684 pairs looked very alike, but most were *different* clips cut from the same video: same folder and look, different moments. 369 pairs opened alike; checked by eye, about a third of those were only sharing an opening. The check further in keeps 245 of them, which form 200 groups with 228 copies. Stash's own video fingerprint (phash) doesn't help on clips this short: most pairs it calls close look unrelated.

## Speed

The reading happens at the end of **Update search index**, which reads every new clip anyway: about a quarter of an hour the first time for 4,000 look-alike clips, more from a slow drive, then only new or changed ones. Scenes and markers are only read once a plugin has asked to compare them; from then on the update prepares them too. A `duplicates` call then only compares saved fingerprints. If the update couldn't read them, the call reads what's missing itself, and takes that much longer.

| Call (13,000 clips, 795 scenes, 2,768 markers) | First time | After that |
|---|---|---|
| Clips against clips (59,028 look-alike pairs) | about a quarter of an hour, during the update | about 7 seconds |
| Clips against clips, scenes and markers | 78 seconds | about 9 seconds |
| Scenes against scenes (129,521 look-alike pairs) | the openings of 702 scenes, then 414 pairs checked further in (about 2 minutes) | about 16 seconds | See [Performance](../reference/performance.md#duplicate-clips).
