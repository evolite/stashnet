# Troubleshooting

Start with [the StashNet page](../features/stashnet-page.md). It shows what's wrong and has a button for each fix. The plugin's log is under **Settings → Logs**.

## The ML server isn't reachable

`ml_unreachable`

- The container runs: `docker ps | grep immich-ml`.
- **ML server address** is right. In Docker, the default `http://immich-ml:3003` uses the container name, so both containers need to share a network.
- `<address>/ping` answers `pong` from the Stash container.

## A model doesn't load

`faces_model`, `search_model` or `ocr_model`

- [the StashNet page](../features/stashnet-page.md) says which model and why. `docker logs immich-ml` has more.
- The first use downloads the models. It needs internet and 2.4 GB free.
- On a GPU image, try the CPU image (`release`).
- `ocr_model`: only with **Text reading** on. Update Immich ML, or use [stashnet-ml](https://evolite.github.io/stashnet-ml/) 0.3 or later.

## numpy couldn't be installed

`needs_numpy`

StashNet installs numpy into `<stash config>/stashnet/pylib/` on first run, using `pip` and internet. If that fails, install numpy for Stash's Python yourself.

## Performer gallery is empty

`gallery_empty`: run **Update performers**, with performers that have a profile picture or are added to scenes.

## Few or wrong suggestions

- Adjust **Match threshold** ([Configuration](../getting-started/configuration.md)).
- Send the scene along with the frame.
- Add the performer to more scenes, then **Update performers**.

## Visual search finds nothing

`index_empty`: run **Update index**. One update runs at a time.

Failed items are retried on the next update. Files that can't be read, or that make ffmpeg time out 3 updates in a row, are listed with the reason in `<stash config>/stashnet/search/failed.json` and skipped until they change.

## The search index update seems stuck

- **It's slow, not stuck.** On a CPU, one scene takes seconds to a minute (9 to 81 pictures, by level). The progress bar moves every 50 items. The ETA starts low because markers and images, which come first, are quicker than scenes.
- **It reads as it lists.** An update asks Stash for 2,000 items at a time and reads what's new in each before the next, so it starts within seconds on any library. The progress bar counts the items checked, read or already up to date. Settings → Logs shows *… of … items checked, … read* every minute.
- **The Tools page counts what's saved,** every minute. Markers and images come first, so the scene count stays at 0 until they're done.
- **Stopping keeps what's saved.** The next update carries on from there.
- **An item over 10 minutes is named in the log** as a warning. Items are saved as they finish, so one slow item doesn't hold back the rest.
- **It stops by itself after 20 items in a row fail,** such as when the ML server is down. The last error is in the log and on the Tools page. What it read is kept.
- **Cancelling is safe.** Auto-update treats a cancelled update as ended within 20 minutes.
- **A GPU** makes the first update minutes instead of a day ([Requirements](../getting-started/requirements.md#gpu)).

## Text search finds nothing

`ocr_off`, `nothing_read`, `not_read` or `too_long`

- `ocr_off`: **Text reading** is off. Turn it on under **Features** on Tools → StashNet, then run **Read text**.
- `faces_off`, `search_off`: **Performers** or **Visual search** is off. Turn it on under **Features** on Tools → StashNet.
- `nothing_read`: no text has been read yet. Run **Read text**.
- `not_read`: the item changed since its text was read. Run **Read text**.
- `too_long`: the scene is longer than **Longest scene or clip** under Text reading, so its text isn't read. Choose a longer value, or **All**, then run **Read text**.
- [the StashNet page](../features/stashnet-page.md) shows how many items are read (**Text read**) and lists those whose text couldn't be read, with the reason.

## ffmpeg wasn't found

**Tools → StashNet** shows under **General** whether ffmpeg and ffprobe are found.

StashNet uses the same ffmpeg and ffprobe as Stash, or else the ones on the PATH. *ffmpeg wasn't found* means neither has them. Stash needs both: with only one of the two, it uses none.

- Set **FFmpeg executable path** and **FFprobe executable path** in Stash under **Settings → System**. With Homebrew on a Mac: `/opt/homebrew/bin/ffmpeg` and `/opt/homebrew/bin/ffprobe` (Apple silicon), or the same names in `/usr/local/bin` (Intel).
- Or put both files in Stash's config folder and restart Stash.

## ffmpeg processes pile up in Stash's container

`ps` in Stash's container lists many `ffmpeg <defunct>` processes, and the count only grows until Stash restarts. They use no CPU or memory, but they fill the process table over time.

StashNet starts ffmpeg to read frames. When a request is cancelled, such as when you scroll on in StashGifs, Stash stops StashNet, its ffmpeg stops too, and the finished ffmpeg is handed to Stash. Stash runs as PID 1 in its container and doesn't clean up processes it didn't start. Give the container an init: `init: true` in Compose, `--init` with `docker run` or Unraid's **Extra Parameters**, `RunInit=true` in a Podman Quadlet. Then recreate the container ([Install the plugin](../getting-started/installation.md#2-install-the-plugin)).

## Still stuck?

[Open an issue](https://github.com/evolite/stashnet/issues) with a screenshot of **Tools → StashNet** and the log lines.
