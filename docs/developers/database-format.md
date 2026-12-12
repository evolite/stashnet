# Database Format

A face database is a folder of face vectors and the people they belong to. Your own gallery, the [external sources](../features/performer-identification.md#external-sources) and premade databases all use this format, and [Performer Identification](../features/performer-identification.md) matches against all of them at once.

## Add a database

- **From a link:** paste the `.zip` link under **Face databases** in [Tools → StashNet](../tools/stashnet.md) and press **Add database**. It's downloaded right away, and each update downloads it again when the server says it changed (ETag or Last-Modified). **Remove** next to it deletes it.
- **From a file on your computer:** unzip it into `<stash config>/stashnet/external/<name>/`, with `manifest.json` directly in that folder, and reload Tools → StashNet. Delete the folder to remove it.

StashNet uses every folder there whose manifest says `buffalo_l`.

## Make a database

One folder with these files:

| File | Holds |
|---|---|
| `manifest.json` | What's in the folder. Write it last. |
| `centroids.jsonl` | One line per person. |
| `vectors.f16` | Every face vector, person by person. |
| `aliases.json` | Optional: `{"<stash_id>": ["alias", ...]}`. |

### manifest.json

```json
{"format": 1, "model": "buffalo_l", "dim": 512, "site": "my-site",
 "performers": 1200, "faces": 2900, "updated_at": 1765522800,
 "endpoint": "https://stashdb.org/graphql"}
```

| Field | Meaning |
|---|---|
| `format` | `1`. |
| `model` | `buffalo_l`, the face model from Immich ML. |
| `dim` | Numbers per vector: `512`. |
| `site` | The database's name. |
| `performers`, `faces` | How many lines of `centroids.jsonl` and vectors of `vectors.f16` count. More may follow, so files can be appended to. |
| `updated_at` | Unix time. |
| `endpoint` | Optional: the stash-box GraphQL address, for people with a `stash_id`. |

### centroids.jsonl

```json
{"name": "Ann", "offset": 0, "count": 3, "stash_id": "<id>", "disambiguation": "", "image_url": "https://...", "aliases": ["Annie"]}
```

| Field | Meaning |
|---|---|
| `name` | The person's name. |
| `offset`, `count` | Their faces: rows `offset` to `offset + count - 1` of `vectors.f16`. |
| `stash_id` | Optional: their stash-box ID. With `endpoint`, they link to your performers by Stash ID; otherwise by name and face. |
| `id` | Optional: your own ID, when there's no `stash_id`. |
| `disambiguation`, `image_url`, `aliases` | Optional. Shown with a suggestion; aliases also help link people by name. |
| `gender` | Optional. A Stash gender such as `FEMALE`, for **Suggest genders**. |

### vectors.f16

`faces × dim` little-endian float16 numbers: the face embeddings Immich ML returns for `buffalo_l`, one row per face.

## Share it

Zip the folder, with exactly one `manifest.json` in the zip, and put it where a link reaches it, such as a GitHub release. Others add it from that link.
