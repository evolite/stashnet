# Problems and errors

What a [Plugin API](plugin-api.md) call returns when it has no answer. The [Playground](../tools/playground.md) shows the same problems for each test. For StashNet itself, see [Troubleshooting](../reference/troubleshooting.md).

## `problem` values

`identify`, `search`, `similar`, `for_you` and `duplicates` return `problem`, which is `null` when there is an answer. `health` returns it per feature, in `faces.problem` and `search.problem`.

| Value | From | Meaning |
|---|---|---|
| `needs_numpy` | every mode but the updates | numpy couldn't be installed for the plugin. |
| `ml_unreachable` | `health`, `identify`, `search`, `similar` | Immich ML isn't reachable at `ml_url`. `for_you`, `duplicates` and `similar` for an item already in the index still work. |
| `faces_model` | `health` with `checks: true`, `identify` | Immich ML can't run the face model. |
| `search_model` | `health` with `checks: true`, `search`, `similar` | Immich ML can't run the search model. |
| `gallery_empty` | `health`, `identify` | Nobody to match against: no faces learned and no external database. Run *Update face gallery*. |
| `index_empty` | `health`, `search`, `similar`, `for_you`, `duplicates` | Nothing is indexed yet. Run *Update search index*. |
| `nothing_liked` | `for_you` | No rated or O-counted scene or image is in the search index yet. |
| `unreadable` | `identify`, `similar` | No picture can be read from the item: it doesn't exist, or its file is gone or broken. |
| `not_indexed` | `duplicates` with `item` | The item was added since the last index update. |
| `not_video` | `duplicates` with `item` | A still image, or a scene without a file. |

## GraphQL errors

A GraphQL error means the request was wrong (an unknown mode, an unknown value in `types`, `of` or `against`, `identify` with neither `image` nor `item`) or something broke. `update_faces` and `update_search` also fail when Immich ML isn't reachable or numpy couldn't be installed; `health` keeps the reason as that feature's `task_error`.
