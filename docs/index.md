# StashNet

**Your Stash, but it knows who's in it and what's happening in it.**

An add-on for [Stash](https://stashapp.cc) that runs on your own computer and is **easy to set up**. Nothing leaves your computer, and it never changes your library.

## Who is that?

Pause on a scene and it names the performer, right **83 %** of the time in our tests. It learns from the performers you've already added, so it keeps getting better. [Learn more](features/performer-identification.md)

![Your library teaches StashNet who's who; each scene or frame is compared with that to suggest a performer](overview.svg)

*Enables performer suggestions.*

## Find a moment by describing it

Type "red dress" or "beach at sunset" and find exactly what you're looking for, down to the right moment in a scene. No tagging needed. [Learn more](features/visual-search.md)

![StashNet reads your library once to build a search index, then answers searches from it](search.svg)

*Enables visual search, "more like this" and finding duplicates.*

## Clear out duplicates

Finds clips you have twice, even at a different quality and length, and tells you which copy is best. [Learn more](features/duplicate-clips.md)

## Easy to set up

Install StashNet from Stash's plugin list in a few clicks, start the Immich ML container (the part that runs the AI) from a ready-made file, then press a few buttons. A normal computer is enough; a graphics card just makes it faster.

[Start here: the quick start](getting-started/tldr.md)

## See it work

- **[The StashNet page](using/stashnet-page.md)** checks your setup and has a button for every step that's left.
- **[The Playground](using/playground.md)** runs every feature on your own library and shows the answer, ready to copy into a plugin.

StashNet does the thinking; plugins such as [StashGifs](https://github.com/evolite/stashgifs) show you the results in Stash.

!!! note "Licence"
    StashNet is MIT licensed. The `buffalo_l` face model that runs behind it is licensed separately, for non-commercial use only.
