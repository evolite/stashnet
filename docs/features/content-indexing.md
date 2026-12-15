# Content Indexing

StashNet reads every marker, clip, image and scene once and saves what each looks like in a search index. Visual Search, Similar, For You and Duplicates all work from it.

![How StashNet searches by what is shown. In the background it takes a few stills of every marker, clip, scene and image, turns each into a fingerprint with a picture ML model, and saves them in a search index; it also notes how new clips start, to spot duplicates, and learns a query for each of your tags from the items that carry it. When you search, the name of a learned tag uses that tag's query; other words, a frame, an item or your favourites are turned into the same kind of fingerprint. It compares the query with every picture in the index and ranks each item by its best matching picture.](../search-flow.svg)

**Needs:** the ML server, and scrubber sprites, image thumbnails and markers generated in Stash ([Your Stash library](../getting-started/requirements.md#your-stash-library)).

**Run it:** **Update index** on [the StashNet page](stashnet-page.md) (the **Update search index** task). The first run can take hours; later ones read only what's new or changed, and [Auto-update](performers.md#auto-update) runs them after every change.

## Speed or quality

Chosen under **Visual search** on the StashNet page. Markers are read in full at every level; lower levels read fewer moments of each scene and frames of each clip.

- **Full:** 100% search quality, 81 moments of each scene.
- **Improved:** 97%, in about half the time. Pick this on a CPU.
- **Quick:** 95%. Pick this on a NAS.
- A change of level reads scenes and clips again, reusing pictures already read.

Measured in [Accuracy](../reference/accuracy.md#visual-search-levels).

## What it indexes

Chosen under **Visual search → Index** on the StashNet page: **Scenes**, **Markers** and **Images**, all three unless you take one out. Images include clips, the videos Stash lists as images.

- What isn't indexed isn't read, searched or compared for [Duplicates](duplicate-clips.md). Duplicates of clips need **Images**.
- Taking a type out drops it from the index at the next update. Putting it back reads it again.
- Plugin setting `searchTypes`: a comma list of `scene`, `marker` and `image`; empty means all.

## How it works

1. **Pictures are collected:** a scene's sprite tiles (81, 27 or 9 by level), a marker's screenshot plus a frame every 4 seconds, frames across a clip, an image's thumbnail ([details](../getting-started/requirements.md#how-each-item-is-read)).
2. **Each picture becomes 768 numbers** through the CLIP model, and is saved. Markers come first, then images, then scenes; items that are gone are dropped.
3. **Duplicates are prepared:** new clips are fingerprinted for [Duplicates](duplicate-clips.md).

- Progress is saved every minute, so a stopped update resumes where it left off.
- Text in frames is read by its own task, **Read text** ([Text Reading](text-reading.md)).

## The model

- `ViT-B-16-SigLIP-384__webli`, a CLIP model the ML server runs: 1.8 GB, on a CPU or any GPU.
- It turns pictures and words into the same kind of numbers, so words find pictures and pictures find pictures.
- Every index uses this model. Licence: Apache-2.0 ([Model licences](../getting-started/configuration.md#model-licences)).

## Size

- ~1.7 KB per picture: 80,000 pictures make a 131 MB index.
- Failed items are retried on the next update; unreadable files are listed in `<stash config>/stashnet/search/failed.json`.
- Speed: [Performance](../reference/performance.md).
