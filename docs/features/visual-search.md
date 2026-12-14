# Visual Search

Finds markers, images and moments by describing them: "red dress", "beach at sunset". Search for one of your own tags, like "Vintage", and it finds what your tagged items look like.

**Needs:** the ML server and the [content index](content-indexing.md).

**Try it:** [StashNet Playground](../developers/playground.md) → **Search**. In [StashGifs](https://github.com/evolite/stashgifs), turn on **Visual search**. API: [`search`](../developers/plugin-api.md#search).

![How StashNet searches by what is shown. In the background it takes a few stills of every marker, clip, scene and image, turns each into a fingerprint with a picture ML model, and saves them in a search index; it also notes how new clips start, to spot duplicates, and learns a query for each of your tags from the items that carry it. When you search, the name of a learned tag uses that tag's query; other words, a frame, an item or your favourites are turned into the same kind of fingerprint. It compares the query with every picture in the index and ranks each item by its best matching picture.](../search-flow.svg)

!!! tip "Build on it"
    StashNet doesn't do these itself, but a plugin you write could:

    - **Markers from a phrase.** [`search`](../developers/plugin-api.md#search) scenes for "kissing" and offer a marker at each result's `at`.
    - **Tag what you missed.** `search` for a [learned tag](#your-tags). Untagged items that score high look like yours: offer to add the tag.
    - **Tag audit.** `search` for a learned tag and list tagged items that score low: probably tagged wrong.

## How it works

1. **The words become a query.** A learned tag's name or alias uses that tag's query. Other words go through the CLIP model's text encoder.
2. **The query is compared** with every picture in the index.
3. **The closest come first,** each item once, at its best-matching moment.

Short descriptive phrases work best. Choose which of markers, images and scenes to search.

## Your tags

CLIP knows "beach", not what your library means by "Vintage". So **Update index** learns each tag on at least 30 indexed markers, images and scenes: what those items look like compared with the rest. Searching a learned tag's name or alias then finds your tagged items and untagged items that look like them. It needs no ML server and is faster.

On a real library it found tagged items over twice as well as the tag's name ([Accuracy](../reference/accuracy.md#search-by-your-tags)). It helps most for tags CLIP can't know by name, and least for the few with under 250 items, where it's sometimes worse.

Only your own tags are learned, and only on your computer. The model itself is unchanged.

It's on by default. To turn it off, clear **Learn your tags** in Visual search's box under Features on Tools → StashNet. Updates then skip it, and tag names are searched as words. What was learned is kept.

### Your tag tree

A tag also counts as its parent tags in Stash, when the parent is a tag you put on items yourself. An item tagged **Maxi Dress** under **Dresses** counts as Dresses too. A parent that only sorts tags, like **Lighting**, is never on an item, so it's left out.

Tag trees often sort tags into categories, so a kind of a tag sits beside its parent, not under it. To help:

- **Add the parent as a second parent.** Keep Maxi Dress under Clothing and add Dresses too. Searching Dresses then finds maxi dresses, as Stash's "include sub-tags" filter does. A tool that copies a tag tree again would undo this.
- **Merge tags that mean the same** (Gray Hair and Grey Hair), with the other name as an alias. Each half learns from fewer items, and a search finds only one of them.
- **Leave categories as they are.** Sorting into categories doesn't change what's learned.

On a real library it raised the tags it changed and left the rest as they were ([Accuracy](../reference/accuracy.md#your-tag-tree)).

Changed your tags or tree? The next **Update index** (or auto-update) learns them anew in seconds.

A search uses ~200 MB of memory and up to 4 **Workers** cores: ~1 second per million pictures ([Performance](../reference/performance.md)).
