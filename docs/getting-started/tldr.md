# TL;DR

## 1. Run Immich ML next to Stash

```sh
docker run -d --name immich-ml --network <stash network> \
  -v immich-ml-cache:/cache ghcr.io/immich-app/immich-machine-learning:release
```

- Tag `release` is CPU. GPU: `release-cuda`, `release-rocm` or `release-openvino`, with the device passed in ([Immich's guide](https://docs.immich.app/features/ml-hardware-acceleration/)).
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
- **Thumbnails for images**
- **Scene covers**
- **Marker screenshots**, if you use markers

Tick the same options under **Scan** so new files get them too. Why each one matters: [Your Stash library](stash-library.md).

## 5. Run the StashNet tasks (Stash → Settings → Tasks)

| Task | When | First run |
|---|---|---|
| **StashNet: Update face gallery** | Now, then after adding performers (or let auto-update do it) | Minutes on a GPU, hours on a CPU |
| **StashNet: Update search index** | For visual search and duplicate clips; again after adding content | ~16 min on a GPU for 80,000 pictures, plus decoding frames of every marker and clip: can be hours on a large library. The duplicate clip check adds about a quarter of an hour for 4,000 look-alike clips |

Later runs only read what's new or changed.

## 6. Use it from StashGifs

In [StashGifs](https://github.com/evolite/stashgifs) settings, under **ML**, turn on **Suggest performers** and **Visual search**. The status line under each toggle says what's still missing.

## If something's wrong

Any plugin calling `health` gets `problem: null` when everything is ready. Otherwise see [Troubleshooting](../reference/troubleshooting.md).
