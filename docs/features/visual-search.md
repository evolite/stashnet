# Visual Search

Finds markers, images and moments in scenes by how they look. Describe it ("red dress", "beach at sunset"), or start from what you're watching for "more like this". No tags needed.

![How the search index works. Build: markers, clips and images, and scenes from their sprite tiles, go through Immich ML's CLIP model, which describes each picture as numbers saved in the search index. Use: words, or the frame on screen, go through the same model; "more like this", "For you" and duplicate clips otherwise start from saved entries. They are compared with every picture, giving the closest first, a feed, or groups of copies](../search.svg)

**Needs:** Immich ML, a search index (**Tasks → StashNet: Update search index**), and scrubber sprites, image thumbnails and markers generated in Stash ([Your Stash library](../getting-started/stash-library.md)).

**Try it:** [StashNet Playground](../tools/playground.md) → **Search**, **Similar** or **For you**. In [StashGifs](https://github.com/evolite/stashgifs), turn on **Visual search**.

## The model

`ViT-B-16-SigLIP-384__webli`, a CLIP model in Immich ML. It describes pictures and words as the same kind of numbers, so words find pictures and pictures find pictures. 1.8 GB; runs on a CPU or any GPU.

## How it works

1. **Pictures are collected:** a scene's 81 sprite tiles, a marker's screenshot plus a frame every 4 seconds, frames across a clip, an image's thumbnail ([details](../getting-started/stash-library.md#how-each-item-is-read)).
2. **Each picture is saved as 768 numbers.** Updates only read new and changed items.
3. **A search becomes the same numbers:** from words, from an item's saved pictures, or from the frame on screen.
4. **The closest come first,** each item once, at its best moment. "More like this" leaves out the item and the rest of its scene.

Short descriptive phrases work best.

## For you

A feed of what looks like the things you like. Each call samples up to 100 scenes and images rated above 60 or with an O-count, and ranks every picture by its closest favourite. The favourites themselves are left out, and each call gives a new mix.

## Size

About 1.7 KB per picture: 80,000 pictures make a 131 MB index. A search uses about 200 MB of memory and up to 4 **Workers** cores. Unreadable files are listed in `<stash config>/stashnet/search/failed.json`. Speed: [Performance](../reference/performance.md).
