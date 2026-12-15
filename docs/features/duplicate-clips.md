# Duplicates

Finds videos and pictures that are in your library more than once: the same clip at another resolution or bitrate, mirrored left to right, or a shorter cut of a longer one; a picture resized, saved again or mirrored. A copy whose picture was cropped or zoomed isn't found. Clips, scenes and markers are compared with each other, and pictures with pictures. Stash has no word for a video it lists among its images; StashNet calls these **clips**, and the rest of its images **pictures**. Of two picture copies, the one with the most pixels is kept, then the bigger file. Photos taken moments apart in one shoot look alike but aren't copies, and stay apart. A plugin asks with the [`duplicates` mode](../developers/plugin-api.md#duplicates) and decides what to do with the copies.

**Needs:** the [content index](content-indexing.md).

**Try it:** [Playground](../developers/playground.md) → **Duplicates**.

## Removing copies

StashNet only finds duplicates: it never changes or deletes anything in your library. [DeDeDuplicatorrr](https://github.com/evolite/deduplicatorrr) is a plugin that shows the groups and, only when you confirm, removes the copies:

- **Scenes** are merged with Stash's own scene merge, the same as **Merge** on the Scenes page. The copy's file becomes an extra file of the scene you keep, with its markers, play and O history. Its tags, performers, studio and higher rating move too. The file stays on disk unless you choose to delete it.
- **Images** have no merge in Stash, so a copy's tags, performers, studio, rating and O-count are moved over, then the copy is deleted with its file. Without its file, Stash's next Scan would add it back.
- **Cuts** get a marker in the kept scene where they start. Nothing is removed. A cut whose moment the scene already has a marker for adds nothing, so it's offered as a copy to remove.

!!! tip "Build on it"
    A plugin of your own could:

    - **Find where a clip comes from.** A cut's `at` from [`duplicates`](../developers/plugin-api.md#duplicates) is where it starts in `keep`: add a marker there and link the two.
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
- A plugin can start the comparison as a job instead of waiting on a call, so the comparison shows in Stash's task list ([`find_duplicates`](../developers/plugin-api.md#find-duplicates)).
- Scenes and markers are prepared the first time a plugin compares them.
- `frames.json` and `lookalikes/` in `<stash config>/stashnet/search/` are safe to delete.

Figures: [Performance](../reference/performance.md#duplicate-clips).
