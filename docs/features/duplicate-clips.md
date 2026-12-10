# Duplicate Clips

Short clips (videos Stash lists as images) often end up in a library more than once, sometimes at another resolution or bitrate. **Tasks → StashNet: Tag duplicate clips** finds them, keeps the best copy and tags every other copy **low quality duplicate**. Nothing is deleted: filter on the tag in Stash, check, and delete from there if you want.

This is the only thing StashNet ever changes in your library, and it only runs when you start the task. It only adds a tag; it never removes tags or deletes files.

## Prerequisites

- A search index: run **Tasks → StashNet: Update search index** first. Clips added since then aren't checked.
- ffmpeg, which Stash already has.
- Thumbnails for images generated in Stash: candidate pairs come from the search index, which reads each clip's thumbnail. Nothing else from **Generate** is used; the frames are read from the clip files. See [What StashNet needs from your library](../getting-started/stash-library.md).

---

## How it works

1. **Look-alike clips are paired.** From the search index, every two clips whose thumbnails look alike (CLIP likeness above 0.92) become a candidate pair.
2. **Their frames are compared.** For each candidate clip, StashNet reads 4 frames, at 20, 40, 60 and 80 % of its length, shrinks each to 9×8 grey pixels, and keeps a 64-bit fingerprint of it. Two clips are the same clip when they're about as long (within 10 %) and all 4 fingerprints are almost equal (at most 10 of 64 bits differ). This holds across resolutions and bitrates. The length check matters: a longer clip whose frames match can be an extended cut with extra footage, so it's never tagged as a copy.
3. **Copies are grouped and the best one is kept.** Copies of copies form one group. The keeper has the highest resolution, then bitrate, then file size, then length.
4. **The others are tagged** with one bulk update.

Fingerprints are kept in `stashnet/search/frames.json`, so later runs only read new or changed clips.

## Why not just "looks alike"?

Look-alike isn't the same as duplicate. On a test library of 12,800 clips, 1,912 pairs looked very alike (above 0.95), but almost all were *different* clips cut from the same video: same folder and look, different moments. The frame check found 51 pairs with matching frames; 32 of them differ in length by more than 10 % (extended cuts or loops), which leaves **17 real copies to tag**. Stash's own video fingerprint (phash) doesn't help on clips this short: most pairs it calls close look unrelated.

## Settings

| Setting | Default | |
|---|---|---|
| Duplicate tag | `low quality duplicate` | The tag added to the lesser copies. Created if it doesn't exist. |

## Speed

The first run reads 4 frames from every candidate clip: about 20 minutes for 3,900 candidates on a USB hard drive. Later runs only read what changed.
