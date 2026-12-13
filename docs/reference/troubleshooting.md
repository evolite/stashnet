# Troubleshooting

Start with [Tools → StashNet](../tools/stashnet.md): it shows what's wrong and has a button for each fix. The plugin's log is under **Settings → Logs**.

## The ML server isn't reachable

`ml_unreachable`

- The container runs: `docker ps | grep immich-ml`.
- **ML server address** is right. In Docker, Stash and Immich ML share a network; the default `http://immich-ml:3003` uses the container name.
- `<address>/ping` answers `pong` from the Stash container.

## A model doesn't load

`faces_model`, `search_model` or `ocr_model`

- [Tools → StashNet](../tools/stashnet.md) says which model and why; `docker logs immich-ml` has more.
- The first use downloads the models: it needs internet and 2.4 GB free.
- On a GPU image, try the CPU image (`release`).
- `ocr_model`: only with **Text reading** on. Update Immich ML, or use [stashnet-ml](stashnet-ml.md) 0.3 or later.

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

Items that fail are retried on the next update, and a changed item keeps its old entry until it's read again. Unreadable files, and files that made ffmpeg time out 3 updates in a row, are listed with the reason in `<stash config>/stashnet/search/failed.json` and skipped until they change.

## The search index update seems stuck

- **It's slow, not stuck.** On a CPU a scene is 9 to 81 pictures by level, so one takes seconds to a minute, and the progress bar moves every 50 items. The ETA starts low because markers and images, read first, are quicker than scenes.
- **The Tools page counts what's saved,** every minute. Markers come first, then images, then scenes, so the scene count stays at 0 until the markers and images are done.
- **Stopping keeps what's saved,** and the next update carries on from there. Before 0.17.1 it saved only every 500 items, which on a CPU could take hours, so a stopped update often kept nothing.
- **One item taking over 10 minutes is named in the log** as a warning. Items are saved as they finish, so one slow item doesn't hold back the rest.
- **It stops by itself when 20 items in a row fail,** such as when the ML server is down, or when what it read can't be saved, with the last error in the log and on the Tools page. What it read is kept.
- **Cancelling it is safe:** auto-update takes a cancelled update as ended within 20 minutes.
- **A GPU** makes the first update minutes instead of a day ([Requirements](../getting-started/requirements.md#gpu)).

## Text search finds nothing

`ocr_off`, `nothing_read`, `not_read` or `too_long`

- `ocr_off`: **Text reading** is off. Turn it on under **Features** on Tools → StashNet, then run **Read text**.
- `faces_off`, `search_off`: **Faces** or **Visual search** is off. Turn it on under **Features** on Tools → StashNet.
- `nothing_read`: no text has been read yet: run **Read text**.
- `not_read`: the item changed since its text was read: run **Read text**.
- `too_long`: the scene is longer than **Longest scene or clip** under Text reading, so its text isn't read. Choose a longer one, or **All**, then run **Read text**.
- [Tools → StashNet](../tools/stashnet.md) shows how many items are read (**Text read**) and lists those whose text couldn't be read, with the reason.

## External sources don't download

The log has a `source <site>: ...` line after each update:

- `connect StashDB in Stash`: add the site under **Settings → Metadata Providers**.
- `external/<site> is managed by another tool`: another tool writes that folder; move its output.
- `external sources unreachable`: StashNet keeps its copy and retries next update.

## Still stuck?

[Open an issue](https://github.com/evolite/stashnet/issues) with a screenshot of **Tools → StashNet** and the log lines.
