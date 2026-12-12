<p align="center"><img src="docs/icon.svg" alt="" width="96"></p>

<h1 align="center">StashNet</h1>

<p align="center">A <a href="https://stashapp.cc">Stash</a> plugin that knows who's on screen and what's happening. On your own GPU or CPU.</p>

<p align="center"><b><a href="https://evolite.github.io/stashnet/">Documentation</a></b></p>

<img src="docs/readme.svg" alt="StashNet reads the scenes, clips and images in your Stash library, then names who is on screen, finds the moment in a scene that matches a description, and finds videos you have twice" width="100%">

## What it does

StashNet answers questions about your library, like:

- **"Who's that?"** The performers in a frame or scene, learned from the ones you've added, including StashDB and FansDB performers who aren't in your Stash yet.
- **"Who else is in this scene?"** Co-stars you haven't added yet.
- **"Where's the one with the red dress?"** Describe it and find the moment, no tags needed.
- **"What else looks like this?"** Similar markers, images and moments.
- **"What should I watch next?"** A feed of what looks like your favourites, new every time.
- **"Do I have this twice?"** Videos you have more than once, at any quality, and which copy to keep.
- **"Which scene is this clip cut from?"** And the second it starts.

Plugins built on it can answer more ([Endless Possibilities](https://evolite.github.io/stashnet/developers/ideas/)):

- **"Is that really her?"** Performers on a scene whose face never shows up in it.
- **"Where did this GIF come from?"** The scene and the second, from a screenshot.
- **"Which studio made this?"** The studio its look-alikes share.
- **"Is this tag right?"** Items with a tag they don't look like.

Other plugins can ask it too, through the [Plugin API](https://evolite.github.io/stashnet/developers/plugin-api/), as [StashGifs](https://github.com/evolite/stashgifs) does. It runs on your own computer, uploads nothing and never changes your library.

## Quick start

1. Run an ML server next to Stash: [Immich ML](https://github.com/immich-app/immich/tree/main/machine-learning) with Docker ([setup](https://evolite.github.io/stashnet/getting-started/installation-linux/)), or [stashnet-ml](https://github.com/evolite/stashnet-ml) without ([setup](https://evolite.github.io/stashnet/getting-started/installation-no-docker/)).
2. Stash → **Settings → Plugins → Available Plugins** → add `https://surging9143.codeberg.page/index.yml` and install **StashNet**.
3. Open **Settings → Tools → StashNet** and press the button on each row left to do.
4. Try it in **Settings → Tools → StashNet Playground**: who's on screen, search, similar, duplicates and For you, on your own library.

## Documentation

- [Quick start](https://evolite.github.io/stashnet/getting-started/tldr/) and [requirements](https://evolite.github.io/stashnet/getting-started/requirements/)
- Install on [Linux](https://evolite.github.io/stashnet/getting-started/installation-linux/), [Windows](https://evolite.github.io/stashnet/getting-started/installation-windows/), [Mac](https://evolite.github.io/stashnet/getting-started/installation-mac/) or [without Docker](https://evolite.github.io/stashnet/getting-started/installation-no-docker/)
- [Features](https://evolite.github.io/stashnet/features/performer-identification/): how each one works
- [Plugin API](https://evolite.github.io/stashnet/developers/plugin-api/): for plugin authors
- [Accuracy](https://evolite.github.io/stashnet/reference/accuracy/) and [troubleshooting](https://evolite.github.io/stashnet/reference/troubleshooting/)

## Licence

StashNet is [MIT](LICENSE) licensed. The `buffalo_l` face model it uses is licensed separately, for non-commercial use only.
