# Quick start

## 1. Run Immich ML next to Stash

Copy the Docker Compose file or Podman Quadlet for your hardware (CPU, NVIDIA, AMD or Intel) from [Installation (Linux), step 1](installation-linux.md#1-run-immich-ml). On Windows or a Mac, follow [Installation (Windows)](installation-windows.md) or [Installation (Mac)](installation-mac.md).

No Docker? Use [stashnet-ml](installation-no-docker.md) instead.

A CPU is enough; a GPU is faster. An existing Immich ML container works too. See [System requirements](requirements.md).

## 2. Install the plugin

1. Stash → **Settings → Plugins → Available Plugins** → add source `https://surging9143.codeberg.page/index.yml`.
2. Install **StashNet**.

## 3. Choose features (Stash → Settings → Tools → StashNet)

Under **What should StashNet do?**, choose **Faces**, **Visual search** and **Text reading**. Bars under the choices compare how good each is and how long its first update takes; one that's off reads nothing. On a NAS or a CPU, choose **One scene per performer** for faces: it reads what Stash generated, not your video files. For visual search, choose **Fewer frames** on a CPU and **Quick** on a NAS ([Speed or accuracy](../features/face-learning.md#speed-or-accuracy), [Speed or quality](../features/content-indexing.md#speed-or-quality)).

Under **General**, set the **ML server address** when it isn't `http://immich-ml:3003` (**Test** checks it), and turn on **Auto-update** to keep everything up to date after every change. The rest can stay as it is ([Configuration](configuration.md)).

## 4. Work down the page

Under **Face databases**, press **Add** next to the StashDB and FansDB databases you collect (female, male, other genders) for suggestions of performers who aren't in your Stash. Each needs that site under **Settings → Metadata Providers**.

Work down [Tools → StashNet](../tools/stashnet.md) until no row you need says **Fix** or **Run**. The first updates take minutes on a GPU and hours on a CPU; later ones only read what's new.

## 5. Try it in the Playground (Stash → Settings → Tools → StashNet Playground)

Choose a test and press **Run**. See [Playground](../tools/playground.md).

## 6. Use it from StashGifs

In [StashGifs](https://github.com/evolite/stashgifs) settings, under **ML**, turn on **Suggest performers** and **Visual search**. It needs StashNet 0.15.0 or later and offers the update.

If something's wrong, see [Troubleshooting](../reference/troubleshooting.md).
