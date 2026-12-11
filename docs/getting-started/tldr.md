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

## 4. Generate Stash's pictures (Stash → Settings → Tasks → Generate)

StashNet reads the pictures Stash already makes instead of decoding video. Run **Generate** with:

- **Scrubber sprites** (the important one: visual search reads each scene from its sprite)
- **Scene covers**
- **Image thumbnails**
- **Markers** with **Marker screenshots**, if you use markers

Tick the same options under **Scan** so new files get them too. Why each one matters: [Your Stash library](stash-library.md).

## 5. Run the StashNet tasks (Stash → Settings → Tasks)

| Task | What for | First run |
|---|---|---|
| **StashNet: Update face gallery** | Performer suggestions. Run it now, then let auto-update keep it current. | Minutes on a GPU, hours on a CPU. |
| **StashNet: Update search index** | Visual search and duplicate clips. Run it again after adding content. | Can be hours on a large library: ffmpeg reads frames from every marker and clip. |

Later runs only read what's new or changed.

## 6. Use it from StashGifs

In [StashGifs](https://github.com/evolite/stashgifs) settings, under **ML**, turn on **Suggest performers** and **Visual search**. The status line under each toggle says what's still missing.

## If something's wrong

Any plugin calling `health` gets `problem: null` when everything is ready. Otherwise see [Troubleshooting](../reference/troubleshooting.md).
