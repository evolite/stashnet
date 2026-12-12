# Visual Search

Finds markers, images and moments in scenes by describing them: "red dress", "beach at sunset". No tags needed.

**Needs:** Immich ML and the [content index](content-indexing.md).

**Try it:** [StashNet Playground](../tools/playground.md) → **Search**. In [StashGifs](https://github.com/evolite/stashgifs), turn on **Visual search**. API: [`search`](../developers/plugin-api.md#search).

## How it works

1. **The words become numbers** through the CLIP model's text encoder.
2. **Every picture in the index is compared** with them.
3. **The closest come first,** each item once, at its best-matching moment.

Short descriptive phrases work best. Choose which of markers, images and scenes to search.

A search uses about 200 MB of memory and up to 4 **Workers** cores: about 1 second per million pictures ([Performance](../reference/performance.md)).

!!! tip "Build on it"
    StashNet only gives the answers. To use them like this, build it into your own plugin:

    - Saved searches as smart playlists: "beach", "red dress".
    - Bulk tagging: search for a tag's name and offer to add the tag to the top results.
