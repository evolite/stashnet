# Duplicates

Finds videos that are in your library more than once: the same clip at another resolution or bitrate, mirrored left to right, or a shorter cut of a longer one. A copy that's also cropped or zoomed isn't found. Clips (videos Stash lists as images), scenes and markers are compared with each other. A plugin asks with the [`duplicates` mode](../developers/plugin-api.md#duplicates) and decides what to do with the copies.

**Needs:** the [content index](content-indexing.md).

**Try it:** [Playground](../developers/playground.md) → **Duplicates**.

!!! tip "Build on it"
    StashNet doesn't act on duplicates itself. A plugin could:

    - **Find where a clip comes from.** A cut's `at` from [`duplicates`](../developers/plugin-api.md#duplicates) is where it starts in `keep`: add a marker there and link the two.
    - **Merge before deleting.** Copy tags, performers, rating and O-count from the copies onto `keep`, then delete the copies.
    - **Warn about a better copy** on a scene's page.
    - **Prefer the copy without a watermark.** See [`text`](../developers/plugin-api.md#text) and [Combining calls](../developers/plugin-api.md#combining-calls).

## How it works

![How duplicates are found. Look-alike videos are paired from the search index; the shorter one's first 3 seconds must appear in the longer one's first 10; pairs are checked again at 35% and 75% of the shorter one; then each group gets a keep, the longest and then the highest resolution, bitrate and file size. Copies are within 10% of its length, cuts are shorter and say where they start in keep, and markers show the same moment.](../duplicates-flow.svg)

1. **Look-alikes are paired** from the search index.
2. **Openings are compared** frame by frame: the shorter video's first 3 seconds must appear in the longer one's first 10. Black frames, fades and studio intros are skipped.
3. **Pairs are checked further in,** at 35 % and 75 % of the shorter video. Videos that only share an opening are dropped.
4. **Copies are grouped.** `keep` is the longest, then the highest resolution, bitrate and file size. The rest are:
    - `copies`: within 10 % of the length of `keep`
    - `cuts`: shorter, with where they start in `keep`
    - `markers`: showing the same moment. A marker is part of its scene, so it's never kept.
    - A cut is found where it starts in the first seconds of the longer video. A clip cut from later in a scene is found through a marker there: it's a cut of the marker's scene, from the marker's start.

## Speed

- **Update search index** prepares new clips: about 15 minutes for 4,000 the first time.
- After that, a `duplicates` call answers in seconds.
- Scenes and markers are prepared the first time a plugin compares them.
- `frames.json` and `lookalikes/` in `<stash config>/stashnet/search/` are safe to delete.

Figures: [Performance](../reference/performance.md#duplicate-clips).
