# Duplicates

Finds videos that are in your library more than once: the same clip at another resolution or bitrate, or a shorter cut of a longer one. Clips (videos Stash lists as images), scenes and markers can each be compared with any of the others. A plugin asks with the [`duplicates` mode](../developers/plugin-api.md#duplicates) and decides what to do with the copies.

**Needs:** the [content index](content-indexing.md).

**Try it:** [StashNet Playground](../tools/playground.md) → **Duplicates**.

!!! tip "Build on it"
    StashNet doesn't do these by itself, but a plugin you write could:

    - **Find where a clip comes from.** A cut's `at` from [`duplicates`](../developers/plugin-api.md#duplicates) is where it starts in `keep`: add a marker there and link the two.
    - **Merge before deleting.** Copy tags, performers, rating and O-count from the copies onto `keep`, then delete the copies.
    - **Warn about a better copy** on a scene's page.
    - **Prefer the copy without a watermark.** [`text`](../developers/plugin-api.md#text) on each copy shows which one has a studio's watermark; see [Combining calls](../developers/plugin-api.md#combining-calls).

    More ideas: [Endless Possibilities](../developers/ideas.md).

## How it works

![How duplicates are found. Look-alike videos are paired from the search index; the shorter one's first 3 seconds must appear in the longer one's first 10; pairs are checked again at 35% and 75% of the shorter one; then each group gets a keep, the longest and then the highest resolution, bitrate and file size. Copies are within 10% of its length, cuts are shorter and say where they start in keep, and markers show the same moment.](../duplicates-flow.svg)

1. **Look-alikes are paired** from the search index.
2. **Openings are compared** frame by frame: the shorter video's first 3 seconds must appear in the longer one's first 10. Black frames, fades and studio intros are skipped.
3. **Pairs are checked further in,** at 35 % and 75 % of the shorter video, so videos that only share an opening are left out.
4. **Copies are grouped.** `keep` is the best: the longest, then the highest resolution, bitrate and file size. The rest are:
    - `copies`: within 10 % of the length of `keep`
    - `cuts`: shorter, with where they start in `keep`
    - `markers`: showing the same moment. A marker is part of its scene, so it's never kept.

## Speed

**Update search index**, run by hand or by [auto-update](face-learning.md#auto-update), prepares new clips, ~15 minutes for 4,000 the first time. A `duplicates` call then answers in seconds. Scenes and markers are prepared the first time a plugin compares them. Figures: [Performance](../reference/performance.md#duplicate-clips).

What it saves, in `<stash config>/stashnet/search/`: `frames.json` (fingerprints, safe to delete), `lookalikes/` (look-alike pairs kept between updates, safe to delete) and `duplicates.json` (the types plugins compare).
