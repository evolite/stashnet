<p align="center"><img src="docs/logo.svg" alt="StashNet" width="420"></p>

<p align="center">Machine-learning features for <a href="https://stashapp.cc">Stash</a>.<br><a href="https://immich.app">Immich</a> ML runs the models on your own GPU or CPU. StashNet does the rest: it learns your performers from the scenes you've added them to, indexes every marker, clip, image and scene, and gives other plugins the answers.</p>

<p align="center"><b><a href="https://evolite.github.io/stashnet/">Documentation</a></b></p>

## Who's on screen

<img src="docs/overview.svg" alt="Your library (through learning) and outside sources feed one people database; each image or clip is compared with it to give a suggestion" width="100%">

- **Performer identification:** send a frame, a scene or both, and get the faces in it with the best-matching performers.
- **Learns your performers by itself** from their profile pictures and the scenes and images you've already added them to.
- **External sources:** optionally also suggests StashDB and FansDB performers who aren't in your Stash yet, with the IDs to add them.

## Find things by how they look

<img src="docs/search.svg" alt="How the search index works. Build: markers, clips and images, and scenes from their sprite tiles, go through Immich ML's CLIP model, which describes each picture as numbers saved in the search index. Use: words, or the frame on screen, go through the same model; “more like this”, “For you” and duplicate clips otherwise start from saved entries. They are compared with every picture, giving the closest first, a feed, or groups of copies" width="100%">

- **Visual search:** find markers, images and scene moments by describing them ("red dress"), ask for more like the one you're watching, or get a feed of what looks like your favourites.
- **Duplicates:** tells plugins which clips, scenes and markers are in your library more than once, including shorter cuts, and which copy to keep.
## What StashNet provides

[Immich ML](https://github.com/immich-app/immich/pkgs/container/immich-machine-learning) runs the models; StashNet turns them into features for your Stash:

- **Reads your library smartly:** sprite tiles, marker previews, covers and frames across clips, so it rarely decodes video, and only reads what's new.
- **Learns your performers** from the scenes they're in, leaving out faces that don't fit, and joins them with StashDB and FansDB into one people database.
- **Matches across frames:** follows each face through a scene and scores it against every person.
- **Keeps a search index** and ranks it for words, "more like this" and "For you".
- **Finds duplicates** (clips, scenes, markers) by checking look-alikes frame by frame.
- **One API** for other plugins: [Plugin API 1](https://evolite.github.io/stashnet/developers/plugin-api/).
- **Local and read-only:** StashNet never changes your library, and nothing from it is uploaded. The only downloads are the models, numpy on the first run, and the face databases you turn on.

Used by [StashGifs](https://github.com/evolite/stashgifs).

**Set up:** install, then open **Settings → Tools → StashNet** in Stash. [The StashNet page](https://evolite.github.io/stashnet/using/stashnet-page/) checks your setup and has a button for each step that's left.

**Try it:** **Settings → Tools → StashNet playground** runs every feature on your library and shows the answer as pictures, JSON and code: [Playground](https://evolite.github.io/stashnet/using/playground/).

**Get started:** [Quick start](https://evolite.github.io/stashnet/getting-started/tldr/) · [Requirements](https://evolite.github.io/stashnet/getting-started/requirements/) · [Installation (Linux)](https://evolite.github.io/stashnet/getting-started/installation-linux/) · [Installation (Windows)](https://evolite.github.io/stashnet/getting-started/installation-windows/) · [Installation (Mac)](https://evolite.github.io/stashnet/getting-started/installation-mac/) · [Plugin API](https://evolite.github.io/stashnet/developers/plugin-api/)

StashNet is [MIT licensed](LICENSE). The `buffalo_l` face model it uses through Immich is licensed separately, for non-commercial use only.
