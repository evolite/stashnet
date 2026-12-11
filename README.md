<p align="center"><img src="docs/logo.svg" alt="StashNet" width="420"></p>

<p align="center">A <a href="https://stashapp.cc">Stash</a> backend plugin that tells other plugins who is in an image, video or scene, and finds things by what they look like.<br>Runs on your own GPU or CPU; nothing leaves your network.</p>

<p align="center"><b><a href="https://evolite.github.io/stashnet/">Documentation</a></b></p>

<img src="docs/overview.svg" alt="Your library (through learning) and outside sources feed one people database; each image or clip is compared with it to give a suggestion" width="100%">

- **Performer identification:** send a frame, a scene or both, and get the faces in it with the best-matching performers.
- **Learns your performers by itself** from their profile pictures and the scenes and images you've already tagged them in.
- **External sources:** optionally also suggests StashDB and FansDB performers who aren't in your Stash yet, with the IDs to add them.
- **Visual search:** find markers, images and scene moments by describing them ("red dress"), ask for more like the one you're watching, or get a feed of what looks like your favourites.
- **Duplicate clips:** tells plugins which clips are in your library more than once, including shorter cuts, and which copy to keep.
- **Read-only:** it never changes your library. Machine learning runs in an [Immich ML](https://github.com/immich-app/immich/pkgs/container/immich-machine-learning) container.

Used by [StashGifs](https://github.com/evolite/stashgifs).

**Get started:** [TL;DR](https://evolite.github.io/stashnet/getting-started/tldr/) · [Requirements](https://evolite.github.io/stashnet/getting-started/requirements/) · [Installation](https://evolite.github.io/stashnet/getting-started/installation/) · [Plugin API](https://evolite.github.io/stashnet/developers/plugin-api/)

StashNet is [MIT licensed](LICENSE). The `buffalo_l` face model it uses through Immich is licensed separately, for non-commercial use only.
