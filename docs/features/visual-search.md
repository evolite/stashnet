# Visual Search

Finds markers, images and moments in scenes by describing them: "red dress", "beach at sunset". No tags needed.

**Needs:** the ML server and the [content index](content-indexing.md).

**Try it:** [StashNet Playground](../tools/playground.md) → **Search**. In [StashGifs](https://github.com/evolite/stashgifs), turn on **Visual search**. API: [`search`](../developers/plugin-api.md#search).

![How the search index is built and used. Build: every scene, marker, clip and image; about one still every 4 seconds; SigLIP turns each into a 768-d vector, saved as float16 in the search index; how new clips start is noted for duplicates. Search: words or a frame become the same kind of vector, are compared with every still, and each item is ranked by its best still, closest first](../search-flow.svg)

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

A search uses ~200 MB of memory and up to 4 **Workers** cores: ~1 second per million pictures ([Performance](../reference/performance.md)).
