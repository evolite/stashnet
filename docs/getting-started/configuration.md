# Configuration

In **Stash → Settings → Plugins → StashNet**. An empty setting uses the default; on Windows and Mac, set the address to `http://localhost:3003`.

## Settings

| Setting | Default | What it does |
|---|---|---|
| ML server address | `http://immich-ml:3003` | Address of the ML server: Immich ML or stashnet-ml. |
| Match threshold | `0.25` | Lowest similarity (0–1) for a suggestion. Raise it to about `0.40` for fewer, surer names. |
| Suggest genders | everyone | Only suggest these genders, comma-separated: `FEMALE`, `MALE`, `TRANSGENDER_FEMALE`, `TRANSGENDER_MALE`, `INTERSEX`, `NON_BINARY`. People whose gender isn't known are always suggested. |
| Face learning | not chosen | Set by the picker in [Tools → StashNet](../tools/stashnet.md), which shows each choice's time and accuracy: `databases` (reads nothing, suggests from the face databases you added), `one` (one scene per performer) or `all` (all their scenes and images). Not chosen, nothing is read; faces learned before count as `all`. See [Speed or accuracy](../features/face-learning.md#speed-or-accuracy). |
| Workers | `0` (half the CPU cores Stash can use; in Docker, within its CPU limit) | Items read at once during *Update face gallery* and *Update search index*, and the CPU cores a search uses (at most 4), so it never takes every core from Stash. See [Performance](../reference/performance.md). |
| Read text in frames (OCR) | off | While updating the search index, also reads the text in scenes and images (watermarks, website addresses, account handles), for [Text Reading](../features/text-reading.md), and watermarks for [studios](../features/text-reading.md#studios). Needs the OCR model on the ML server: about 3 GB on Immich ML with ROCm. |
| Auto-update | off | Runs Update face gallery and Update search index after you add or edit performers, scenes, images or markers, and once a day for new external sources; each only once you've run it yourself. See [Face Learning](../features/face-learning.md#auto-update). |

Face databases, including the [external sources](../features/performer-identification.md#external-sources), are added and removed under **Face databases** in [Tools → StashNet](../tools/stashnet.md).

The models are fixed. Faces always use `buffalo_l`: every face database, yours and the external sources, is built with it. Visual search always uses the CLIP model `ViT-B-16-SigLIP-384__webli`, and reading text PaddleOCR's `PP-OCRv5_mobile`. See [Visual search](../features/content-indexing.md#the-model).

---

## Choosing a match threshold

`0.25` finds the right performer 83 % of the time, with a wrong one on top 8 % of the time. `0.35` gives 73 % and 3.5 %: use it when suggestions are applied automatically. See [Accuracy](../reference/accuracy.md#thresholds).

---

## Environment variables

Set in Stash's environment; a setting in Stash wins.

| Variable | Setting |
|---|---|
| `FACE_ML_URL` | ML server address |
| `FACE_MATCH_THRESHOLD` | Match threshold |
| `FACE_SUGGEST_GENDERS` | Suggest genders |
| `FACE_LEARNING` | Face learning (`databases`, `one` or `all`) |
| `FACE_WORKERS` | Workers |
| `FACE_AUTO_UPDATE` | Auto-update (`true`) |
| `FACE_READ_TEXT` | Read text in frames (`true`) |
| `FACE_CLIP_FRAMES` | Frames read per clip when identifying (default `8`) |
| `SEARCH_ML_REQUESTS` | Pictures sent to the ML server at once during *Update search index* (default `4`) |
