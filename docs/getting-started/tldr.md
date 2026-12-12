# Quick start

## 1. Run Immich ML next to Stash

Copy the Docker Compose file or Podman Quadlet for your hardware (CPU, NVIDIA, AMD or Intel) from [Installation (Linux), step 1](installation-linux.md#1-run-immich-ml). On Windows or a Mac, follow [Installation (Windows)](installation-windows.md) or [Installation (Mac)](installation-mac.md).

- A CPU is enough; a GPU makes the first update faster.
- An existing Immich ML container works too.
- Sizes and memory: [System requirements](requirements.md).

## 2. Install the plugin

1. Stash → **Settings → Plugins → Available Plugins** → add source `https://surging9143.codeberg.page/index.yml`.
2. Install **StashNet**.
3. When Immich ML runs at another address than `http://immich-ml:3003`, set **Immich ML address** in StashNet's settings.

## 3. Choose settings (Stash → Settings → Plugins → StashNet)

| Setting | Set it to |
|---|---|
| Fetch external sources: StashDB / FansDB | On, for suggestions of people who aren't in your Stash. Needs that site under **Metadata Providers**. |
| Auto-update every N hours | `24`, to keep faces and external sources up to date. |

Leave the rest at their defaults. See [Configuration](configuration.md).

## 4. Open the StashNet page (Stash → Settings → Tools → StashNet)

Work down [the StashNet page](../using/stashnet-page.md) until no row you care about says **Fix** or **Run**. It checks Immich ML, generates the pictures StashNet reads, and starts both StashNet tasks.

The first **Update faces** takes minutes on a GPU and hours on a CPU. The first **Update index** can take hours on a large library. Later runs only read what's new or changed.

## 5. Try it in the Playground (Stash → Settings → Tools → StashNet playground)

Choose a test, press **Run**, and see what StashNet finds in your library. See [Playground](../using/playground.md).

## 6. Use it from StashGifs

In [StashGifs](https://github.com/evolite/stashgifs) settings, under **ML**, turn on **Suggest performers** and **Visual search**. StashGifs needs StashNet 0.15.0 or later and offers the update itself. The status line at the top of that page says what's still to do.

If something's wrong, see [Troubleshooting](../reference/troubleshooting.md).
