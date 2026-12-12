# TL;DR

## 1. Run Immich ML next to Stash

Copy the Docker Compose file or Podman Quadlet for your hardware (CPU, NVIDIA, AMD or Intel) from [Installation (Linux), step 1](installation-linux.md#1-run-immich-ml). On Windows, use the [Installation (Windows)](installation-windows.md) or [Installation (Mac)](installation-mac.md) guide instead.

- CPU only works; a GPU mostly speeds up the first update.
- An existing Immich ML container works too.
- Sizes and memory: [System requirements](requirements.md).

## 2. Install the plugin

1. Stash → **Settings → Plugins → Available Plugins** → add source `https://surging9143.codeberg.page/index.yml`.
2. Install **StashNet**.
3. If Immich ML isn't at `http://immich-ml:3003`, set **Immich ML address** in StashNet's settings.

## 3. Set it up (Stash → Settings → Plugins → StashNet)

| Setting | Set it to |
|---|---|
| Fetch external sources: StashDB / FansDB | On, to get suggestions for people not in your Stash. Needs that site under **Metadata Providers**. |
| Auto-update every N hours | `24`, to keep faces and external sources up to date. |

Everything else: leave the defaults. See [Configuration](configuration.md).

## 4. Open the StashNet page (Stash → Settings → Tools → StashNet)

Open [localhost:9999/plugins/stashnet](http://localhost:9999/plugins/stashnet) (use your own Stash address if it differs). Work down the page until no row you care about says **Fix** or **Run**. It checks Immich ML, has buttons to generate the pictures Stash needs to make, and starts both StashNet tasks. [Troubleshooting](../reference/troubleshooting.md#the-stashnet-page) explains every row.

The first **Update faces** takes minutes on a GPU and hours on a CPU. The first **Update index** can take hours on a large library. Later runs only read what's new or changed.

## 5. Use it from StashGifs

In [StashGifs](https://github.com/evolite/stashgifs) settings, under **ML**, turn on **Suggest performers** and **Visual search**. The status line at the top of that page says what's still missing.

## If something's wrong

See [Troubleshooting](../reference/troubleshooting.md).
