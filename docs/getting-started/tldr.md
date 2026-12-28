# Quick start

Five steps from nothing to suggestions. Each one links to the full page if you need more.

## 1. Run an ML server

StashNet sends pictures to an ML server next to Stash. A CPU is enough; a GPU is faster.

=== "Linux"

    Copy the Compose file or Quadlet for your hardware (CPU, NVIDIA, AMD or Intel) from [Installation](installation.md#1-run-an-ml-server) and start it.

=== "Windows"

    Follow [Installation](installation.md#1-run-an-ml-server), **Windows** tab: WSL 2, Docker Desktop and one Compose file.

=== "Mac"

    Follow [Installation](installation.md#1-run-an-ml-server), **Mac** tab: Immich ML in Docker, or stashnet-ml natively.

=== "No Docker"

    Install stashnet-ml ([Installation](installation.md#1-run-an-ml-server), **Without Docker** tab), the ML server without containers.

## 2. Install the plugin

In Stash, open **Settings → Plugins → Available Plugins**, add this source and install **StashNet**:

```text
https://evolite.github.io/stash-index/index.yml
```

Stash in Docker or Podman? Turn on its container's init (`init: true`, `--init` or `RunInit=true`), or finished ffmpeg processes pile up ([why](installation.md#2-install-the-plugin)).

## 3. Choose features

Open **Settings → Tools → StashNet**:

- Under **Features**, open **Performers**, **Visual search** and **Text reading**, and click a choice for each.
- Under **General → Settings**, set the **ML server address** if it isn't `http://immich-ml:3003`, press **Test**, then **Save**.
- Turn on **Auto-update** there too, to keep everything up to date after every change.

!!! tip "On a NAS or a CPU"
    For performers, pick **Low**: it reads what Stash generated, not your video files. For visual search, pick **Low** on a NAS and **Medium** on a CPU.

## 4. Work down the page

Work through each row with an orange **Fix** or **Run** icon on the same page, top to bottom, with the button on that row. You're done when nothing you need shows either.

The first update takes minutes on a GPU and hours on a CPU. Later ones read only what's new.

## 5. Try it

- **Settings → Tools → StashNet Playground**: choose a test and press **Run**.
- [StashGifs](https://github.com/evolite/stashgifs): turn on the features under **ML** in its settings.

!!! question "Stuck?"
    See [Troubleshooting](../reference/troubleshooting.md), or [Configuration](configuration.md) for every setting.
