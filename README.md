<p align="center"><img src="docs/logo.svg" alt="StashNet" width="420"></p>

<p align="center">Machine-learning features for <a href="https://stashapp.cc">Stash</a>.<br><a href="https://immich.app">Immich</a> ML runs the models on your own GPU or CPU; StashNet learns your performers, indexes your library and answers other plugins.</p>

<p align="center"><b><a href="https://evolite.github.io/stashnet/">Documentation</a></b></p>

## Who's on screen

<img src="docs/overview.svg" alt="Your library (through learning) and outside sources feed one people database; each image or clip is compared with it to give a suggestion" width="100%">

- **Performer identification:** the performers in a frame or scene.
- **Learns your performers** from the scenes and images you've added them to.
- **External sources:** female StashDB and FansDB performers who aren't in your Stash yet.

## Find things by how they look

<img src="docs/search.svg" alt="How the search index works. Build: markers, clips and images, and scenes from their sprite tiles, go through Immich ML's CLIP model, which describes each picture as numbers saved in the search index. Use: words, or the frame on screen, go through the same model; “more like this”, “For you” and duplicate clips otherwise start from saved entries. They are compared with every picture, giving the closest first, a feed, or groups of copies" width="100%">

- **Visual search:** describe it ("red dress"), find similar items, or get a feed like your favourites.
- **Duplicates:** videos you have more than once, and which copy to keep.

## Set up

Install, then open [Settings → Tools → StashNet](https://evolite.github.io/stashnet/tools/stashnet/) in Stash: it checks StashNet's health and has a button for each step left. **StashNet Playground**, next to it, runs every feature on your library.

Local and read-only: StashNet never changes your library and uploads nothing. Other plugins use it through the [Plugin API](https://evolite.github.io/stashnet/developers/plugin-api/), as [StashGifs](https://github.com/evolite/stashgifs) does.

[Quick start](https://evolite.github.io/stashnet/getting-started/tldr/) · [Requirements](https://evolite.github.io/stashnet/getting-started/requirements/) · [Linux](https://evolite.github.io/stashnet/getting-started/installation-linux/) · [Windows](https://evolite.github.io/stashnet/getting-started/installation-windows/) · [Mac](https://evolite.github.io/stashnet/getting-started/installation-mac/)

StashNet is [MIT licensed](LICENSE). The `buffalo_l` face model it uses through Immich is licensed separately, for non-commercial use only.
