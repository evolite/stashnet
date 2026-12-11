# Configuration

All settings are in **Stash → Settings → Plugins → StashNet**. The defaults work with the container from [Installation (Linux)](installation-linux.md) or [Installation (Windows)](installation-windows.md) or [Installation (Mac)](installation-mac.md), once you set the address for Windows. An empty setting uses the default.

## Settings

| Setting | Default | What it does |
|---|---|---|
| Immich ML address | `http://immich-ml:3003` | Address of the Immich machine-learning container. |
| Match threshold | `0.25` | Lowest similarity (0–1) for a suggestion. Raise it to about `0.40` for fewer, surer names. |
| Workers | `0` (half the CPU cores) | Items read at once during *Update face gallery* and *Update search index*, and the CPU cores a search uses (at most 4), so it never takes every core from Stash. See [Performance](../reference/performance.md). |
| Auto-update every N hours | off | Runs Update face gallery (with new external sources) every N hours. See [Face Learning](../features/face-learning.md#auto-update). |
| Fetch external sources: StashDB (female) | off | Adds the StashDB performer database. About 25 MB, growing to about 110 MB. Needs StashDB under Metadata Providers. |
| Fetch external sources: FansDB (female) | off | Adds the FansDB performer database. About 11 MB. Needs FansDB under Metadata Providers. |
| Premade databases | empty | Links to other face databases (`.zip`), one per line. See [Database Format](../developers/database-format.md). |
| Profile pictures only | off | Learn only from profile pictures, not from the scenes and images they're added to. |

The models are fixed. Faces always use `buffalo_l`: every face database, yours and the external sources, is built with it. Visual search always uses the CLIP model `ViT-B-16-SigLIP-384__webli`. See [Visual search](../features/visual-search.md#the-model).

---

## Choosing a match threshold

The threshold trades finding the right performer against suggesting a wrong one. The default, `0.25`, favours finding the performer, because a person picks from the list: with 8 frames it finds the right one 83% of the time, but puts a wrong one on top 8% of the time. At `0.35` that's 73% and 3.5%. Raise it when the suggestions are acted on automatically. All measurements: [Accuracy](../reference/accuracy.md#thresholds).

---

## Environment variables

Each setting can also come from the environment of the Stash process; a setting in Stash wins.

| Variable | Setting |
|---|---|
| `FACE_ML_URL` | Immich ML address |
| `FACE_MATCH_THRESHOLD` | Match threshold |
| `FACE_WORKERS` | Workers |
| `FACE_AUTO_UPDATE_HOURS` | Auto-update every N hours |
| `FACE_SOURCES` | External sources, comma-separated: `stashdb.org,fansdb.cc` |
| `FACE_DATABASE_URLS` | Premade databases |
| `FACE_CLIP_FRAMES` | Frames read per clip when identifying (default `8`) |
| `SEARCH_ML_REQUESTS` | Pictures sent to Immich ML at once during *Update search index* (default `4`) |
