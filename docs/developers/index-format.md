# Index Format

A performer index is a folder of vectors and the people they belong to. Your performer gallery and every index you add use this format. [Performer suggestions](../features/performers.md) match against all of them at once.

StashNet comes with no indexes and never will: you build or import your own. An index is biometric data under the GDPR and comparable laws; see [Indexes are biometric data](../features/performers.md#your-own-indexes) before you share one.

## Add an index

- **From a catalog:** paste the catalog link under **Performers → Indexes** in [the StashNet page](../features/stashnet-page.md) and press **Add**, then **Add** the indexes you want. An update downloads an index again only when the catalog lists a new `sha256`, and checks the download against it. **Remove** next to the catalog removes it and its indexes.
- **From a link:** paste the `.zip` link under **Performers → Indexes** and press **Add**. It downloads at once. Updates download it again when the server reports a change (ETag or Last-Modified). **Remove** deletes it.
- **From a local `.zip`:** unzip it into `<stash config>/stashnet/external/<name>/` (`manifest.json` directly inside), then reload Tools → StashNet. Delete the folder to remove it.

StashNet uses every folder there whose manifest says `buffalo_l`.

## Make an index

One folder with these files:

| File | Holds |
|---|---|
| `manifest.json` | What's in the folder. Write it last. |
| `centroids.jsonl` | One line per person. |
| `vectors.f16` | Every vector, person by person. |
| `aliases.json` | Optional: `{"<stash_id>": ["alias", ...]}`. |

### manifest.json

```json
{"format": 1, "model": "buffalo_l", "dim": 512, "site": "my-site",
 "performers": 1200, "faces": 2900, "updated_at": 1765522800,
 "endpoint": "https://stash-box.example/graphql"}
```

| Field | Meaning |
|---|---|
| `format` | `1`. |
| `model` | `buffalo_l`, the model the ML server runs. |
| `dim` | Numbers per vector: `512`. |
| `site` | The index's name. |
| `performers`, `faces` | Counts of lines in `centroids.jsonl` and vectors in `vectors.f16`. Files can be appended to, so more may follow. |
| `updated_at` | Unix time. |
| `endpoint` | Optional: the stash-box GraphQL address, for people with a `stash_id`. |

### centroids.jsonl

```json
{"name": "Ann", "offset": 0, "count": 3, "stash_id": "<id>", "disambiguation": "", "image_url": "https://...", "aliases": ["Annie"]}
```

| Field | Meaning |
|---|---|
| `name` | The person's name. |
| `offset`, `count` | Their vectors: rows `offset` to `offset + count - 1` of `vectors.f16`. |
| `stash_id` | Optional: their stash-box ID. With `endpoint`, they link to your performers by Stash ID; otherwise by name and looks. |
| `id` | Optional: your own ID, when there's no `stash_id`. |
| `disambiguation`, `image_url`, `aliases` | Optional. Shown with a suggestion. Aliases also help link people by name. |
| `gender` | Optional. A Stash gender such as `FEMALE`, for **Suggest genders**. |

### vectors.f16

`faces × dim` little-endian float16 numbers: one row per face, the embeddings the ML server returns for `buffalo_l`.

### Making the embeddings

Use InsightFace's `buffalo_l` model: other models' embeddings don't match. These projects aren't ours:

- [InsightFace's Python package](https://github.com/deepinsight/insightface/tree/master/python-package): `FaceAnalysis()` uses `buffalo_l` and gives each face's embedding.
- [Immich machine learning](https://github.com/immich-app/immich/tree/main/machine-learning): the ML server StashNet uses, which serves `buffalo_l` over HTTP.
- [FaceDetectionViaImmich](https://github.com/tinohager/FaceDetectionViaImmich): a C# client for that server's face embeddings.

The `buffalo_l` models are for non-commercial research only.


### Catalog

A JSON file next to your `.zip` files, such as `index.json`:

```json
{"format": 1, "name": "My site",
 "indexes": {
   "my-site": {"name": "My site (female)", "file": "my-site.zip", "version": "1.0",
               "sha256": "4abe48eb...", "bytes": 11534336, "model": "buffalo_l",
               "performers": 1200, "genders": ["FEMALE"], "updated_at": 1700000000}}}
```

| Field | Meaning |
|---|---|
| `format` | `1`. |
| `name` | Optional: the catalog's name in Tools → StashNet. |
| `indexes` | One entry per index, keyed by an ID that stays the same across versions. StashNet 0.18 and older read `databases` instead, so publish the same list under both. |
| `file` | The `.zip`, relative to the catalog or a full link. |
| `sha256` | The `.zip`'s SHA-256. A new value is a new version. |
| `model` | `buffalo_l`. Indexes made with another model are skipped before downloading. |
| `name`, `version`, `bytes`, `performers`, `genders`, `updated_at` | Optional: shown in Tools → StashNet. |

### Publish with GitHub

1. Make the `.zip` and write its SHA-256 into `index.json`: `sha256sum my-site.zip`.
2. Upload both to a GitHub release, or commit them to a repository with GitHub Pages.
3. Share the `index.json` link, such as `https://github.com/<you>/<repo>/releases/latest/download/index.json`.

For a new version, upload the new `.zip` and a catalog with its new `sha256`.
