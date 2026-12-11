# Visual Search

StashNet can find markers, images and moments in scenes by what they look like. A plugin sends a few words, such as "red dress" or "beach at sunset", or points at something you're watching for "more like this", and gets back the closest items first. No tags are used.

![How visual search works. Build: markers, images and scenes (from their scrubber tiles) go through Immich ML's CLIP model, which describes each picture as numbers saved in the search index. Search: words go through the same model, or More like this uses the saved entry of what you're watching; they are compared with every picture and the closest come back first, a scene at its best moment](../search.svg)

## Prerequisites

- Immich ML running and reachable. See [Installation](../getting-started/installation.md). The CLIP model (`ViT-B-16-SigLIP-384__webli`, 1.8 GB) is downloaded the first time it's needed.
- A search index: run **Tasks → StashNet: Update search index**.
- Scrubber sprites, image thumbnails and marker screenshots generated in Stash. Without sprites, scenes are slow to read and only a few of their moments are found. See [What StashNet needs from your library](../getting-started/stash-library.md).
- A plugin that asks StashNet, such as [StashGifs](https://github.com/evolite/stashgifs) (turn on **Visual search** in its settings).

---

## How it works

1. **Pictures are collected.** Each marker gives its screenshot and a frame about every 4 seconds up to its end, or for 20 seconds if it has none (3 to 8 frames), so it's found by what happens after its first moment too. An image that's a video clip gives frames spread the same way, and a still image its thumbnail. Each scene gives the 81 tiles of its scrubber sprite, the small thumbnails Stash already made, with their times from the sprite's `.vtt` file. A scene without a sprite gets 3 to 12 frames read from the video instead.
2. **Each picture becomes 768 numbers.** Immich ML's CLIP image encoder describes what the picture shows: colours, clothing, setting, lighting, pose and camera angle.
3. **They're saved in the index.** Later updates only read new and changed items.
4. **A search becomes the same 768 numbers.** Words go through CLIP's text encoder. "More like this" uses the item's own saved numbers: the average of its frames, or for a scene the tile nearest the moment you're at. A plugin can also send the frame on screen, which is then used instead: StashGifs does this to suggest tags for what you're looking at.
5. **The closest come back first.** Every saved picture is compared. An item scores as its best-matching frame and appears once, at that moment.

---

## For you

A plugin can also ask for what looks like the things you like. StashGifs shows this as **✨ For you**.

1. **A sample of your favourites is taken.** Each time, up to 100 scenes and images you rated above 60 or gave an O-count are picked at random, a higher rating and more O's making a pick likelier.
2. **Every picture is compared with them.** It scores its similarity to the closest favourite in the sample, so the results mix look-alikes of different favourites instead of averaging them into something that looks like none.
3. **What you already know is left out:** the liked items themselves and the markers of liked scenes.

A new sample is taken every time, so the results change. No words and no Immich ML are involved. With no rated or O-counted item in the index yet, StashNet says `nothing_liked`.

---

## What to expect

- **It knows what it sees.** Plain, visible things work best. Short descriptive phrases do better than single words.
- **It always ranks.** There's no cut-off: the best matches come first and later ones get looser.
- **"More like this" is the strongest part.** It needs no words, so it finds the same pose, angle or setting even when that's hard to describe.
- **Only indexed pictures count.** Markers and images are judged by one picture each; scenes by their sprite tiles, which cover a 30-minute scene about every 22 seconds.

## Size

A library of about 24,000 markers and images and 800 scenes makes 79,784 pictures: a 131 MB index on disk. The first update took 16 minutes on a GPU (AMD, ROCm).

A search compares every picture in the index, a chunk at a time, so it needs about 200 MB of memory however big the index is. The index is read from disk as needed rather than loaded whole, and stays in the system's file cache between searches. Updates add what they read to the index without rewriting what's already there.

!!! note "Upgrading from 0.10.1 or earlier"
    The index is stored differently from 0.11 on. Searches keep using the old one, and the next *Update search index* converts it in a few seconds without reading anything again. If you go back to an older StashNet afterwards, it builds the index again from scratch.
