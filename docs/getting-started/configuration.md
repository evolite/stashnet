# Configuration

In **Stash → Settings → Plugins → StashNet**. An empty setting uses the default; on Windows and Mac, set the address to `http://localhost:3003`.

## Settings

| Setting | Default | What it does |
|---|---|---|
| Immich ML address | `http://immich-ml:3003` | Address of the Immich machine-learning container. |
| Match threshold | `0.25` | Lowest similarity (0–1) for a suggestion. Raise it to about `0.40` for fewer, surer names. |
| Suggest genders | everyone | Only suggest these genders, comma-separated: `FEMALE`, `MALE`, `TRANSGENDER_FEMALE`, `TRANSGENDER_MALE`, `INTERSEX`, `NON_BINARY`. People whose gender isn't known are always suggested. |
| Workers | `0` (half the CPU cores) | Items read at once during *Update face gallery* and *Update search index*, and the CPU cores a search uses (at most 4), so it never takes every core from Stash. See [Performance](../reference/performance.md). |
| Auto-update every N hours | off | Runs Update face gallery (with new external sources) and, once you've built it, Update search index every N hours. See [Face Learning](../features/face-learning.md#auto-update). |
| Fetch external sources: StashDB (female) | off | Adds the StashDB performer database. About 25 MB, growing to about 110 MB. Needs StashDB under Metadata Providers. |
| Fetch external sources: FansDB (female) | off | Adds the FansDB performer database. About 11 MB. Needs FansDB under Metadata Providers. |
| Premade databases | empty | Links to other face databases (`.zip`), one per line. **Add database** in [Tools → StashNet](../tools/stashnet.md) adds to it. See [Database Format](../developers/database-format.md). |
| Profile pictures only | off | Learn only from profile pictures, not from the scenes and images they're added to. |

The models are fixed. Faces always use `buffalo_l`: every face database, yours and the external sources, is built with it. Visual search always uses the CLIP model `ViT-B-16-SigLIP-384__webli`. See [Visual search](../features/content-indexing.md#the-model).

---

## Choosing a match threshold

`0.25` finds the right performer 83 % of the time, with a wrong one on top 8 % of the time. `0.35` gives 73 % and 3.5 %: use it when suggestions are applied automatically. See [Accuracy](../reference/accuracy.md#thresholds).

---

## Environment variables

Set in Stash's environment; a setting in Stash wins.

| Variable | Setting |
|---|---|
| `FACE_ML_URL` | Immich ML address |
| `FACE_MATCH_THRESHOLD` | Match threshold |
| `FACE_SUGGEST_GENDERS` | Suggest genders |
| `FACE_WORKERS` | Workers |
| `FACE_AUTO_UPDATE_HOURS` | Auto-update every N hours |
| `FACE_SOURCES` | External sources, comma-separated: `stashdb.org,fansdb.cc` |
| `FACE_DATABASE_URLS` | Premade databases |
| `FACE_CLIP_FRAMES` | Frames read per clip when identifying (default `8`) |
| `SEARCH_ML_REQUESTS` | Pictures sent to Immich ML at once during *Update search index* (default `4`) |
