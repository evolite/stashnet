# The StashNet page

StashNet's health check: what works, what's missing, and a button for each step left. Open **Settings → Tools → StashNet**, or [localhost:9999/plugins/stashnet](http://localhost:9999/plugins/stashnet), and work down it until no row you need shows the orange **Fix** or **Run** icon.

- **?** next to a heading or row opens its page in these docs.
- **Playground** at the top opens the [Playground](../developers/playground.md).
- The version next to the title is the one that runs; include it when you ask for help.

![Tools → StashNet: the features at the top, then General, then a column for each feature that's on, each row with a state icon and a button for the step left](stashnet.svg)

The page shows what it found last time at once, with a spinner on each row it's checking again. Each row fills in as its own check answers: the counts within a second or two, the checks of Stash's generated files (previews, sprites, thumbnails) later on a big library. The first check downloads the ML server's models (2.4 GB), which can take a few minutes.

Each row starts with one of Stash's own icons; hover it for its name.

| Icon | Name | Meaning |
|---|---|---|
| Green check | **OK** | Done. |
| Orange exclamation mark | **Fix** | Missing or switched off. |
| Orange play button | **Run** | A task has work to do. |
| Blue *i* | **Info** | For your information. |

## Features

**Performers**, **Visual search** and **Text reading**, each **On**, **Off** or **Choose**. Click one to open its choices, each with two bars: quality and first-update time for your library. Click a choice to save it. A feature that's off reads nothing, loads no model and has no column below.

- With Visual search on, **Learn your tags** under **Also** (on by default) turns tag learning on or off ([Your tags](visual-search.md#your-tags)).
- With Visual search off, the Text reading box says studio guesses use watermarks only.

See [Configuration](../getting-started/configuration.md#features).

## Tasks

- **StashNet tasks** runs **Update performer gallery**, **Update search index** and **Read text** for the features that are on, and **Back up**, as **Settings → Tasks** does.
- The same tasks are under **Settings → Tasks → Plugin Tasks**. There, a task stops with a note to come here first while its feature hasn't been chosen on this page.
- A running or queued task shows its progress, a **Stop** button and a link to its log.
- The page checks again when a task ends.

## General

| Row | What to do |
|---|---|
| **StashNet** | Shows **Fix** when a newer StashNet is out in the plugin source you installed it from. In **Settings → Plugins**, click **Check for updates**, then update it. Not shown when Stash can't read the source. |
| **ML server address** | Immich ML or stashnet-ml. **Test** checks an address, **Save** keeps it. The row says whether the models of the features that are on load; otherwise see [Troubleshooting](../reference/troubleshooting.md#the-ml-server-isnt-reachable). |
| **numpy** | Installed on first run. See [numpy couldn't be installed](../reference/troubleshooting.md#numpy-couldnt-be-installed). |
| **FFmpeg**, **FFprobe** | The path of the one in use: Stash's, or else the one on the PATH. When one isn't found, set its path in Stash under **Settings → System**. See [ffmpeg wasn't found](../reference/troubleshooting.md#ffmpeg-wasnt-found). |
| **Auto-update** | **Off**, **On** (after every change, and once a day) or **Relaxed** (a few big rounds a day). See [Auto-update](performers.md#auto-update). |
| **Workers** | **−** and **+**: items read at once during updates. **Auto** is half the CPU cores Stash can use. |

**StashNet can't run** means Stash couldn't start the plugin, usually because `python3` is missing.

## Performers

| Row | What to do |
|---|---|
| **Indexes** | The performer indexes StashNet matches against: your library, the indexes you added, and folders unzipped into `<stash config>/stashnet/external/`. Paste the web address of an index `.zip` or a [catalog](../developers/index-format.md#catalog) and press **Add**. A catalog lists its indexes to **Add**, with version and date, and keeps them up to date. For a local `.zip`, the box says which folder to unzip it into. **Remove** deletes an index added by link or from a catalog (or a catalog with its indexes), after you confirm. |
| **Scene covers** | **Generate missing**, and **Turn on** for new scenes. |
| **Scene previews**, **Image clip previews** | With Performers **Low** or **Medium**, the performer update reads these instead of your video files. **Generate missing**, and **Turn on** for new files. Image clip previews show only when you have clips (video files under Images). |
| **Performer gallery** | **Update performers**. With **Indexes only**, it reads nothing and only keeps the performer indexes up to date. |
| **Match threshold** | Under **Suggestions**: **More names** or **Surer names**. See [Choosing a match threshold](../getting-started/configuration.md#choosing-a-match-threshold). |
| **Suggest genders** | Under **Suggestions**: the genders suggested. People whose gender isn't known are always suggested. |
| **Faces learned**, **Performers with a picture**, **Scenes / Images with a performer tagged**, **Performers not learned yet** | Under **Info**: how many faces the gallery learned and from where. Give performers a profile picture and tag them in scenes and images to learn more. |

## Visual search

| Row | What to do |
|---|---|
| **Indexes** | The search indexes: for now only your library's, with how many items it holds. |
| **Scrubber sprites** | **Generate missing**, and **Turn on**. The most important row. |
| **Image thumbnails** | **Generate missing**, and **Turn on**. |
| **Marker screenshots** | **Generate missing**, if you use markers. |
| **Search index** | **Update index** once the rows above are **OK**. |
| **Indexed scenes, markers, images, tags** | Under **Info**: what the index holds, and how many of your tags are learned (with **Learn your tags** on). |

**Generate missing** runs Stash's own Generate task for the missing items only. **Turn on** ticks the option under Stash's **Scan**, so new files get them.

## Text reading

| Row | What to do |
|---|---|
| **Read text** | How many the next run reads: **Read text**. After a change between [**Low** and **High**](text-reading.md#previews-or-files), it says how many are read again. |
| **Scenes / Images with text read** | Under **Info**: how many are read. |

A button says **Queued** until the job is done. Its progress is under **Tasks** at the top.

## Backup

- **Back up** writes StashNet's data and settings into one file in Stash's backup folder.
- **Restore** brings a backup from another Stash into this one, matched to its scenes, images and performers. It's greyed out until a backup is in the folder.
- **Last restore** says how much of the backup this Stash has.

See [Moving to a new Stash](backup.md).

## Items to fix

At the bottom of each column, with a **List** button and the reason under each item.

- **File is missing:** restore the file, or remove it with **Settings → Tasks → Clean**.
- **Failed to index:** press **Update index** again.
- **Text couldn't be read:** press **Read text** again.

Then try each feature in the [Playground](../developers/playground.md).
