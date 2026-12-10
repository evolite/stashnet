# Database Format

Your own gallery, the external sources and premade databases all share one folder format. StashNet reads every folder in `<stash config>/stashnet/external/` that has a `manifest.json` made with `buffalo_l`.

## Folder layout

```
external/<name>/
  manifest.json     {"format": 1, "model": "buffalo_l", "dim": 512, "site": "<name>",
                     "performers": N, "faces": F, "updated_at": <unix time>,
                     "endpoint": "https://stashdb.org/graphql"?}
  centroids.jsonl   one line per performer: {"name", "offset", "count",
                     "stash_id"? or "id"?, "disambiguation"?, "image_url"?, "aliases"?}
  vectors.f16       F × dim little-endian float16 face vectors from Immich ML (same model),
                     each performer's faces at rows offset … offset+count-1
  aliases.json      optional: {"<stash_id>": ["alias", ...]}
```

- Only the first `performers` lines and `faces` vectors count, so files can be appended to safely. **Write the manifest last.**
- With an `endpoint` and `stash_id`s (a stash-box site), people link to your performers by Stash ID. Otherwise they're joined by name and face.

---

## Sharing a database

Zip one folder (the zip must hold exactly one `manifest.json`) and put the link under **Premade databases** in the settings. Each rebuild downloads it again only when the server says it changed (ETag or Last-Modified). Or unzip it into `external/` yourself.

A database made with another face model is refused.

!!! tip "Building one"
    [stashnet-crawler](https://github.com/evolite/stashnet-crawler) builds databases in this format from StashDB and FansDB.
