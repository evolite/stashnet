# StashNet

StashNet is a [Stash](https://stashapp.cc) backend plugin that answers *"who is in this image, video or scene?"* and finds things by what they look like, for other plugins to use. It runs on your own GPU or CPU, and nothing leaves your network.

For an example of a plugin using it, see [StashGifs](https://github.com/evolite/stashgifs): its AI performer suggestions and AI search both run on StashNet.

![Your library (through learning) and outside sources feed one people database; each image or clip is compared with it to give a suggestion](overview.svg)

## What it does

- **Performer identification**: send a frame, a scene or an image, and get the faces in it with the best-matching performers and their scores. [More](features/performer-identification.md)
- **Face learning**: it learns your performers from their profile pictures and from the scenes and images they're tagged in. There's no database to build by hand. [More](features/face-learning.md)
- **New people too**: with external sources turned on, it can name StashDB and FansDB performers you don't have yet. [More](features/external-sources.md)
- **Visual search**: find markers, images and scene moments by describing them, or get more that look like one you're watching. [More](features/visual-search.md)
- **Duplicate clips**: tags lesser copies of clips that are in your library more than once, keeping the best. [More](features/duplicate-clips.md)
- **Read-only**: it never changes your library, except the duplicate task you start yourself, which only adds a tag. Other plugins decide what to do with its answers.

## Getting started

1. Run the Immich machine-learning container next to Stash.
2. Install StashNet from the plugin source.
3. Run *StashNet: Update face gallery*.

**Next steps:** [TL;DR](getting-started/tldr.md) · [Installation](getting-started/installation.md) · [Configuration](getting-started/configuration.md)

## Requirements

| | |
|---|---|
| Stash | with Python 3 available to plugins (numpy is installed on first run) |
| Immich ML | `ghcr.io/immich-app/immich-machine-learning`, CPU or GPU (CUDA, ROCm, OpenVINO) |
| Face model | `buffalo_l`, fixed: every database is built with it |

!!! note "Licence"
    StashNet is MIT licensed. The `buffalo_l` face model that Immich runs is licensed separately, for non-commercial use only.
