# Quick start

## 1. Run Immich ML next to Stash

Copy the Docker Compose file or Podman Quadlet for your hardware (CPU, NVIDIA, AMD or Intel) from [Installation (Linux), step 1](installation-linux.md#1-run-immich-ml). On Windows or a Mac, follow [Installation (Windows)](installation-windows.md) or [Installation (Mac)](installation-mac.md).

No Docker? Use [stashnet-ml](installation-no-docker.md) instead.

A CPU is enough; a GPU is faster. An existing Immich ML container works too. See [System requirements](requirements.md).

## 2. Install the plugin

1. Stash → **Settings → Plugins → Available Plugins** → add source `https://surging9143.codeberg.page/index.yml`.
2. Install **StashNet**.
3. When the ML server runs at another address than `http://immich-ml:3003`, set **ML server address** in StashNet's settings.

## 3. Choose settings (Stash → Settings → Plugins → StashNet)

| Setting | Set it to |
|---|---|
| Auto-update | On, to keep faces, external sources and the search index up to date after every change. |
| Read text in frames (OCR) | On, to find scenes by words on screen and name studios in the text. Off by default. See [Text reading](../features/text-reading.md). |

Leave the rest at their defaults ([Configuration](configuration.md)).

## 4. Check health (Stash → Settings → Tools → StashNet)

Under **Face databases**, press **Add** next to StashDB (female) and FansDB (female) for suggestions of performers who aren't in your Stash. Each needs that site under **Settings → Metadata Providers**.

Under **How should StashNet learn faces?**, choose how much of your library is read: it shows the time and accuracy of each for your library ([Speed or accuracy](../features/face-learning.md#speed-or-accuracy)).

Work down [Tools → StashNet](../tools/stashnet.md) until no row you need says **Fix** or **Run**. The first updates take minutes on a GPU and hours on a CPU; later ones only read what's new.

## 5. Try it in the Playground (Stash → Settings → Tools → StashNet Playground)

Choose a test and press **Run**. See [Playground](../tools/playground.md).

## 6. Use it from StashGifs

In [StashGifs](https://github.com/evolite/stashgifs) settings, under **ML**, turn on **Suggest performers** and **Visual search**. It needs StashNet 0.15.0 or later and offers the update.

If something's wrong, see [Troubleshooting](../reference/troubleshooting.md).
