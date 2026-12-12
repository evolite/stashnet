# Troubleshooting

Start with [the StashNet page](../using/stashnet-page.md) (**Settings → Tools → StashNet**). It shows what's missing or still to run, and has a button for each fix. The [Playground](../using/playground.md) then runs every feature and names any problem.

## The log

Check the plugin's log: **Settings → Logs**, filtered to StashNet. A plugin can also call [`health`](../developers/plugin-api.md#health), which says what each feature is missing.

## Immich ML isn't reachable

`faces.problem` or `search.problem`: `"ml_unreachable"`

- Check the container runs: `docker ps | grep immich-ml`.
- Stash must reach it by the address in **Immich ML address**. In Docker, both need to be on the same network; the default `http://immich-ml:3003` uses the container name.
- Open `<address>/ping` from the Stash container; it answers `pong`.

## A model doesn't load

`faces.problem: "faces_model"` or `search.problem: "search_model"`

The **Immich ML** row on the StashNet page says which model failed and why.

- Check the container's log: `docker logs immich-ml`.
- A new model is downloaded on first use: that needs internet access and about 2.4 GB of free space for both.
- On a GPU image, try the CPU image (`release`) to see whether the GPU setup is the cause.

## No faces learned

`faces.problem: "gallery_empty"`

- Run **Tasks → StashNet: Update face gallery**.
- Performers need a profile picture, or to be added to scenes and images. See [Face Learning](../features/face-learning.md).

## numpy couldn't be installed

`problem: "needs_numpy"`

StashNet installs numpy into `<stash config>/stashnet/pylib/` on first run. That needs `pip` for Stash's Python and internet access. Install numpy for Stash's Python yourself if it can't.

## No suggestions, or wrong ones

- Lower **Match threshold** to see more suggestions, or raise it for fewer wrong ones. See [Configuration](../getting-started/configuration.md).
- Send the scene as well as the frame: 8 frames are steadier than one.
- Add the performer to more scenes and update the face gallery, so they have more faces.

## Visual search finds nothing

`search.pictures` is 0 in `health`, or a search returns `problem: "index_empty"`.

- Run **Tasks → StashNet: Update search index**.
- Only one update runs at a time: a second one stops with `the search index is already being updated`. Let the first finish.

## Some items never get into the search index

- The log lists each item that failed. Those are tried again on the next update.
- An item whose file can't be read as it is (a broken or missing video) is skipped until it changes. They're listed with the reason in `<stash config>/stashnet/search/failed.json`.
- A marker whose scene has no video file needs a marker screenshot. See [Your Stash library](../getting-started/stash-library.md).

## External sources don't download

- Check the log for `source stashdb.org: ...` lines after an update.
- `connect StashDB in Stash`: set up the site under **Settings → Metadata Providers** with a valid API key, then update the face gallery.
- `external/<site> is managed by another tool`: something else on your machine writes that folder, so StashNet leaves it alone. Move that tool's output elsewhere to use the published source.
- `external sources unreachable`: StashNet keeps the version it has and tries again on the next update.

## Still stuck?

[Open an issue](https://github.com/evolite/stashnet/issues) with a screenshot of the StashNet page and the log lines. Check both for names you'd rather not share.
