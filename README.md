# StashNet

A [Stash](https://stashapp.cc) plugin that recognises performers' faces. Face detection and embeddings run in an [Immich machine-learning](https://github.com/immich-app/immich/tree/main/machine-learning) container on your own GPU (or CPU); nothing leaves your network.

[StashGifs](https://github.com/evolite/stashgifs) uses it for *AI performer suggestions*: when a post has no performer, it suggests who is in the frame.

## Install

Add the plugin source `https://surging9143.codeberg.page/index.yml` in Stash → Settings → Plugins (the same source as StashGifs) and install **StashNet**. Your faces are kept in `<stash config>/stashnet/`; a gallery built by older StashGifs versions (`stashgifs-faces/`) is moved there on first use.

## Plugin

**Requirements**

1. **Python 3 in Stash.** The official `stashapp/stash` Docker image already has it. The plugin uses only the standard library (numpy is installed into its data folder automatically when crawled StashDB/FansDB faces exist).
2. **An [Immich machine-learning](https://github.com/immich-app/immich/tree/main/machine-learning) container** that Stash can reach. Pick the image tag for your hardware:

   | Hardware | Image tag | Container needs |
   |---|---|---|
   | AMD GPU | `release-rocm` | `/dev/kfd` and `/dev/dri` |
   | NVIDIA GPU | `release-cuda` | NVIDIA container toolkit |
   | Intel GPU | `release-openvino` | `/dev/dri` |
   | CPU only | `release` | - |

   ```sh
   docker run -d --name immich-ml --network <stash network> \
     -v immich-ml-cache:/cache ghcr.io/immich-app/immich-machine-learning:release-rocm
   ```
   The first face request downloads the models and, on a GPU, compiles them. That can take a couple of minutes, once.
3. **Tell StashNet where it is**, if it isn't at `http://immich-ml:3003`: Stash → Settings → Plugins → StashNet → *Immich ML address* (or `FACE_ML_URL` in the Stash container's environment).

**Setup**: install StashNet, then run Stash → Settings → Tasks → *StashNet: Rebuild face gallery*. In StashGifs, turn on *AI Performer Suggestions*: its status line checks each step (plugin, Immich, gallery) and can start the rebuild too. Rebuild after adding performers or changing profile pictures; later rebuilds only look at new content.

**Where the faces come from**: first each performer's profile picture. The rebuild then also learns faces from frames of the scenes and images a performer is tagged in. Scenes are read from Stash's own cover and marker screenshots first; video is decoded (keyframes only) just for the frames still missing. Tagging already says who is in them, so a face only has to resemble the tagged performer (`FACE_ACCEPT_SOLO`, default 0.25; `FACE_ACCEPT_MULTI`, 0.30, when several performers are tagged). It's still skipped when it resembles another tagged performer, or an untagged known performer clearly better, so co-stars aren't learned under the wrong name. Small profile pictures are enlarged before detection. Performers without a usable profile picture are learned from their solo scenes and clips when the same face appears in at least three frames. When the learning rules change, the next rebuild looks at everything again. The first rebuild can take a while; later ones only look at new content.

**Tuning**: the plugin settings cover the Immich address, match threshold, face model, rebuild workers and a profile-pictures-only switch; they override the environment variables below. Suggestions compare faces with each performer's average face; for a video the plugin also reads frames spread over the clip (`FACE_CLIP_FRAMES`, 8) and averages them. `FACE_MATCH_THRESHOLD` (single frame) and `FACE_MATCH_THRESHOLD_CLIP` (averaged frames), both `0.25` by default: raise them (for example to `0.40` and `0.35`) for fewer, surer suggestions. `FACE_MODEL` (default `buffalo_l`; also `buffalo_m`, `buffalo_s`, `antelopev2`). Changing the model empties the gallery until you rebuild it. `FACE_MINE_SCENES` (8), `FACE_MINE_IMAGES` (12), `FACE_MINE_FRAMES` (4, frames per scene or clip), `FACE_MAX_PER_PERFORMER` (16) and `FACE_WORKERS` (3) control how much the rebuild learns; `FACE_LEARN_MIN_HEIGHT` (90 px) and `FACE_LEARN_MIN_SCORE` (0.8) keep small or doubtful faces out.

The face model (InsightFace `buffalo_l`) is licensed for non-commercial use.

**Interface** (`runPluginOperation(plugin_id: "stashnet", args)`): `mode: health` reports `{problem, ml_url, performers, faces, built_at, external, people, version}`; `mode: identify` takes `{image: base64 JPEG, exclude_ids, top_k, item?}` and returns matches `{id, name, score, local, stash_ids, image_url, disambiguation}`; `mode: refresh` rebuilds the gallery.

## One database of people (optional: StashDB and FansDB)

StashNet matches against one database of people: your Stash performers plus everyone [stashnet-crawler](https://github.com/evolite/stashnet-crawler) learned from StashDB and FansDB. That's a separate, standalone program that writes into `<stash config>/stashnet/external/`. Each person appears once:
- **Your Stash links:** a performer whose Stash IDs point to a StashDB/FansDB entry is that entry. Her crawled photos and covers count towards her average face.
- **Name joins:** an unlinked entry joins your performer, or a StashDB entry joins a FansDB entry, when the name or an alias matches and the faces agree at the match threshold.
- **Never written back:** StashNet doesn't write Stash IDs into your performers.

The database (`<stash config>/stashnet/index/`) is rebuilt by *Rebuild face gallery*, and on use when the crawler has added people in the last hour. Everyone is matched the same way, with one threshold. Picking someone you don't have yet in StashGifs creates them in Stash with their Stash IDs and picture.

numpy is needed for the database. It's installed into `<stash config>/stashnet/pylib/<python>-<platform>/` on first use, so it needs internet once. Without it, StashNet matches your own performers only.

## Tests

```sh
python3 tests/test_plugin.py
python3 tests/test_people.py     # needs numpy
python3 tests/eval.py            # accuracy on your own library: needs Stash, Immich ML and numpy
```
