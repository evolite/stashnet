# Visual Search

StashNet can find markers, images and moments in scenes by what they look like. A plugin sends a few words, such as "red dress" or "beach at sunset", or points at something you're watching for "more like this", and gets back the closest items first. No tags are used.

![How the search index works. Build: markers, clips and images, and scenes from their sprite tiles, go through Immich ML's CLIP model, which describes each picture as numbers saved in the search index. Use: words, or the frame on screen, go through the same model; "more like this", "For you" and duplicate clips otherwise start from saved entries. They are compared with every picture, giving the closest first, a feed, or groups of copies](../search.svg)

## Prerequisites

- Immich ML running and reachable. See [Installation (Linux)](../getting-started/installation-linux.md) or [Installation (Windows)](../getting-started/installation-windows.md) or [Installation (Mac)](../getting-started/installation-mac.md). The CLIP model (1.8 GB) is downloaded the first time it's needed.
- A search index: run **Tasks → StashNet: Update search index**.
- Scrubber sprites, image thumbnails and markers generated in Stash. Without sprites, scenes are slow to read and only a few of their moments are found. See [Your Stash library](../getting-started/stash-library.md).
- A plugin that asks StashNet, such as [StashGifs](https://github.com/evolite/stashgifs) (turn on **Visual search** in its settings). Try it in the [Playground](../using/playground.md) → **Search**, **Similar** or **For you**.

---

## The model

Visual search uses a CLIP model: one that has learned from pictures and their captions to describe both as the same kind of numbers, so a picture and the words for what it shows come out close together. That's why it can search by words without any tags, and compare pictures with each other for "more like this".

StashNet uses `ViT-B-16-SigLIP-384__webli`, a SigLIP model (a CLIP variant) that reads pictures at 384 pixels and runs in Immich ML. It's a base-size model: 1.8 GB on disk, 1–2 GB of RAM and about 1 GB of GPU memory. That's small enough to run on a CPU as well as on an NVIDIA, AMD or Intel GPU. A GPU mostly makes the first update faster. Every index is built with this one model, so search results can always be compared. Sizes per part: [System requirements](../getting-started/requirements.md).

---

## How it works

1. **Pictures are collected.** Each marker gives its screenshot and a frame about every 4 seconds up to its end, or for 20 seconds if it has none (3 to 8 frames), so it's found by what happens after its first moment too. A clip gives frames spread the same way over its whole length, and a still image its thumbnail. Each scene gives the 81 tiles of its scrubber sprite, the small thumbnails Stash already made, with their times from the sprite's `.vtt` file. A scene without a sprite gets 3 to 12 frames read from the video instead. Details per item: [Your Stash library](../getting-started/stash-library.md#how-each-item-is-read).
2. **Each picture becomes 768 numbers.** Immich ML's CLIP image encoder describes what the picture shows: colours, clothing, setting, lighting, pose and camera angle.
3. **They're saved in the index.** Later updates only read new and changed items, and drop what's gone.
4. **A search becomes the same 768 numbers.** Words go through CLIP's text encoder. "More like this" uses the item's own saved numbers: the average of its frames, or for a scene the frame nearest the moment you're at. A plugin can also send the frame on screen, which is then used instead: StashGifs does this to suggest tags for what you're looking at.
5. **The closest come back first.** Every saved picture is compared. An item scores as its best-matching frame and appears once, at that moment. For "more like this", the item itself and everything else from the same scene are left out.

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
- **It always ranks.** The best matches come first and later ones get looser.
- **"More like this" is the strongest part.** It needs no words, so it finds the same pose, angle or setting even when that's hard to describe.
- **Only indexed pictures count.** A marker or clip is judged by a frame about every 4 seconds, a still image by its thumbnail, a scene by its sprite tiles, which cover a 30-minute scene about every 22 seconds.

## Size

Each picture takes about 1.7 KB: a library of about 24,000 markers and images and 800 scenes makes about 80,000 pictures, a 131 MB index on disk. A first update spends most of its time decoding frames of markers and clips with ffmpeg, which can take hours on a large library; on a GPU, Immich ML reads 80,000 pictures in about a quarter of an hour.

A search compares every picture in the index, a chunk at a time, so it needs about 200 MB of memory however big the index is. The comparison runs on the CPU, on up to 4 of the **Workers** cores, and a bigger index takes proportionally longer (see [Performance](../reference/performance.md)). The index is read from disk as needed rather than loaded whole, and stays in the system's file cache between searches. Updates add what they read without rewriting what's already there, and only one update runs at a time.

An item that fails is tried again on the next update. One whose file can't be read as it is (a broken or missing video) is skipped until it changes or StashNet is updated, and listed with the reason in `<stash config>/stashnet/search/failed.json`.
