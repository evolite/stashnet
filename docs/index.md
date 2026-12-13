# StashNet

**Your Stash knows who's in it, what's happening in it and what's written on it.**

## What it does

StashNet enables three features for Stash through an [easy to use API](developers/plugin-api.md):

![StashNet enables three features for Stash: facial recognition names who's on screen, visual search finds a scene by describing it, and text reading (OCR) reads what's written on screen. All three are available through one easy to use API.](features.svg)

## 1. Facial Recognition

Pause on a face and it names the performer, right [91% of the time](reference/accuracy.md#speed-or-accuracy). [Learn more](features/performer-identification.md)

![How a face is learned and matched: StashNet learns each performer's face from your library, then compares the faces in a frame and the frames around it with them, and suggests the closest](identify.svg)

## 2. Visual Search

Type "red dress" or "beach" and find it, down to the moment. No tags needed. [Learn more](features/visual-search.md)

![How StashNet searches by what is shown. In the background it takes a few stills of every marker, clip, scene and image, turns each into a fingerprint with a picture ML model, and saves them in a search index; it also notes how new clips start, to spot duplicates, and learns a query for each of your tags from the items that carry it. When you search, the name of a learned tag uses that tag's query; other words, a frame, an item or your favourites are turned into the same kind of fingerprint. It compares the query with every picture in the index and ranks each item by its best matching picture.](search-flow.svg)

## 3. Text Reading (OCR)

It reads watermarks and handles on screen, and suggests a studio. [Learn more](features/text-reading.md)

![How StashNet reads what's on screen: five frames of a video differ, but its watermark is in the same place in each; averaged into one picture, the picture blurs and the watermark stays sharp, so OCR reads it in one go. Only the text is kept. From it StashNet finds scenes by their words, names the studios and performers they mention, and suggests a studio.](ocr-home.svg)

## Why StashNet

- **Learns from your library:** your performers' faces, your tags.
- **Stays on your computer:** nothing uploaded, nothing changed without you.
- **One ML server for everything:** Immich ML or stashnet-ml; a CPU is enough.
- **Fast updates:** only what's new or changed.

Also: [similar items](features/similar.md), [For you](features/for-you.md) and [duplicates](features/duplicate-clips.md). Plugins like [StashGifs](https://github.com/evolite/stashgifs) [combine](developers/plugin-api.md#combining-calls) them.

## Set up in minutes

1. Start an ML server: Immich ML in Docker, or stashnet-ml without.
2. Install StashNet from Stash's plugin list.
3. Open [Tools → StashNet](tools/stashnet.md) and press the button on each row left to do.
4. Try it on your own library in the [Playground](tools/playground.md).

[Quick start](getting-started/tldr.md) · [Requirements](getting-started/requirements.md)

!!! note "Licence"
    StashNet is MIT licensed. The `buffalo_l` face model is licensed separately, for non-commercial use only. The PP-OCRv5 text model is Apache-2.0.
