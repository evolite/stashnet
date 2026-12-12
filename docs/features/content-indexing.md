# Content Indexing

StashNet reads every marker, clip, image and scene once and saves what each looks like in a search index. Visual Search, Similar, For You and Duplicates all work from it.

![How the search index works. Build: markers, clips and images, and scenes from their sprite tiles, go through Immich ML's CLIP model, which describes each picture as numbers saved in the search index. Use: words, or the frame on screen, go through the same model; "more like this", "For you" and duplicate clips otherwise start from saved entries. They are compared with every picture, giving the closest first, a feed, or groups of copies](../search.svg)

**Needs:** Immich ML, and scrubber sprites, image thumbnails and markers generated in Stash ([Your Stash library](../getting-started/stash-library.md)).

**Run it:** **Update index** in [Tools → StashNet](../tools/stashnet.md) (the **Update search index** task). The first run can take hours on a large library; later runs only read what's new or changed, and [Auto-update every N hours](face-learning.md#auto-update) runs them for you.

## How it works

1. **Pictures are collected:** a scene's 81 sprite tiles, a marker's screenshot plus a frame every 4 seconds, frames across a clip, an image's thumbnail ([details](../getting-started/stash-library.md#how-each-item-is-read)).
2. **Each picture becomes 768 numbers** through the CLIP model, and is saved. Items that are gone are dropped.
3. **Duplicates are prepared:** new look-alike clips are fingerprinted for [Duplicates](duplicate-clips.md).

## The model

`ViT-B-16-SigLIP-384__webli`, a CLIP model in Immich ML. It describes pictures and words as the same kind of numbers, so words find pictures and pictures find pictures. 1.8 GB; runs on a CPU or any GPU. Every index uses this model.

## Size

About 1.7 KB per picture: 80,000 pictures make a 131 MB index. Items that fail are retried on the next update; unreadable files are listed in `<stash config>/stashnet/search/failed.json`. Speed: [Performance](../reference/performance.md).

!!! tip "Build on it"
    StashNet doesn't do these by itself, but a plugin you write could:

    - Start `update_search` after a scan, so new content is searchable right away.
    - Show `search.pictures` and the last update time on your own status page.
