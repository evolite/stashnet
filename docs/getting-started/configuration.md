# Configuration

Every setting is on [the StashNet page](../features/stashnet-page.md), next to what it changes. Changes save as you click; the address saves with **Save**.

## Features

Choose these first. A feature that's off reads nothing and loads no model. The bars beside each choice compare quality and first-update time.

| Feature | Choices | Plugin setting |
|---|---|---|
| Performers | **Off**, **Indexes only** (reads nothing, suggests from the performer indexes you add), **Low** (one scene per performer), **Medium** (all their scenes and images, from Stash's previews), **High** (the same, from your files). See [Speed or accuracy](../features/performers.md#speed-or-accuracy). | `faceLearning`: `off`, `databases`, `one`, `previews` or `all` |
| Visual search | **Off**, **Low**, **Medium** or **High**. See [Speed or quality](../features/content-indexing.md#speed-or-quality). | `visualSearch`: `false`, `quick`, `fewer` or `all` (`true` is `all`) |
| Text reading | **Off**, **Low** (previews) or **High** (your files). Runs as its own task, **Read text**, with or without Visual search. On an AMD GPU (ROCm) the OCR model takes about 3 GB. See [Previews or files](../features/text-reading.md#previews-or-files). | `readText`: `false`, `previews` or `files` (`true` is `files`) |

An existing library keeps what it had: learned performers count as **High**, a search index as **High**.

## Settings

| Setting | Where | Default | What it does |
|---|---|---|---|
| ML server address | General | `http://immich-ml:3003` | Immich ML or stashnet-ml. **Test** checks an address before you save it. On Windows and Mac, use `http://localhost:3003`. |
| Auto-update | General | off | Runs the updates of the features that are on after you add or edit performers, scenes, images or markers, and once a day for new performer indexes, each only once you've run it yourself. See [performer suggestions](../features/performers.md#auto-update). |
| Index | Features → Visual search | Scenes, Markers and Images | What the search index holds. A type taken out is dropped at the next update, and isn't searched or compared for duplicates. See [What it indexes](../features/content-indexing.md#what-it-indexes). Plugin setting `searchTypes`: a comma list of `scene`, `marker` and `image`; empty means all. |
| Learn your tags | Features → Visual search, under Also | on | Learns a search query for each of your tags at every **Update search index** that changed something, in a few seconds. Off, a search for a tag's name looks for what the words mean. See [Your tags](../features/visual-search.md#your-tags). Plugin setting `learnTags`: `true` or `false`. |
| Workers | General | Auto: half the CPU cores Stash can use (in Docker, within its CPU limit) | Items read at once during updates, and the CPU cores a search uses (at most 4), so it never takes every core from Stash. See [Performance](../reference/performance.md). |
| Match threshold | Performers → Suggestions | More names (`0.25`) | **More names** or **Surer names** (`0.35`). A value set by hand shows as **Custom**. See [Choosing a match threshold](#choosing-a-match-threshold). |
| Suggest genders | Performers → Suggestions | everyone | Only suggest the genders ticked. People whose gender isn't known are always suggested. |

- Performer indexes: **Performers → Indexes** on the StashNet page.
- The models are fixed: `buffalo_l` (performers, and every performer index), `ViT-B-16-SigLIP-384__webli` (visual search, [The model](../features/content-indexing.md#the-model)) and `PP-OCRv5_mobile` (text reading).

### Model licences

The ML server downloads the models; StashNet doesn't ship them.

| Model | Used for | From | Licence |
|---|---|---|---|
| `buffalo_l` | Performers | [insightface](https://github.com/deepinsight/insightface) | **Non-commercial use only** |
| `ViT-B-16-SigLIP-384__webli` | Visual search | SigLIP by Google ([big_vision](https://github.com/google-research/big_vision)), via [open_clip](https://github.com/mlfoundations/open_clip) | [Apache-2.0](https://www.apache.org/licenses/LICENSE-2.0) |
| `PP-OCRv5_mobile` | Text reading | [PaddleOCR](https://github.com/PaddlePaddle/PaddleOCR) | [Apache-2.0](https://www.apache.org/licenses/LICENSE-2.0) |

- The ONNX files are Immich's exports (performers, search) and RapidOCR's (text).
- Apache-2.0 allows any use, commercial included, if the licence and notices go with copies you pass on.

## Choosing a match threshold

- **More names** (`0.25`, the default) finds the right performer about 9 times in 10.
- **Surer names** (`0.35`) puts fewer wrong performers on top: use it when suggestions are applied automatically.

See [Accuracy](../reference/accuracy.md#thresholds).

## Environment variables

Set in Stash's environment. A choice made on the StashNet page wins.

| Variable | Setting |
|---|---|
| `FACE_ML_URL` | ML server address |
| `FACE_MATCH_THRESHOLD` | Match threshold |
| `FACE_SUGGEST_GENDERS` | Suggest genders, comma-separated: `FEMALE`, `MALE`, `TRANSGENDER_FEMALE`, `TRANSGENDER_MALE`, `INTERSEX`, `NON_BINARY` |
| `FACE_LEARNING` | Performers (`off`, `databases` (Indexes only), `one` (Low), `previews` (Medium) or `all` (High)) |
| `FACE_WORKERS` | Workers |
| `FACE_AUTO_UPDATE` | Auto-update (`true`) |
| `FACE_SEARCH_TYPES` | Index: `scene`, `marker` and `image`, comma-separated (all by default) |
| `FACE_LEARN_TAGS` | Learn your tags (`false` turns it off) |
| `FACE_READ_TEXT` | Text reading: `files` (or `true`) or `previews` |
| `FACE_TEXT_MAX_MINUTES` | Text reading's longest scene or clip, in minutes (`0`, the default, reads all) |
| `FACE_CLIP_FRAMES` | Frames read per clip when identifying (default `8`) |
| `SEARCH_ML_REQUESTS` | Pictures sent to the ML server at once during *Update search index* and *Read text* (default `4`) |
