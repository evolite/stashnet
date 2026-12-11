<p align="center"><img src="docs/logo.svg" alt="StashNet" width="420"></p>

<p align="center">A <a href="https://stashapp.cc">Stash</a> backend plugin that answers "who is in this image / video / scene?" for other plugins.<br>Runs on your own GPU or CPU; nothing leaves your network.</p>

<p align="center"><b><a href="https://evolite.github.io/stashnet/">Documentation</a></b></p>

<img src="docs/overview.svg" alt="Your library (through learning) and outside sources feed one people database; each image or clip is compared with it to give a suggestion" width="100%">

- **Performer identification:** send a frame or a scene, get the faces in it with the best-matching performers.
- **Learns your performers itself** from their profile pictures and the scenes you've already tagged, and optionally from StashDB and FansDB.
- **Visual search:** find markers, images and scene moments by describing them ("red dress"), or ask for more like the one you're watching.
- **Duplicate clips:** tells plugins which clips are in your library more than once, including shorter cuts.
- **Read-only:** it never changes your library. Machine learning runs through [Immich ML](https://github.com/immich-app/immich/pkgs/container/immich-machine-learning).

Used by [StashGifs](https://github.com/evolite/stashgifs).

**Get started:** [TL;DR](https://evolite.github.io/stashnet/getting-started/tldr/) · [Installation](https://evolite.github.io/stashnet/getting-started/installation/) · [Plugin API](https://evolite.github.io/stashnet/developers/plugin-api/)

StashNet is [MIT licensed](LICENSE). The `buffalo_l` face model it uses through Immich is licensed separately, for non-commercial use only.
