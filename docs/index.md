# StashNet

**Your Stash knows who's in it and what's happening in it, the way you tag it.**

A [Stash](https://stashapp.cc) plugin that runs on your own computer. Nothing leaves it, and your library is never changed.

## Who is that?

Names the performer on screen, right **[83% of the time](reference/accuracy.md#thresholds)**, and learns each face from your own scenes, the way it looks on screen, not just from profile pictures. [Learn more](features/performer-identification.md)

![How a face is learned and matched: StashNet learns each performer's face from your library, then compares the faces in a frame and the frames around it with them, and suggests the closest](identify.svg)

## Find a moment by describing it

Type "red dress" and find it, down to the moment in a scene. No tags needed. [Learn more](features/visual-search.md)

It also learns your own tags. Search "Amateur" or any tag you use, and it finds what your tagged items look like, untagged ones too: over twice as well as searching the tag's name ([Your tags](features/visual-search.md#your-tags)).

Or find [similar](features/similar.md) markers, images and moments, and get a feed [for you](features/for-you.md) from what you rate.

![How StashNet searches by what is shown. In the background it takes a few stills of every marker, clip, scene and image, turns each into a fingerprint with a picture ML model, and saves them in a search index; it also notes how new clips start, to spot duplicates, and learns a query for each of your tags from the items that carry it. When you search, the name of a learned tag uses that tag's query; other words, a frame, an item or your favourites are turned into the same kind of fingerprint. It compares the query with every picture in the index and ranks each item by its best matching picture.](search-flow.svg)

## Clear out duplicates

Finds videos you have twice, at any resolution, file size, quality or length, and picks the best copy. [Learn more](features/duplicate-clips.md)

## Read what's on screen

Reads watermarks, website addresses and handles in your scenes and clips. Find scenes by the words on them, and see which studios and performers they name. [Learn more](features/text-reading.md)

It also suggests a [studio](features/text-reading.md#studios) for scenes without one: the studio the watermark names, else the one the scenes that look like it share.

![How StashNet reads what's on screen: five frames of a video differ, but its watermark is in the same place in each; averaged into one picture, the picture blurs and the watermark stays sharp, so OCR reads it in one go. Only the text is kept. From it StashNet finds scenes by their words, names the studios and performers they mention, and suggests a studio.](ocr-home.svg)

## Set up in minutes

Install it from Stash's plugin list, start an ML server (Immich ML in Docker, or stashnet-ml without), then check [Tools → StashNet](tools/stashnet.md). Try every feature in the [Playground](tools/playground.md). A CPU is enough; a GPU is faster.

[Quick start](getting-started/tldr.md)

Plugins such as [StashGifs](https://github.com/evolite/stashgifs) show the results in Stash.

!!! note "Licence"
    StashNet is MIT licensed. The `buffalo_l` face model is licensed separately, for non-commercial use only.
