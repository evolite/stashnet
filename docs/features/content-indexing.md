# Content Indexing

StashNet reads every marker, clip, image and scene once and saves what each looks like in a search index. Visual Search, Similar, For You and Duplicates all work from it.

![How StashNet searches by what is shown. In the background it takes a few stills of every marker, clip, scene and image, turns each into a fingerprint with a picture ML model, and saves them in a search index; it also notes how new clips start, to spot duplicates, and learns a query for each of your tags from the items that carry it. When you search, the name of a learned tag uses that tag's query; other words, a frame, an item or your favourites are turned into the same kind of fingerprint. It compares the query with every picture in the index and ranks each item by its best matching picture.](../search-flow.svg)

**Needs:** the ML server, and scrubber sprites, image thumbnails and markers generated in Stash ([Your Stash library](../getting-started/requirements.md#your-stash-library)).

**Run it:** **Update index** in [Tools → StashNet](stashnet-page.md) (the **Update search index** task). The first run can take hours on a large library; later runs only read what's new or changed, and [Auto-update](performers.md#auto-update) runs them after every change.

## Speed or quality

Chosen under **Visual search** at the top of [Tools → StashNet](stashnet-page.md). Markers are read in full at every level; the levels read fewer moments of each scene and fewer frames of each clip.

Search quality is measured against **All frames**, which is 100%. **Fewer frames** reaches 97% and **Quick** 95%, and both read fewer pictures, so they finish sooner. A change of level reads every scene and clip again, but reuses pictures already read: going up reads only the new ones. On a CPU, choose **Fewer frames**; on a NAS, **Quick**.

## How it works

1. **Pictures are collected:** a scene's sprite tiles (81, 27 or 9 by level), a marker's screenshot plus a frame every 4 seconds, frames across a clip, an image's thumbnail ([details](../getting-started/requirements.md#how-each-item-is-read)).
2. **Each picture becomes 768 numbers** through the CLIP model, and is saved. Items that are gone are dropped. Markers are read first, then images, then scenes. Progress is saved every minute, so a stopped update resumes where it left off.
3. **Duplicates are prepared:** new look-alike clips are fingerprinted for [Duplicates](duplicate-clips.md).

Text in frames is read by its own task, **Read text** ([Text Reading](text-reading.md)).

## The model

`ViT-B-16-SigLIP-384__webli`, a CLIP model the ML server runs. It describes pictures and words as the same kind of numbers, so words find pictures and pictures find pictures. 1.8 GB; runs on a CPU or any GPU. Every index uses this model.

!!! info "Licence"
    SigLIP is by Google, licensed [Apache-2.0](https://www.apache.org/licenses/LICENSE-2.0). See [Model licences](../getting-started/configuration.md#model-licences).

## Size

~1.7 KB per picture: 80,000 pictures make a 131 MB index. Items that fail are retried on the next update; unreadable files are listed in `<stash config>/stashnet/search/failed.json`. Speed: [Performance](../reference/performance.md).
