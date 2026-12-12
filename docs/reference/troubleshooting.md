# Troubleshooting

Start with [Tools → StashNet](../using/stashnet-page.md): it shows what's wrong and has a button for each fix. The plugin's log is under **Settings → Logs**.

## Immich ML isn't reachable

`ml_unreachable`

- The container runs: `docker ps | grep immich-ml`.
- **Immich ML address** is right. In Docker, Stash and Immich ML share a network; the default `http://immich-ml:3003` uses the container name.
- `<address>/ping` answers `pong` from the Stash container.

## A model doesn't load

`faces_model` or `search_model`

- [Tools → StashNet](../using/stashnet-page.md) says which model and why; `docker logs immich-ml` has more.
- The first use downloads the models: it needs internet and 2.4 GB free.
- On a GPU image, try the CPU image (`release`).

## numpy couldn't be installed

`needs_numpy`

StashNet installs numpy into `<stash config>/stashnet/pylib/` on first run, with `pip` and internet. Otherwise install numpy for Stash's Python yourself.

## No faces learned

`gallery_empty`: run **Update faces**, with performers that have a profile picture or are added to scenes.

## Few or wrong suggestions

- Adjust **Match threshold** ([Configuration](../getting-started/configuration.md)).
- Send the scene along with the frame.
- Add the performer to more scenes, then **Update faces**.

## Visual search finds nothing

`index_empty`: run **Update index**. One update runs at a time.

Items that fail are retried on the next update. Unreadable files are listed with the reason in `<stash config>/stashnet/search/failed.json`.

## External sources don't download

The log has a `source <site>: ...` line after each update:

- `connect StashDB in Stash`: add the site under **Settings → Metadata Providers**.
- `external/<site> is managed by another tool`: another tool writes that folder; move its output.
- `external sources unreachable`: StashNet keeps its copy and retries next update.

## Still stuck?

[Open an issue](https://github.com/evolite/stashnet/issues) with a screenshot of **Tools → StashNet** and the log lines.
