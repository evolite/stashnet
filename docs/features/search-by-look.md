# Search by Look

StashNet can find markers, images and moments in scenes by what they look like. A plugin sends a few words, such as "red dress" or "beach at sunset", or points at something you're watching for "more like this", and gets back the closest items first. No tags are used.

![Update search index: each marker's screenshot, each image's thumbnail and the 81 sprite tiles of each scene go through Immich ML's CLIP image encoder, which turns every picture into 768 numbers saved in the search index. Searching: words go through CLIP's text encoder into the same 768 numbers, or a post uses its own saved numbers; they are compared with every saved picture and the closest come first, a scene once at its best moment](../search.svg)

## Prerequisites

- Immich ML running and reachable. See [Installation](../getting-started/installation.md). The CLIP model (`ViT-B-16-SigLIP-384__webli`, 1.8 GB) is downloaded the first time it's needed.
- A search index: run **Tasks → StashNet: Update search index**.
- A plugin that asks StashNet, such as [StashGifs](https://github.com/evolite/stashgifs) (turn on **AI Search** in its settings).

---

## How it works

1. **Pictures are collected.** Each marker gives its screenshot and each image its thumbnail. Each scene gives the 81 tiles of its scrubber sprite, the small thumbnails Stash already made, with their times from the sprite's `.vtt` file. A scene without a sprite gets 3 to 12 frames read from the video instead.
2. **Each picture becomes 768 numbers.** Immich ML's CLIP image encoder describes what the picture shows: colours, clothing, setting, lighting, pose and camera angle.
3. **They're saved in the index.** Later updates only read new and changed items.
4. **A search becomes the same 768 numbers.** Words go through CLIP's text encoder. "More like this" uses the item's own saved numbers, or for a scene the tile nearest the moment you're at.
5. **The closest come back first.** Every saved picture is compared. A scene appears once, at its best-matching moment.

---

## What to expect

- **It knows what it sees.** Plain, visible things work best. Short descriptive phrases do better than single words.
- **It always ranks.** There's no cut-off: the best matches come first and later ones get looser.
- **"More like this" is the strongest part.** It needs no words, so it finds the same pose, angle or setting even when that's hard to describe.
- **Only indexed pictures count.** Markers and images are judged by one picture each; scenes by their sprite tiles, which cover a 30-minute scene about every 22 seconds.

## Size

A library of about 24,000 markers and images and 800 scenes makes 79,784 pictures: a 131 MB index on disk. The first update took 16 minutes on a GPU (AMD, ROCm); a search takes about a second, most of it loading the index.
