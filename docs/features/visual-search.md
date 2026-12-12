# Visual Search

Finds markers, images and moments in scenes by describing them: "red dress", "beach at sunset". No tags needed. Search for one of your own tags, like "Amateur" or "doggy style", and it finds what your tagged items look like, untagged ones too.

**Needs:** the ML server and the [content index](content-indexing.md).

**Try it:** [StashNet Playground](../tools/playground.md) → **Search**. In [StashGifs](https://github.com/evolite/stashgifs), turn on **Visual search**. API: [`search`](../developers/plugin-api.md#search).

![How StashNet searches by what is shown. In the background it takes a few stills of every marker, clip, scene and image, turns each into a fingerprint with a picture ML model, and saves them in a search index; it also notes how new clips start, to spot duplicates, and learns a query for each of your tags from the items that carry it. When you search, the name of a learned tag uses that tag's query; other words, a frame, an item or your favourites are turned into the same kind of fingerprint. It compares the query with every picture in the index and ranks each item by its best matching picture.](../search-flow.svg)

!!! tip "Build on it"
    StashNet doesn't do these by itself, but a plugin you write could:

    - **Markers from a phrase.** [`search`](../developers/plugin-api.md#search) scenes for "kissing" and offer a marker at each result's `at`, for you to accept or skip.
    - **Tag what you missed.** `search` for a [learned tag](#your-tags): items without the tag that score high look like the ones you tagged. Offer to add it.
    - **Tag audit.** `search` for a learned tag and list items that have the tag but score low: they're probably tagged wrong.

    More ideas: [Endless Possibilities](../developers/ideas.md).

## How it works

1. **The words become a query.** When they name one of your [learned tags](#your-tags) (or its alias), the query is what that tag looks like in your library. Any other words go through the CLIP model's text encoder.
2. **Every picture in the index is compared** with the query.
3. **The closest come first,** each item once, at its best-matching moment.

So "Amateur" and "doggy style" search by your tagged items, if you have those tags, and "beach" searches by its words. Short descriptive phrases work best. Choose which of markers, images and scenes to search.

## Your tags

CLIP knows "beach" but not what your library means by "Amateur" or "Homemade". So **Update index** also learns your tags: for each tag on at least 30 indexed markers, images and scenes, it learns what those items look like compared with the rest, in about a minute and a half for 16,000 tagged items.

Searching for a learned tag's name or alias then finds what your tagged items look like, instead of what CLIP thinks the words mean. It needs no ML server and is faster. Untagged items that look like your tagged ones come first, so it also finds what you haven't tagged yet. Any other words are searched as before.

On a real library, with a quarter of the items held out, it found tagged items over twice as well as the tag's name ([Accuracy](../reference/accuracy.md#search-by-your-tags)). It helps most for tags CLIP can't know by name, and least for the few with under 250 items, where it's sometimes worse.

The model is unchanged: only how a search for a tag reads the index is learned. Only your own tags are learned, and only on your computer.

A search uses ~200 MB of memory and up to 4 **Workers** cores: ~1 second per million pictures ([Performance](../reference/performance.md)).
