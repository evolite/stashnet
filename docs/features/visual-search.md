# Visual Search

Finds markers, images and moments in scenes by describing them: "red dress", "beach at sunset". No tags needed.

**Needs:** Immich ML and the [content index](content-indexing.md).

**Try it:** [StashNet Playground](../tools/playground.md) → **Search**. In [StashGifs](https://github.com/evolite/stashgifs), turn on **Visual search**. API: [`search`](../developers/plugin-api.md#search).

!!! tip "Build on it"
    StashNet doesn't do these by itself, but a plugin you write could:

    - **Markers from a phrase.** [`search`](../developers/plugin-api.md#search) scenes for "kissing" and offer a marker at each result's `at`, for you to accept or skip.
    - **Bulk tagging.** `search` for a tag's name and offer to add the tag to the top results.
    - **Tag audit.** `search` for a tag's name and list items that have the tag but score low: they're probably tagged wrong.

    More ideas: [Endless Possibilities](../developers/ideas.md).

## How it works

1. **The words become numbers** through the CLIP model's text encoder.
2. **Every picture in the index is compared** with them.
3. **The closest come first,** each item once, at its best-matching moment.

Short descriptive phrases work best. Choose which of markers, images and scenes to search.

![Every still in the library is a dot, and alike pictures land close together, such as beach, pool or kitchen shots. The words "red dress on a beach" land as a dot among the beach stills, and the 5 nearest stills are the answer](../search-map.svg)

A search uses ~200 MB of memory and up to 4 **Workers** cores: ~1 second per million pictures ([Performance](../reference/performance.md)).
