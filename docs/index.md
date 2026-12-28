# StashNet

**Machine learning for your self-hosted media library: search it by what's shown, read what's written on it, and find what's similar.**

## What it does

StashNet adds machine learning to Stash through an [easy to use API](developers/plugin-api.md):

![StashNet's features: suggestions learned from your library, visual search and text reading (OCR), in one easy to use plugin.](features.svg)

## 1. Visual Search

Type "red dress" or "beach" and find it, down to the moment. No tags needed. [Learn more](features/visual-search.md)

![How StashNet searches by what is shown. In the background it takes a few stills of every marker, clip, scene and image, turns each into a fingerprint with a picture ML model, and saves them in a search index; it also notes how new clips start, to spot duplicates, and learns a query for each of your tags from the items that carry it. When you search, the name of a learned tag uses that tag's query; other words, a frame, an item or your favourites are turned into the same kind of fingerprint. It compares the query with every picture in the index and ranks each item by its best matching picture.](search-flow.svg)

## 2. Text Reading (OCR)

It reads watermarks, website addresses and handles on screen, and suggests a studio. [Learn more](features/text-reading.md)

![How StashNet reads what's on screen: five frames of a video differ, but its watermark is in the same place in each; averaged into one picture, the picture blurs and the watermark stays sharp, so OCR reads it in one go. Only the text is kept. From it StashNet finds scenes by their words, names the studios and performers they mention, and suggests a studio.](ocr-home.svg)

## 3. Performer Suggestions

Pause on a frame and StashNet suggests the performers in it, from your library and from any performer indexes you build or import (none come with StashNet). Right about 9 times in 10 with the default choice. [Learn more](features/performers.md)

![How performer suggestions work: StashNet learns each performer from your library, then compares a frame and the frames around it with them, and suggests the closest](identify.svg)

## Why StashNet

- **Learns from your library:** your performers, your tags.
- **Stays on your computer:** nothing uploaded, nothing changed without you.
- **One ML server for everything:** Immich ML or stashnet-ml; a CPU is enough.
- **Fast updates:** only what's new or changed.

Also: [similar items](features/similar.md), [For you](features/similar.md#for-you) and [duplicates](features/duplicate-clips.md). Plugins like [StashGifs](https://github.com/evolite/stashgifs) [combine](developers/plugin-api.md#combining-calls) them.

## Set up in minutes

1. Start an ML server: Immich ML in Docker, or stashnet-ml without.
2. Install StashNet from Stash's plugin list.
3. Open [the StashNet page](features/stashnet-page.md) and press the button on each row left to do.
4. Try it on your own library in the [Playground](developers/playground.md).

[Quick start](getting-started/tldr.md) · [Requirements](getting-started/requirements.md)

!!! note "Licence"
    StashNet is GPL-3.0 licensed. The models are licensed separately: the `buffalo_l` model is for non-commercial use only; the SigLIP search model and the PP-OCRv5 text model are Apache-2.0. See [Configuration](getting-started/configuration.md#model-licences).
