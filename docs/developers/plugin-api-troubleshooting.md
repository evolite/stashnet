# Problems and errors

Problems a [Plugin API](plugin-api.md) call returns when it has no answer. The [Playground](playground.md) shows the same problems for each test. For StashNet itself, see [Troubleshooting](../reference/troubleshooting.md).

## `problem` values

`identify`, `performer`, `search`, `similar`, `for_you`, `duplicates`, `studio` and `text` return `problem`, `null` when there is an answer. `health` gives it per feature: `faces.problem` and `search.problem`.

| Value | From | Meaning |
|---|---|---|
| `needs_numpy` | every mode but the updates | numpy couldn't be installed for the plugin. |
| `ml_unreachable` | `health`, `identify`, `search`, `similar` | The ML server isn't reachable at `ml_url`. `for_you`, `duplicates` and `similar` for an item already indexed still work. |
| `faces_model` | `health` with `checks: true`, `identify` | The ML server can't run the face model. |
| `search_model` | `health` with `checks: true`, `search`, `similar` | The ML server can't run the search model. |
| `ocr_model` | `health` with `checks: true` (in `search.ocr.problem`) | The ML server can't run the OCR model. Update Immich ML, or use stashnet-ml 0.3 or later. |
| `gallery_empty` | `health`, `identify`, `performer` | Nothing to match against: nothing learned, no performer index added. Run *Update performer gallery*. |
| `not_learned` | `performer` | This performer's face isn't known yet. Give them a clear profile picture or add them to scenes, then run *Update performer gallery*. |
| `index_empty` | `health`, `search`, `similar`, `for_you`, `review_next`, `review_suggest`, `duplicates`, `studio`, `suggest_markers` | Nothing indexed yet. Run *Update search index*. |
| `nothing_liked` | `for_you` | No scene or image with a rating or a counter, and nothing hearted in StashGifs, in the search index yet. |
| `unreadable` | `identify`, `similar` | No picture can be read: the item doesn't exist, or its file is gone or broken. |
| `not_indexed` | `duplicates`, `studio` with `item`, `suggest_markers` | The item was added since the last index update. |
| `ocr_off` | `text`; `studio` with **Visual search** off | **Text reading** is off (Features on Tools → StashNet). |
| `no_face` | `performer` | No face is clear enough in the picture, scene or image. |
| `faces_off` | `identify`, `performer` | **Performers** is off. Empty answer. |
| `unknown_tag` | `review_next`, `review_answer` | No tag by that name or alias in Stash. |
| `too_few` | `review_next`, `review_answer` | Fewer than 10 scenes, markers and images with the tag are in the search index. Review a tag with more content, or run *Update search index* if you just tagged them. |
| `no_examples` | `review_next`, `review_answer` | No indexed scene, marker or image carries the tag, so there is nothing to learn from. Tag some items (or add markers) first. |
| `has_markers` | `suggest_markers` | The scene already has markers, and suggestions are only made for scenes without. |
| `no_examples` | `suggest_markers` | There is nothing to tell apart (no tag is the primary tag of 5 or more indexed markers, or only one is and no scene shows what isn't marked), and no `tags` were asked for. Add markers, run *Update search index*, or send `tags`. |
| `search_off` | `search`, `similar`, `for_you`, `review_next`, `review_answer`, `review_status`, `review_suggest`, `duplicates`, `suggest_markers` | **Visual search** is off. Empty answer. |
| `nothing_read` | `text`; `studio` with **Visual search** off | No text read yet. Run *Read text*. |
| `not_read` | `text` with `item`; `studio` with `item` and **Visual search** off | The item was added or changed since its text was read. Run *Read text*. |
| `too_long` | `text` with `item`; `studio` with `item` and **Visual search** off | The scene or clip is longer than **Longest scene or clip**, so its text isn't read. |
| `not_video` | `duplicates` with `item` | A still image, or a scene without a file. |
| `type_not_indexed` | `duplicates`, `suggest_markers` | A type asked for isn't in the search index: the user chose not to index it. |
| `index_unreachable` | `add_index` | The link couldn't be downloaded. Was `database_unreachable` before 0.19.0. |
| `not_an_index` | `add_index` | The file isn't a performer index or a catalog. An index is a `.zip` with one `manifest.json`. Was `not_a_database` before 0.19.0. |
| `wrong_model` | `add_index` | The index was made with another model. |
| `index_damaged` | `add_index` with `catalog` | The download doesn't match the catalog's `sha256`. Was `database_damaged` before 0.19.0. |
| `site_taken` | `add_index` with `catalog` | Another index already uses the index's `site`. |
| `catalog_unreachable` | `sources`, `add_index` with `catalog` | The catalog can't be downloaded, or isn't a catalog. Was `index_unreachable` before 0.19.0. |
| `not_removable` | `remove_index` | A folder StashNet didn't add. Remove it by hand. |
| `not_a_url` | `check_ml` | The address doesn't start with `http://` or `https://`. |

## GraphQL errors

A GraphQL error means the request was wrong, or something broke.

- **Wrong request:** unknown mode; unknown value in `types`, `of`, `against` or `which`; `studio` or `text` with a marker; `text` with an empty `query`, or `names` other than `studio` and `performer`; `identify` with neither `image` nor `item`; `performer` with neither an item nor an `image`, or an unknown `by` or trait; unknown gender; `add_index` without a known `source` or an http(s) `url`; `remove_index` with a `site` or `catalog` that isn't listed.
- **Something broke:** `update_faces`, `update_search` and `update_text` fail when Immich ML isn't reachable or numpy can't be installed. `update_text` also fails when the OCR model doesn't run or 20 items in a row fail.
- `health` keeps the reason as that feature's `task_error` (`search.ocr.task_error` for `update_text`).
