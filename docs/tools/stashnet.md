# StashNet

StashNet's health check: what works, what's missing, and a button for each step left. Open **Settings → Tools → StashNet**, or [localhost:9999/plugins/stashnet](http://localhost:9999/plugins/stashnet). Work down it until no row you need says **Fix** or **Run**. The **?** next to a heading or row opens its page in these docs, and **Playground** at the top opens the [Playground](playground.md). The version next to the title is the one that runs; include it when you ask for help. Stash's log names it too, when an update starts and in each error.

![Tools → StashNet: requirements at the top, then a Faces column and a Visual search column, each row with a badge and a button for the step left](stashnet.svg)

The first check downloads the ML server's models (2.4 GB), so it can take a few minutes.

| Badge | Meaning |
|---|---|
| **OK** | Done. |
| **Fix** | Missing or switched off. |
| **Run** | A task has work to do. |
| **Info** | For your information. |

## Requirements

- **ML server** (Immich ML or stashnet-ml): reachable, and its models load (with **Read text in frames** on, the OCR model too). Otherwise the row says why; see [Troubleshooting](../reference/troubleshooting.md#the-ml-server-isnt-reachable).
- **numpy:** installed on first run. See [numpy couldn't be installed](../reference/troubleshooting.md#numpy-couldnt-be-installed).

**StashNet can't run** means Stash couldn't start the plugin, usually because `python3` is missing.

## Faces

| Row | What to do |
|---|---|
| **Face databases** | Your library, plus any external database. **Add** an [external source](../features/performer-identification.md#external-sources) (female StashDB and FansDB performers), or a database `.zip` or [index](../developers/database-format.md#index) by web address with **Add database**; an index lists its databases to **Add**, each with its version and date, and keeps them up to date. For a local `.zip`, the card says which folder to unzip it into. **Remove** deletes a database added by link or from an index, StashDB/FansDB, or an index with its databases, after you confirm. |
| **Scene covers** | **Generate missing**, and **Turn on** for new scenes. |
| **Performers with a picture** | Give performers a profile picture. |
| **Scenes with performers** | Add performers to scenes. |
| **How should StashNet learn faces?** | Shown until you choose: pick one by its first-update time and accuracy, and **Save** ([Speed or accuracy](../features/face-learning.md#speed-or-accuracy)). |
| **Face learning** | Your choice. **Change** shows the choices again. |
| **Face gallery** | **Update faces**, once face learning is chosen. With **Face databases only**, it reads nothing and only keeps the face databases up to date. |

## Visual search

| Row | What to do |
|---|---|
| **Scrubber sprites** | **Generate missing**, and **Turn on**. The most important row. |
| **Image thumbnails** | **Generate missing**, and **Turn on**. |
| **Marker screenshots** | **Generate missing**, if you use markers. |
| **Search index** | **Update index** once the rows above are **OK**. |
| **Text read** | With **Read text in frames** on: the scenes and images whose text is read for [Text Reading](../features/text-reading.md), and how many the next update reads. |

StashNet uses the sprites, covers, thumbnails and screenshots Stash already made. **Generate missing** runs Stash's own Generate task for the ones that are missing only, and **Turn on** ticks the option under Stash's **Scan**, so new files get them; neither is a StashNet job.

A button says **Queued** until the job is done; progress is under **Settings → Tasks**.

## Items to fix

Listed at the bottom of each column, with a **List** button and the reason under each item. **File is missing:** restore the file, or remove it with **Settings → Tasks → Clean**. **Failed to index** or **text couldn't be read:** press **Update index** again.

Then try each feature in the [Playground](playground.md).
