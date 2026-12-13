# Configuration

Everything is set in [Tools → StashNet](../tools/stashnet.md), next to what it changes. Stash's own **Settings → Plugins → StashNet** has nothing to set. Changes save as you click them; the address saves with **Save**.

## Features

Chosen first, under **Features** at the top of the page. A feature that's off reads nothing, loads no model and has no column on the page. Bars under the choices compare how good each is and how long its first update takes.

| Feature | Choices | Plugin setting |
|---|---|---|
| Faces | **Off**, **Face indexes only** (reads nothing, suggests from the face indexes you add), **One scene per performer**, **All scenes and images** (from Stash's previews), **All, full size** (from your files). See [Speed or accuracy](../features/face-learning.md#speed-or-accuracy). | `faceLearning`: `off`, `databases`, `one`, `previews` or `all` |
| Visual search | **Off**, **Quick**, **Fewer frames** or **All frames**. See [Speed or quality](../features/content-indexing.md#speed-or-quality). | `visualSearch`: `false`, `quick`, `fewer` or `all` (`true` is `all`) |
| Text reading | **Off**, **Previews** or **Full size**; read by its own task, **Read text**, with or without Visual search. On an AMD GPU (ROCm) the OCR model takes about 3 GB. See [Previews or files](../features/text-reading.md#previews-or-files). | `readText`: `false`, `previews` or `files` (`true` is `files`) |

Until a feature is chosen it reads nothing. A library from before 0.18.0 starts with what it had: faces learned count as **All, full size**, which reads the files as before, a search index as **All frames**, and Text reading as it was.

## Settings

| Setting | Where | Default | What it does |
|---|---|---|---|
| ML server address | General | `http://immich-ml:3003` | Immich ML or stashnet-ml. **Test** checks an address before you save it. On Windows and Mac, use `http://localhost:3003`. |
| Auto-update | General | off | Runs the updates of the features that are on after you add or edit performers, scenes, images or markers, and once a day for new face indexes; each only once you've run it yourself. See [Face Learning](../features/face-learning.md#auto-update). |
| Learn your tags | Features → Visual search, under Also | on | Learns a search query for each of your tags at every **Update search index** that changed something, in a few seconds. Off, a search for a tag's name looks for what the words mean. See [Your tags](../features/visual-search.md#your-tags). Plugin setting `learnTags`: `true` or `false`. |
| Workers | General | Auto: half the CPU cores Stash can use (in Docker, within its CPU limit) | Items read at once during updates, and the CPU cores a search uses (at most 4), so it never takes every core from Stash. See [Performance](../reference/performance.md). |
| Match threshold | Faces → Suggestions | More names (`0.25`) | **More names** or **Surer names** (`0.35`); a value set by hand shows as **Custom**. See [Choosing a match threshold](#choosing-a-match-threshold). |
| Suggest genders | Faces → Suggestions | everyone | Only suggest the genders ticked. People whose gender isn't known are always suggested. |

Face indexes, including the [external sources](../features/performer-identification.md#external-sources), are added and removed under **Faces → Indexes** in [Tools → StashNet](../tools/stashnet.md).

The models are fixed. Faces always use `buffalo_l`: every face index, yours and the external sources, is built with it. Visual search always uses the CLIP model `ViT-B-16-SigLIP-384__webli`, and reading text PaddleOCR's `PP-OCRv5_mobile`. See [Visual search](../features/content-indexing.md#the-model).

---

## Choosing a match threshold

`0.25` finds the right performer 91.5 % of the time, with a wrong one on top 7.9 % of the time. `0.35` gives 84.7 % and 3.2 %: use it when suggestions are applied automatically. See [Accuracy](../reference/accuracy.md#thresholds).

---

## Environment variables

Set in Stash's environment; a choice made on Tools → StashNet wins.

| Variable | Setting |
|---|---|
| `FACE_ML_URL` | ML server address |
| `FACE_MATCH_THRESHOLD` | Match threshold |
| `FACE_SUGGEST_GENDERS` | Suggest genders, comma-separated: `FEMALE`, `MALE`, `TRANSGENDER_FEMALE`, `TRANSGENDER_MALE`, `INTERSEX`, `NON_BINARY` |
| `FACE_LEARNING` | Faces (`off`, `databases` for face indexes only, `one`, `previews` or `all`) |
| `FACE_WORKERS` | Workers |
| `FACE_AUTO_UPDATE` | Auto-update (`true`) |
| `FACE_READ_TEXT` | Text reading: `files` (or `true`) or `previews` |
| `FACE_TEXT_MAX_MINUTES` | Text reading's longest scene or clip, in minutes (`0`, the default, reads all) |
| `FACE_CLIP_FRAMES` | Frames read per clip when identifying (default `8`) |
| `SEARCH_ML_REQUESTS` | Pictures sent to the ML server at once during *Update search index* and *Read text* (default `4`) |
