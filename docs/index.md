# StashNet

StashNet is a [Stash](https://stashapp.cc) backend plugin that answers *"who is in this image, video or scene?"* and finds things by what they look like, for other plugins to use. It runs on your own GPU or CPU, and nothing leaves your network.

For an example of a plugin using it, see [StashGifs](https://github.com/evolite/stashgifs): its AI performer suggestions and AI search both run on StashNet.

![Your library (through learning) and outside sources feed one people database; each image or clip is compared with it to give a suggestion](overview.svg)

## Name who's on screen

Point at a scene, an image or a paused frame and get the faces in it with the best-matching performers. On a whole scene it checks several frames, which finds the right performer **83 %** of the time in tests on real tagged scenes. It takes about a third of a second on a GPU and a second or two on a CPU. [Performer identification](features/performer-identification.md) · [Accuracy](reference/accuracy.md)

## Learns from what you've already tagged

StashNet builds its face database for you, from your performers' profile pictures and the scenes and images you've already tagged them in. It uses the tagging you've already done, so there's nothing extra to prepare. Turn on auto-update and it keeps learning as your library grows. [Face learning](features/face-learning.md)

## People you don't have yet

With external sources on, it also knows StashDB and FansDB performers, so it can name someone who isn't in your Stash yet, with the IDs to add them. [External sources](features/external-sources.md)

## Find things by describing them

Type "red dress" or "beach at sunset" and get markers, images and the exact moment in a scene that match. No tags needed. Or ask for more like the one you're watching. [Visual search](features/visual-search.md)

![How visual search works](search.svg)

## Clean up duplicate clips

Finds short clips that are in your library more than once, keeps the best copy and tags the rest for you to review. It compares frames, so different clips from the same video are never mistaken for copies. [Duplicate clips](features/duplicate-clips.md)

## Safe by design

- **Private:** everything runs on your hardware, through an [Immich](https://immich.app) machine-learning container.
- **Read-only:** it never changes your library. The one exception is the duplicate task you start yourself, which only adds a tag.
- **Easy for plugins:** one call in, names or results out. [Plugin API](developers/plugin-api.md)

**Ready?** [TL;DR](getting-started/tldr.md) gets you running in six steps.

!!! note "Licence"
    StashNet is MIT licensed. The `buffalo_l` face model that Immich runs is licensed separately, for non-commercial use only.
