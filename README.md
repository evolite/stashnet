<p align="center"><img src="docs/logo.svg" alt="StashNet" width="420"></p>

<p align="center">Machine-learning features for <a href="https://stashapp.cc">Stash</a>.<br><a href="https://immich.app">Immich</a> ML runs the models on your own GPU or CPU. StashNet does the rest: it learns your performers from what you've tagged, indexes every marker, clip, image and scene, and gives other plugins the answers.</p>

<p align="center"><b><a href="https://evolite.github.io/stashnet/">Documentation</a></b></p>

## Who's on screen

<img src="docs/overview.svg" alt="Your library (through learning) and outside sources feed one people database; each image or clip is compared with it to give a suggestion" width="100%">

- **Performer identification:** send a frame, a scene or both, and get the faces in it with the best-matching performers.
- **Learns your performers by itself** from their profile pictures and the scenes and images you've already tagged them in.
- **External sources:** optionally also suggests StashDB and FansDB performers who aren't in your Stash yet, with the IDs to add them.

## Find things by how they look

<img src="docs/search.svg" alt="How the search index works. Build: markers, clips and images, and scenes from their sprite tiles, go through Immich ML's CLIP model, which describes each picture as numbers saved in the search index. Use: words, or the frame on screen, go through the same model; more like this, For you and duplicate clips otherwise start from saved entries. They are compared with every picture, giving the closest first, a feed, or groups of copies" width="100%">

- **Visual search:** find markers, images and scene moments by describing them ("red dress"), ask for more like the one you're watching, or get a feed of what looks like your favourites.
- **Duplicate clips:** tells plugins which clips are in your library more than once, including shorter cuts, and which copy to keep.
## What runs where

- **[Immich ML](https://github.com/immich-app/immich/pkgs/container/immich-machine-learning)**, a container next to Stash, runs the two models on your GPU or CPU: it finds faces, and turns faces, pictures and words into numbers. That's all it does.
- **StashNet** does everything else. It picks which frames to read (sprite tiles, marker previews, covers, frames across clips), learns each performer's faces from your tags and leaves out faces that don't fit, joins your performers with StashDB and FansDB into one people database, follows each face across a scene's frames to score it, keeps and ranks the search index, builds For you from your ratings, and checks look-alike clips frame by frame for duplicates. Other plugins get all of it through [one API](https://evolite.github.io/stashnet/developers/plugin-api/).
- **Local and read-only:** StashNet never changes your library, and nothing from it is uploaded. The only downloads are the models, numpy on the first run, and the face databases you turn on.

Used by [StashGifs](https://github.com/evolite/stashgifs).

**Get started:** [TL;DR](https://evolite.github.io/stashnet/getting-started/tldr/) · [Requirements](https://evolite.github.io/stashnet/getting-started/requirements/) · [Installation](https://evolite.github.io/stashnet/getting-started/installation/) · [Plugin API](https://evolite.github.io/stashnet/developers/plugin-api/)

StashNet is [MIT licensed](LICENSE). The `buffalo_l` face model it uses through Immich is licensed separately, for non-commercial use only.
