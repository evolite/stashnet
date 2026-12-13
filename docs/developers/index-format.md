# Index Format

A face index is a folder of face vectors and the people they belong to. Your own gallery, the [external sources](../features/performer-identification.md#external-sources) and premade indexes all use this format, and [Performer Identification](../features/performer-identification.md) matches against all of them at once. (StashNet 0.18 and older called them face indexes.)

## Add an index

- **From a catalog:** paste the catalog link under **Faces → Indexes** in [Tools → StashNet](../tools/stashnet.md) and press **Add**. Its indexes are listed there; **Add** the ones you want. Each update downloads an index again only when the catalog lists a new `sha256`, and checks the download against it. **Remove** next to the catalog removes it with its indexes.
- **From a link:** paste the `.zip` link under **Faces → Indexes** in [Tools → StashNet](../tools/stashnet.md) and press **Add**. It's downloaded right away, and each update downloads it again when the server says it changed (ETag or Last-Modified). **Remove** next to it deletes it.
- **From a local `.zip`:** unzip it into `<stash config>/stashnet/external/<name>/` (`manifest.json` directly inside) and reload Tools → StashNet. Delete the folder to remove it.

StashNet uses every folder there whose manifest says `buffalo_l`.

## Make an index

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
| `model` | `buffalo_l`, the face model the ML server runs. |
| `dim` | Numbers per vector: `512`. |
| `site` | The index's name. |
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

`faces × dim` little-endian float16 numbers: the face embeddings the ML server returns for `buffalo_l`, one row per face.

## Share it

Zip the folder, with exactly one `manifest.json` in the zip, and put it where a link reaches it, such as a GitHub release. Others add it from that link.

To ship updates, publish a catalog as well. Users add the catalog link once and get each new version on their next update, checked against its `sha256`. StashDB and FansDB are published the same way.

### Catalog

A JSON file next to your `.zip` files, such as `index.json`:

```json
{"format": 1, "name": "My site",
 "indexes": {
   "my-site": {"name": "My site (female)", "file": "my-site.zip", "version": "2026-12-12",
               "sha256": "4abe48eb...", "bytes": 11534336, "model": "buffalo_l",
               "performers": 1200, "genders": ["FEMALE"], "updated_at": 1765522800}}}
```

| Field | Meaning |
|---|---|
| `format` | `1`. |
| `name` | Optional: the catalog's name in Tools → StashNet. |
| `indexes` | One entry per index, by an ID that stays the same across versions. StashNet 0.18 and older read `databases` instead: publish the same list under both to reach them too. |
| `file` | The `.zip`, relative to the catalog or a full link. |
| `sha256` | The `.zip`'s SHA-256. A new value is a new version. |
| `model` | `buffalo_l`. Indexes made with another model are skipped before downloading. |
| `name`, `version`, `bytes`, `performers`, `genders`, `updated_at` | Optional: shown in Tools → StashNet. |

### Publish with GitHub

1. Make the `.zip` and write its SHA-256 into the catalog, `index.json`: `sha256sum my-site.zip`.
2. Upload both to a GitHub release, or commit them to a repository with GitHub Pages.
3. Share the `index.json` link, such as `https://github.com/<you>/<repo>/releases/latest/download/index.json`.

For a new version, upload the new `.zip` and a catalog with its new `sha256`.
