<p align="center"><img src="docs/icon.svg" alt="" width="96"></p>

<h1 align="center">StashNet</h1>

<p align="center">A <a href="https://stashapp.cc">Stash</a> plugin that knows who's on screen and what's happening. On your own GPU or CPU.</p>

<p align="center"><b><a href="https://evolite.github.io/stashnet/">Documentation</a></b></p>

<img src="docs/readme.svg" alt="StashNet reads the scenes, clips and images in your Stash library and answers: who's that, where's the red dress, what else looks like this, and do I have this twice" width="100%">

## What it does

StashNet answers questions and delivers information about your library, like:

- **"Who's that?"**
- **"Who else is in this scene?"**
- **"Show me more like this scene."**
    - **"Show me all scenes and images with high heels, on a beach, or snowboarding."**
    - **"Show me scenes where performers wear a cap and glasses."** No tags needed.
- **"What should I watch next?"**
- **"Do I have a longer version of this clip?"**
- **"Which scene is this clip cut from?"**

Plugins built on it can answer more ([Endless Possibilities](https://evolite.github.io/stashnet/developers/ideas/)).

Other plugins use it through the [Plugin API](https://evolite.github.io/stashnet/developers/plugin-api/), as [StashGifs](https://github.com/evolite/stashgifs) does. It runs on your own computer, uploads nothing and never changes your library. If you turn it on, AI apps such as Claude Desktop can use it too, [through MCP](https://evolite.github.io/stashnet/tools/mcp/); a cloud model then sees what StashNet finds for it.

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
- [AI apps (MCP)](https://evolite.github.io/stashnet/tools/mcp/): Claude Desktop, Claude Code or a local model
- [Accuracy](https://evolite.github.io/stashnet/reference/accuracy/) and [troubleshooting](https://evolite.github.io/stashnet/reference/troubleshooting/)

## Licence

StashNet is [MIT](LICENSE) licensed. The `buffalo_l` face model it uses is licensed separately, for non-commercial use only.
