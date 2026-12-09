<p align="center"><img src="docs/logo.svg" alt="StashNet" width="420"></p>

<p align="center">A <a href="https://stashapp.cc">Stash</a> plugin that knows who is in the frame.<br>Faces are read on your own GPU; nothing leaves your network.</p>

<p align="center"><img src="docs/how-it-works.svg" alt="How a suggestion works" width="100%"></p>

[StashGifs](https://github.com/evolite/stashgifs) uses it for **AI performer suggestions**: click `?` on a post without a performer and get the likely names. Someone you don't have yet is added to Stash with one click.

## Setup

<img src="docs/setup.svg" alt="StashGifs walks you through setup" width="620">

Turn on *AI Performer Suggestions* in StashGifs: it installs StashNet and walks you through the rest. You only bring the [Immich ML](https://github.com/immich-app/immich/tree/main/machine-learning) container:

```sh
docker run -d --name immich-ml --network <stash network> \
  -v immich-ml-cache:/cache ghcr.io/immich-app/immich-machine-learning:release-rocm
```

| Hardware | Image tag | Container needs |
|---|---|---|
| AMD | `release-rocm` | `/dev/kfd`, `/dev/dri` |
| NVIDIA | `release-cuda` | NVIDIA container toolkit |
| Intel | `release-openvino` | `/dev/dri` |
| CPU | `release` | |

Without StashGifs: add the plugin source `https://surging9143.codeberg.page/index.yml` in Stash → Settings → Plugins, install **StashNet**, then run *Tasks → StashNet: Rebuild face gallery*.

## How it learns

- **Profile pictures first**, then frames from the scenes and images each performer is tagged in. A face is kept only when it fits the tagged performer better than anyone else, so co-stars aren't learned under the wrong name.
- **One database of people**: your performers, plus StashDB and FansDB performers whose faces are in `<stash config>/stashnet/external/`. Stash IDs link them, so everyone appears once. StashNet never changes your performers.
- **Incremental**: run *Rebuild face gallery* after adding performers; it only reads what's new.

## Settings

Stash → Settings → Plugins → StashNet, or the environment variable.

| Setting | Default | |
|---|---|---|
| Immich ML address · `FACE_ML_URL` | `http://immich-ml:3003` | |
| Match threshold · `FACE_MATCH_THRESHOLD` | `0.25` | `0.40` for fewer, surer names |
| Face model · `FACE_MODEL` | `buffalo_l` | or `buffalo_m`, `buffalo_s`, `antelopev2`; rebuild after |
| Rebuild workers · `FACE_WORKERS` | `3` | |
| Profile pictures only | off | |

<details>
<summary>More tuning</summary>

`FACE_MATCH_THRESHOLD_CLIP` 0.25 · `FACE_CLIP_FRAMES` 8 · `FACE_IDENTIFY_WORKERS` 7 · `FACE_ACCEPT_SOLO` 0.25 · `FACE_ACCEPT_MULTI` 0.30 · `FACE_MINE_SCENES` 8 · `FACE_MINE_IMAGES` 12 · `FACE_MINE_FRAMES` 4 · `FACE_MAX_PER_PERFORMER` 16 · `FACE_LEARN_MIN_HEIGHT` 90 px · `FACE_LEARN_MIN_SCORE` 0.8

</details>

<details>
<summary>Plugin interface</summary>

`runPluginOperation(plugin_id: "stashnet", args)`:
- `mode: health` → `{problem, ml_url, performers, faces, built_at, external, people, version}`
- `mode: identify` with `{image: base64 JPEG, exclude_ids, top_k, item?}` → faces with matches `{id, name, score, local, stash_ids, image_url, disambiguation}`
- `mode: refresh` rebuilds the gallery

</details>

## Good to know

- Data lives in `<stash config>/stashnet/`; numpy is installed there on first use (internet needed once).
- The first request downloads the models and, on a GPU, compiles them: a few minutes, once.
- The InsightFace `buffalo_l` model is for non-commercial use.

```sh
python3 tests/test_plugin.py && python3 tests/test_people.py   # tests
python3 tests/eval.py                                          # accuracy on your own library
```
