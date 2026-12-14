# Visual Search

Finds markers, images and moments by describing them: "red dress", "beach at sunset". Search for one of your own tags, like "Vintage", and it finds what your tagged items look like.

**Needs:** the ML server and the [content index](content-indexing.md).

**Try it:** [Playground](../developers/playground.md) → **Search**. In [StashGifs](https://github.com/evolite/stashgifs), turn on **Visual search**. API: [`search`](../developers/plugin-api.md#search).

![How StashNet searches by what is shown. In the background it takes a few stills of every marker, clip, scene and image, turns each into a fingerprint with a picture ML model, and saves them in a search index; it also notes how new clips start, to spot duplicates, and learns a query for each of your tags from the items that carry it. When you search, the name of a learned tag uses that tag's query; other words, a frame, an item or your favourites are turned into the same kind of fingerprint. It compares the query with every picture in the index and ranks each item by its best matching picture.](../search-flow.svg)

!!! tip "Build on it"
    StashNet doesn't do these itself, but a plugin could:

    - **Markers from a phrase.** [`search`](../developers/plugin-api.md#search) scenes for "kissing" and offer a marker at each result's `at`.
    - **Tag what you missed.** `search` for a [learned tag](#your-tags) and offer it to untagged items that score high.
    - **Tag audit.** `search` for a learned tag and list tagged items that score low: probably tagged wrong.

## How it works

1. **The words become a query:** a learned tag's name or alias uses that tag's query; other words go through the CLIP model.
2. **The query is compared** with every picture in the index.
3. **The closest come first,** each item once, at its best-matching moment.

- Short descriptive phrases work best.
- Choose which of markers, images and scenes to search.
- A search uses ~200 MB and up to 4 **Workers** cores: ~1 second per million pictures ([Performance](../reference/performance.md)).

## Your tags

CLIP knows "beach", not what your library means by "Vintage". So **Update index** learns each tag on at least 30 indexed items: what they look like compared with the rest.

- Searching a learned tag's name or alias finds your tagged items, and untagged ones that look like them.
- It found tagged items over twice as well as the tag's name ([Accuracy](../reference/accuracy.md#search-by-your-tags)); least for tags with under 250 items, where it's sometimes worse.
- Needs no ML server, and is faster.
- Learned on your computer from your tags only; the model is unchanged.
- On by default. **Learn your tags** in Visual search's box turns it off: tag names are then searched as words, and what was learned is kept.
- Changed your tags? The next **Update index** learns them anew in seconds.

### Your tag tree

A tag also counts as its parent tags, when the parent is put on items itself: **Maxi Dress** under **Dresses** counts as Dresses too. A parent that only sorts tags, like **Lighting**, is left out.

- **Add the parent as a second parent:** keep Maxi Dress under Clothing and add Dresses too. A tool that copies a tag tree again would undo this.
- **Merge tags that mean the same** (Gray Hair and Grey Hair), with the other name as an alias.
- **Leave categories as they are:** sorting into categories doesn't change what's learned.

It raised the tags it changed and left the rest as they were ([Accuracy](../reference/accuracy.md#your-tag-tree)).
