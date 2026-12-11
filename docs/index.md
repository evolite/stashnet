# StashNet

StashNet brings machine-learning features to your [Stash](https://stashapp.cc). [Immich](https://immich.app) ML runs the models on your own GPU or CPU; StashNet does the rest: it learns your performers from what you've tagged, indexes every marker, clip, image and scene, and gives other plugins the answers.

For an example of a plugin using it, see [StashGifs](https://github.com/evolite/stashgifs): its ML performer suggestions and visual search both run on StashNet.

![Your library (through learning) and outside sources feed one people database; each image or clip is compared with it to give a suggestion](overview.svg)

## Name who's on screen

Point at a scene, an image or a paused frame and get the faces in it with the best-matching performers. On a whole scene it checks several frames, which finds the right performer **83 %** of the time in tests on real tagged scenes. It takes about a third of a second on a GPU and a second or two on a CPU. [Performer identification](features/performer-identification.md) · [Accuracy](reference/accuracy.md)

## Learns from what you've already tagged

StashNet builds its face database for you, from your performers' profile pictures and the scenes and images you've already tagged them in. Turn on auto-update and it keeps learning as your library grows. [Face learning](features/face-learning.md)

## People you don't have yet

With external sources on, it also knows StashDB and FansDB performers, so it can name someone who isn't in your Stash yet, with the IDs to add them. [External sources](features/external-sources.md)

## Find things by describing them

Type "red dress" or "beach at sunset" and get markers, images and the exact moment in a scene that match. No tags needed. Or ask for more like the one you're watching. [Visual search](features/visual-search.md)

![How the search index works: built once from your library, then used for visual search, more like this, For you and duplicate clips](search.svg)

## Clean up duplicate clips

Tells other plugins which short clips are in your library more than once, including shorter cuts, and which copy is best. It compares frames, so different clips from the same video aren't mistaken for copies. [Duplicate clips](features/duplicate-clips.md)

## What runs where

- **Immich ML** runs the two models on your GPU or CPU: it finds faces, and turns faces, pictures and words into numbers.
- **StashNet** does everything else: it picks which frames to read, learns each performer's faces from your tags, joins your performers with StashDB and FansDB, follows faces across frames to score them, keeps and ranks the search index, builds For you, and checks clips frame by frame for duplicates.

## Safe by design

- **Local:** everything runs on your own machine. Nothing from your library is uploaded.
- **Only downloads:** the models (once, by Immich), numpy (on the first run), and the [external sources](features/external-sources.md) and premade databases you turn on.
- **Read-only:** it never changes your library.
- **Easy for plugins:** one call in, names or results out. [Plugin API](developers/plugin-api.md)

**Ready?** [TL;DR](getting-started/tldr.md) gets you running in six steps.

!!! note "Licence"
    StashNet is MIT licensed. The `buffalo_l` face model that Immich runs is licensed separately, for non-commercial use only.
