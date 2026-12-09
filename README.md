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

**Interface** (`runPluginOperation(plugin_id: "stashnet", args)`): `mode: health` reports `{problem, ml_url, performers, faces, built_at, external, version}`; `mode: identify` takes `{image: base64 JPEG, exclude_ids, top_k, item?}` and returns faces with matches; `mode: refresh` rebuilds the gallery.

## Crawler (optional): faces from StashDB and FansDB

`crawler/crawler.py` slowly learns the faces of every **female performer on StashDB and FansDB**, so suggestions can name performers you don't have yet. For each performer, most popular first, it learns her profile photo and up to 2 scene covers; a cover face is kept only when it matches her profile face better than every other face on that cover, so male co-stars are never learned. Faces go into `<stash config>/stashnet/external/<site>/`, where the plugin reads them. Performers you already have in Stash are linked through `links.json`, refreshed hourly, so they aren't suggested twice.

Requirements: Immich ML reachable from where the crawler runs (default `http://127.0.0.1:3003`), Stash's `config.yml` with API keys for the sites under *Stash-box endpoints*, Python 3.12+.

```sh
python3 -m venv .venv && .venv/bin/pip install -r crawler/requirements.txt
.venv/bin/python crawler/crawler.py run      # runs until stopped; resumes where it left off
.venv/bin/python crawler/crawler.py status   # progress per site
```

| Env | Default | |
|---|---|---|
| `STASH_CONFIG` | `~/Services/containers/data/stash/config.yml` | stash-box endpoints, keys, Stash API key |
| `STASH_URL` | `http://localhost:9999` | for linking to your performers |
| `FACE_ML_URL` | `http://127.0.0.1:3003` | Immich ML |
| `FACE_DB` | `~/Services/containers/data/stash/stashnet` | StashNet data folder |
| `SITES` | `stashdb.org,fansdb.cc` | hosts to crawl (others in config.yml are ignored) |
| `RPS` | `1` | requests per second per site (API calls and images together) |
| `COVERS` | `2` | scene covers per performer |
| `GENDER` | `FEMALE` | stash-box gender filter |
| `FACE_MODEL` | `buffalo_l` | must match the plugin |

Each site gets at most `RPS` requests per second, and the crawler stays under Stash's `maxrequestsperminute` for that site if set; it honours 429/`Retry-After`, backs off on errors, fetches images at a reduced size where the site supports it, and sends the API key only to the site's GraphQL endpoint. At 1 request/s, StashDB (about 71k performers) takes roughly 3 days and FansDB (about 13k) about half a day; after a full pass it checks daily for new performers.

## Tests

```sh
python3 tests/test_plugin.py
.venv/bin/python tests/test_external.py
.venv/bin/python tests/test_crawler.py
```
