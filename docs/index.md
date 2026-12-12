# StashNet

**Your Stash knows who's in it and what's happening in it.**

A [Stash](https://stashapp.cc) plugin that runs on your own computer. Nothing leaves it, and your library is never changed.

## Who is that?

Names the performer on screen, right **83 %** of the time, and learns from the performers you've already added. [Learn more](features/performer-identification.md)

![Your library teaches StashNet who's who; each scene or frame is compared with that to suggest a performer](overview.svg)

## Find a moment by describing it

Type "red dress" and find it, down to the moment in a scene. No tags needed. [Learn more](features/visual-search.md)

Or find [similar](features/similar.md) markers, images and moments, and get a feed [for you](features/for-you.md) from what you rate.

![StashNet reads your library once to build a search index, then answers searches from it](search.svg)

## Clear out duplicates

Finds videos you have twice, at any quality or length, and picks the best copy. [Learn more](features/duplicate-clips.md)

## Set up in minutes

Install it from Stash's plugin list, start an ML server (Immich ML in Docker, or stashnet-ml without), then check [Tools → StashNet](tools/stashnet.md). Try every feature in the [Playground](tools/playground.md). A CPU is enough; a GPU is faster.

[Quick start](getting-started/tldr.md)

Plugins such as [StashGifs](https://github.com/evolite/stashgifs) show the results in Stash.

!!! note "Licence"
    StashNet is MIT licensed. The `buffalo_l` face model is licensed separately, for non-commercial use only.
