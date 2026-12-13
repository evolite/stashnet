<p align="center"><img src="docs/icon.svg" alt="" width="96"></p>

<h1 align="center">StashNet</h1>

<p align="center">A <a href="https://stashapp.cc">Stash</a> plugin that knows who's on screen, what's happening and what's written on it. On your own GPU or CPU.</p>

<p align="center"><b><a href="https://evolite.github.io/stashnet/">Documentation</a></b></p>

<img src="docs/readme.svg" alt="StashNet reads the scenes, clips and images in your Stash library and answers: who's that, where's the red dress, what else looks like this, and do I have this twice" width="100%">

## Why StashNet

- **It learns from your library.** It learns each performer's face from your own scenes, and each of your tags from the items you tagged, instead of a fixed list of tags or someone else's photos.
- **Everything stays on your computer.** Nothing is uploaded, no account, no subscription. Your library is never changed: StashNet suggests, you decide.
- **One plugin, one ML server, for everything.** Immich ML (which you may already run for photos) or [stashnet-ml](https://github.com/evolite/stashnet-ml) without Docker. A CPU is enough; NVIDIA, AMD, Intel and Apple GPUs make it faster.
- **Fast to keep up to date.** After the first run, updates only look at what's new or changed.
- **Other plugins build on it** through the [Plugin API](https://evolite.github.io/stashnet/developers/plugin-api/), as [StashGifs](https://github.com/evolite/stashgifs) does.

## What it does

StashNet enables three features for Stash through an [easy to use API](https://evolite.github.io/stashnet/developers/plugin-api/):

<img src="docs/features.svg" alt="StashNet enables three features for Stash: facial recognition names who's on screen, visual search finds a scene by describing it, and text reading (OCR) reads what's written on screen. All three are available through one easy to use API." width="100%">

1. **Facial Recognition: "Who's that?"** Pause on a face and it names the performer, right [83% of the time](https://evolite.github.io/stashnet/reference/accuracy/#thresholds).
2. **Visual Search: "Show me scenes on a beach, with a cap and glasses."** No tags needed, down to the moment in a scene. Searching one of your tags finds untagged items that look like it.
3. **Text Reading (OCR): "Which studio made this, and whose account is that?"** It reads watermarks, website addresses and handles on screen, and suggests a studio for scenes without one.

From the same index: **similar** scenes and moments, a feed **for you** from what you rate, and **duplicates** at any resolution, quality or length. Plugins built on it can answer more ([Endless Possibilities](https://evolite.github.io/stashnet/developers/ideas/)).

## Quick start

1. Run an ML server next to Stash: [Immich ML](https://github.com/immich-app/immich/tree/main/machine-learning) with Docker ([setup](https://evolite.github.io/stashnet/getting-started/installation-linux/)), or [stashnet-ml](https://github.com/evolite/stashnet-ml) without ([setup](https://evolite.github.io/stashnet/getting-started/installation-no-docker/)).
2. Stash → **Settings → Plugins → Available Plugins** → add `https://surging9143.codeberg.page/index.yml` and install **StashNet**.
3. Open **Settings → Tools → StashNet** and press the button on each row left to do.
4. Try it in **Settings → Tools → StashNet Playground**: who's on screen, search, similar, duplicates, For you, studios and text on screen, on your own library.

## Documentation

- [Quick start](https://evolite.github.io/stashnet/getting-started/tldr/) and [requirements](https://evolite.github.io/stashnet/getting-started/requirements/)
- Install on [Linux](https://evolite.github.io/stashnet/getting-started/installation-linux/), [Windows](https://evolite.github.io/stashnet/getting-started/installation-windows/), [Mac](https://evolite.github.io/stashnet/getting-started/installation-mac/) or [without Docker](https://evolite.github.io/stashnet/getting-started/installation-no-docker/)
- [Features](https://evolite.github.io/stashnet/features/performer-identification/): how each one works
- [Plugin API](https://evolite.github.io/stashnet/developers/plugin-api/): for plugin authors
- [Accuracy](https://evolite.github.io/stashnet/reference/accuracy/) and [troubleshooting](https://evolite.github.io/stashnet/reference/troubleshooting/)

## Licence

StashNet is [MIT](LICENSE) licensed. The `buffalo_l` face model it uses is licensed separately, for non-commercial use only. The PP-OCRv5 text model is Apache-2.0.
