# Configuration

All settings are in **Stash → Settings → Plugins → StashNet**. The defaults work with the container from [Installation](installation.md). An empty setting uses the default.

## Settings

| Setting | Default | What it does |
|---|---|---|
| Immich ML address | `http://immich-ml:3003` | Address of the Immich machine-learning container. |
| Match threshold | `0.25` | Lowest similarity (0–1) for a suggestion. Raise it to about `0.40` for fewer, surer names. |
| Workers | `3` | Items read in parallel during *Update face gallery*. 2–3 suits a 4-core CPU; see [Performance](../reference/performance.md). |
| Auto-update every N hours | off | Runs Update face gallery (with new external sources) every N hours. See [Face Learning](../features/face-learning.md#auto-update). |
| Fetch external sources: StashDB (female) | off | Adds the StashDB female performer database. About 25 MB, growing to about 110 MB. Needs StashDB under Metadata Providers. |
| Fetch external sources: FansDB (female) | off | Adds the FansDB female performer database. About 11 MB. Needs FansDB under Metadata Providers. |
| Premade databases | empty | Links to other face databases (`.zip`), one per line. |
| Profile pictures only | off | Learn only from profile pictures, not from tagged scenes and images. |

The face model is always `buffalo_l`. Every database, yours and the external sources, is built with it, so it can't be changed.

---

## Choosing a match threshold

The threshold trades finding the right performer against suggesting a wrong one. Measured on 395 held-out tagged items:

| Threshold | Right performer found | Wrong performer on top | Suggestion for someone not in Stash |
|---|---|---|---|
| `0.25`, 8 frames | 83% | 8% | 34% |
| `0.25`, 1 frame | 79% | 14% | 71% |
| `0.35`, 8 frames | 73% | 3.5% | 5% |
| `0.40`, 1 frame | 67% | 5% | |

The default, `0.25`, favours finding the performer, because a person picks from the list. Raise it when the suggestions are acted on automatically.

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
| `SEARCH_WORKERS` | Items read in parallel during *Update search index* (default: half the CPU cores) |
| `SEARCH_ML_REQUESTS` | Pictures sent to Immich ML at once during *Update search index* (default `4`) |
