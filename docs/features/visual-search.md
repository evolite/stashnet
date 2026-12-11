# Visual Search

StashNet can find markers, images and moments in scenes by what they look like. A plugin sends a few words, such as "red dress" or "beach at sunset", or points at something you're watching for "more like this", and gets back the closest items first. No tags are used.

![How visual search works. Build: markers, images and scenes (from their scrubber tiles) go through Immich ML's CLIP model, which describes each picture as numbers saved in the search index. Search: words go through the same model, or More like this uses the saved entry of what you're watching; they are compared with every picture and the closest come back first, a scene at its best moment](../search.svg)

## Prerequisites

- Immich ML running and reachable. See [Installation](../getting-started/installation.md). The CLIP model (`ViT-B-16-SigLIP-384__webli`, 1.8 GB) is downloaded the first time it's needed.
- A search index: run **Tasks → StashNet: Update search index**.
- Scrubber sprites, image thumbnails and marker screenshots generated in Stash. Without sprites, scenes are slow to read and only a few of their moments are found. See [What StashNet needs from your library](../getting-started/stash-library.md).
- A plugin that asks StashNet, such as [StashGifs](https://github.com/evolite/stashgifs) (turn on **AI Search** in its settings).

---

## How it works

1. **Pictures are collected.** Each marker gives its screenshot and each image its thumbnail. Each scene gives the 81 tiles of its scrubber sprite, the small thumbnails Stash already made, with their times from the sprite's `.vtt` file. A scene without a sprite gets 3 to 12 frames read from the video instead.
2. **Each picture becomes 768 numbers.** Immich ML's CLIP image encoder describes what the picture shows: colours, clothing, setting, lighting, pose and camera angle.
3. **They're saved in the index.** Later updates only read new and changed items.
4. **A search becomes the same 768 numbers.** Words go through CLIP's text encoder. "More like this" uses the item's own saved numbers, or for a scene the tile nearest the moment you're at. A plugin can also send the frame on screen, which is then used instead: StashGifs does this to suggest tags for what you're looking at.
5. **The closest come back first.** Every saved picture is compared. A scene appears once, at its best-matching moment.

---

## For you

A plugin can also ask for words to search for, picked from what you like. StashGifs shows them as **✨ For you**.

1. **A pick of your favourites is averaged.** Each time, up to 100 scenes and images you rated above 60 or gave an O-count are picked at random, a higher rating and more O's making a pick likelier and counting for more. So the words change a little every time, but always come from what you like.
2. **Words are compared with them.** About 160 built-in visual words ("red lingerie", "pool", "golden hour", ...) and your own tags used by 5 or more scenes or markers, as plain words: "Cowgirl - POV" becomes "cowgirl".
3. **What sets your favourites apart wins.** Each word scores how close it is to the pick, minus how close it is to your library as a whole. So a word that fits everything you have doesn't win just for being common.

Each word is read by Immich ML once and kept in `search/terms.json`, so later calls are quick. With no rated or O-counted item in the index yet, StashNet says `nothing_liked`.

---

## What to expect

- **It knows what it sees.** Plain, visible things work best. Short descriptive phrases do better than single words.
- **It always ranks.** There's no cut-off: the best matches come first and later ones get looser.
- **"More like this" is the strongest part.** It needs no words, so it finds the same pose, angle or setting even when that's hard to describe.
- **Only indexed pictures count.** Markers and images are judged by one picture each; scenes by their sprite tiles, which cover a 30-minute scene about every 22 seconds.

## Size

A library of about 24,000 markers and images and 800 scenes makes 79,784 pictures: a 131 MB index on disk. The first update took 16 minutes on a GPU (AMD, ROCm); a search takes about a second, most of it loading the index.
