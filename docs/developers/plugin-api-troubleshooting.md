# Plugin API Troubleshooting

What can go wrong when another plugin calls StashNet through the [Plugin API](plugin-api.md). For problems with StashNet itself, see [Troubleshooting](../reference/troubleshooting.md).

## problem values

`identify`, `search`, `similar` and `for_you` return `problem`, which is `null` when the call worked. `health` returns the same values per feature in `features.faces` and `features.search`.

| Value | From | Meaning |
|---|---|---|
| `needs_numpy` | `health` | numpy couldn't be installed for the plugin. The result then has no `search`, `auto_update` or `checks`; its counts are 0, `built_at` is `null` and `external` is empty. Every other mode's call fails. |
| `ml_unreachable` | `health`, `identify`, `search`, `similar` | Immich ML isn't reachable at `ml_url`. `for_you`, `duplicates` and `similar` for an item already in the index still work. |
| `faces_model` | `health` with `checks: true`, `identify` | Immich ML can't run the face model. |
| `search_model` | `health` with `checks: true`, `search`, `similar` | Immich ML can't run the search model. |
| `gallery_empty` | `health`, `identify` | Nobody to match against: no faces learned and no external database. Run *Update face gallery*. |
| `index_empty` | `health`, `search`, `similar`, `for_you` | Nothing is indexed yet. Run *Update search index*. |
| `nothing_liked` | `for_you` | No rated or O-counted scene or image is in the search index yet. |

## health

`health.problem` is only about faces, so check `features.search` before offering visual search. `features` needs the `health.features` [capability](plugin-api.md#capabilities).

Only the [checks](plugin-api.md#checks) try the models, so `health` answers `faces_model` and `search_model` only with `checks: true`.

## duplicates

`duplicates` has no `problem` field. A call with `item` can answer with `error` instead:

| `error` | Meaning |
|---|---|
| `not in the search index` | The item was added since the last index update. |
| `not a video: ...` | A still image, or a scene without a file. |

## Failed calls

`index` and `refresh` fail when Immich ML isn't reachable.
