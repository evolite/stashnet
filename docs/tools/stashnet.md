# StashNet

StashNet's health check: what works, what's missing, and a button for each step left. Open **Settings → Tools → StashNet**, or [localhost:9999/plugins/stashnet](http://localhost:9999/plugins/stashnet). Work down it until no row you need says **Fix** or **Run**. The **?** next to a heading or row opens its page in these docs, and **Playground** at the top opens the [Playground](playground.md). The version next to the title is the one that runs; include it when you ask for help. Stash's log names it too, when an update starts and in each error.

![Tools → StashNet: the features at the top, then General, then a column for each feature that's on, each row with a badge and a button for the step left](stashnet.svg)

The page shows at once; its checks read the whole library and fill in their rows over the next seconds (**Checking…** until then). The first check downloads the ML server's models (2.4 GB), so it can take a few minutes.

| Badge | Meaning |
|---|---|
| **OK** | Done. |
| **Fix** | Missing or switched off. |
| **Run** | A task has work to do. |
| **Info** | For your information. |

## Features

**Faces**, **Visual search** and **Text reading** in a row, each on one line: **On**, **Off** or **Choose**, and its choice. Click one to open its box underneath: its choices and what they read, and beside each choice two bars, how good it is and how long its first update takes for your library, each starting where the choice above ended. Click a choice to save it; the box closes, or on a new install the next feature without a choice opens. A feature that's off reads nothing, loads no model and has no column below. With Visual search on, its box also has **Learn your tags** under **Also**, on by default: click it to turn it off or on ([Your tags](../features/visual-search.md#your-tags)). With Visual search off, the Text reading box says that studio guesses then use watermarks only. See [Configuration](../getting-started/configuration.md#features).

## Tasks

Under the features. **StashNet tasks** runs **Update face gallery**, **Update search index** and **Read text**, the same tasks as in **Settings → Tasks → Plugin Tasks**, for the features that are on. While Stash runs or queues a task (a StashNet update, Generate, a scan), it's listed below them with its progress and a **Stop** button, as in **Settings → Tasks**; the link opens that page, with the log. The page checks again when a task ends.

## General

| Row | What to do |
|---|---|
| **ML server address** | Immich ML or stashnet-ml. **Test** checks an address, **Save** keeps it. The row says whether the models of the features that are on load; otherwise see [Troubleshooting](../reference/troubleshooting.md#the-ml-server-isnt-reachable). |
| **numpy** | Installed on first run. See [numpy couldn't be installed](../reference/troubleshooting.md#numpy-couldnt-be-installed). |
| **Auto-update** | The switch: updates the features that are on after every change, and once a day. |
| **Workers** | **−** and **+**: items read at once during updates. **Auto** is half the CPU cores Stash can use. |

**StashNet can't run** means Stash couldn't start the plugin, usually because `python3` is missing.

## Faces

| Row | What to do |
|---|---|
| **Indexes** | The face indexes StashNet matches against: your library, then StashDB and FansDB (female, male and other genders, grouped by site), then any other. **Add** an [external source](../features/performer-identification.md#external-sources), or paste the web address of an index `.zip` or a [catalog](../developers/index-format.md#catalog) and press **Add**; a catalog lists its indexes to **Add**, each with its version and date, and keeps them up to date. For a local `.zip`, the box says which folder to unzip it into. **Remove** deletes an index added by link or from a catalog, StashDB/FansDB, or a catalog with its indexes, after you confirm. |
| **Scene covers** | **Generate missing**, and **Turn on** for new scenes. |
| **Scene previews**, **Clip previews** | With **One scene per performer** or **All scenes and images**: faces are read from these instead of your video files. **Generate missing**, and **Turn on** for new files. Clip previews show only when you have clips. |
| **Performers with a picture** | Give performers a profile picture. |
| **Scenes with performers** | Add performers to scenes. |
| **Face gallery** | **Update faces**. With **Face indexes only**, it reads nothing and only keeps the face indexes up to date. |
| **Match threshold** | Under **Suggestions**: **More names** or **Surer names**, with what each finds and gets wrong ([Choosing a match threshold](../getting-started/configuration.md#choosing-a-match-threshold)). |
| **Suggest genders** | Under **Suggestions**: the genders suggested. People whose gender isn't known are always suggested. |

## Visual search

| Row | What to do |
|---|---|
| **Indexes** | The search indexes: for now only your library's, with how many items it holds. |
| **Scrubber sprites** | **Generate missing**, and **Turn on**. The most important row. |
| **Image thumbnails** | **Generate missing**, and **Turn on**. |
| **Marker screenshots** | **Generate missing**, if you use markers. |
| **Search index** | **Update index** once the rows above are **OK**. |
| **Indexed scenes, markers, images, tags** | Under **Info**: what the index holds, and how many of your tags are learned (with **Learn your tags** on). |

StashNet uses the sprites, covers, thumbnails and screenshots Stash already made. **Generate missing** runs Stash's own Generate task for the ones that are missing only, and **Turn on** ticks the option under Stash's **Scan**, so new files get them; neither is a StashNet job.

## Text reading

| Row | What to do |
|---|---|
| **Text read** | The scenes and images whose text is read for [Text Reading](../features/text-reading.md), and how many the next run reads: **Read text**. After a change between [**Previews** and **Full size**](../features/text-reading.md#previews-or-files), it says how many are read again. |

A button says **Queued** until the job is done; its progress is under **Tasks** at the top.

## Items to fix

Listed at the bottom of each column, with a **List** button and the reason under each item. **File is missing:** restore the file, or remove it with **Settings → Tasks → Clean**. **Failed to index:** press **Update index** again; **text couldn't be read:** press **Read text** again.

Then try each feature in the [Playground](playground.md).
