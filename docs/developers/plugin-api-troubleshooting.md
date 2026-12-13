# Problems and errors

What a [Plugin API](plugin-api.md) call returns when it has no answer. The [Playground](../tools/playground.md) shows the same problems for each test. For StashNet itself, see [Troubleshooting](../reference/troubleshooting.md).

## `problem` values

`identify`, `search`, `similar`, `for_you`, `duplicates`, `studio` and `text` return `problem`, which is `null` when there is an answer. `health` returns it per feature, in `faces.problem` and `search.problem`.

| Value | From | Meaning |
|---|---|---|
| `needs_numpy` | every mode but the updates | numpy couldn't be installed for the plugin. |
| `ml_unreachable` | `health`, `identify`, `search`, `similar` | The ML server isn't reachable at `ml_url`. `for_you`, `duplicates` and `similar` for an item already in the index still work. |
| `faces_model` | `health` with `checks: true`, `identify` | The ML server can't run the face model. |
| `search_model` | `health` with `checks: true`, `search`, `similar` | The ML server can't run the search model. |
| `ocr_model` | `health` with `checks: true` (in `search.ocr.problem`) | The ML server can't run the OCR model: update Immich ML, or use stashnet-ml 0.3 or later. |
| `gallery_empty` | `health`, `identify` | Nobody to match against: no faces learned and no external database. Run *Update face gallery*. |
| `index_empty` | `health`, `search`, `similar`, `for_you`, `duplicates`, `studio` | Nothing is indexed yet. Run *Update search index*. |
| `nothing_liked` | `for_you` | No rated or O-counted scene or image is in the search index yet. |
| `unreadable` | `identify`, `similar` | No picture can be read from the item: it doesn't exist, or its file is gone or broken. |
| `not_indexed` | `duplicates`, `studio` with `item` | The item was added since the last index update. |
| `ocr_off` | `text`; `studio` with **Visual search** off | **Text reading** is off (Features on Tools → StashNet). |
| `faces_off` | `identify` | **Faces** is off: an empty answer. StashNet 0.18.0 and later. |
| `search_off` | `search`, `similar`, `for_you`, `duplicates` | **Visual search** is off: an empty answer. StashNet 0.18.0 and later. |
| `nothing_read` | `text`; `studio` with **Visual search** off | No text read yet. Run *Read text*. |
| `not_read` | `text` with `item`; `studio` with `item` and **Visual search** off | The item was added or changed since its text was last read. Run *Read text*. |
| `too_long` | `text` with `item`; `studio` with `item` and **Visual search** off | The scene or clip is longer than Text reading's **Longest scene or clip**, so its text isn't read. StashNet 0.19.0 and later. |
| `not_video` | `duplicates` with `item` | A still image, or a scene without a file. |
| `database_unreachable` | `add_database` | The link couldn't be downloaded. |
| `not_a_database` | `add_database` | The file isn't a face database: it must be a `.zip` with one `manifest.json`. |
| `wrong_model` | `add_database` | The database was made with another face model. |
| `not_connected` | `add_database` with `source` | The site isn't set up under **Settings → Metadata Providers**. |
| `database_damaged` | `add_database` with `index` | The download doesn't match the index's `sha256`. |
| `site_taken` | `add_database` with `index` | Another database already uses the database's `site`. |
| `index_unreachable` | `sources`, `add_database` with `index` | The index can't be downloaded, or isn't an index. |
| `sources_unreachable` | `sources`, `add_database` with `source` | StashNet's download server can't be reached. |
| `not_removable` | `remove_database` | A folder StashNet didn't add; remove it by hand. |

## GraphQL errors

A GraphQL error means the request was wrong (an unknown mode, an unknown value in `types`, `of`, `against` or `which`, `studio` or `text` with a marker, `text` with an empty `query` or a `names` value other than `studio` and `performer`, `identify` with neither `image` nor `item`, an unknown gender, `add_database` without a known `source` or an http(s) `url`, `remove_database` with a `site` or `index` that isn't listed) or something broke. `update_faces`, `update_search` and `update_text` also fail when Immich ML isn't reachable or numpy couldn't be installed, and `update_text` when the OCR model doesn't run or 20 items in a row fail; `health` keeps the reason as that feature's `task_error` (`search.ocr.task_error` for `update_text`).
