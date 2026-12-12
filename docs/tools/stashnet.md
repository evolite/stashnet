# StashNet

StashNet's health check: what works, what's missing, and a button for each step left. Open **Settings → Tools → StashNet**, or [localhost:9999/plugins/stashnet](http://localhost:9999/plugins/stashnet). Work down it until no row you need says **Fix** or **Run**.

![Tools → StashNet on a new Stash: requirements at the top, then a Faces column and a Visual search column](stashnet.png)

The first check downloads the ML server's models (2.4 GB), so it can take a few minutes.

| Badge | Meaning |
|---|---|
| **OK** | Done. |
| **Fix** | Missing or switched off. |
| **Run** | A task has work to do. |
| **Info** | For your information. |

## Requirements

- **ML server** (Immich ML or stashnet-ml): reachable, and both models load. Otherwise the row says why; see [Troubleshooting](../reference/troubleshooting.md#immich-ml-isnt-reachable).
- **numpy:** installed on first run. See [numpy couldn't be installed](../reference/troubleshooting.md#numpy-couldnt-be-installed).

**StashNet can't run** means Stash couldn't start the plugin, usually because `python3` is missing.

## Faces

| Row | What to do |
|---|---|
| **Face databases** | Your library, plus any external database. **Add** an [external source](../features/performer-identification.md#external-sources) (female StashDB and FansDB performers), or a database `.zip` or [index](../developers/database-format.md#index) by web address with **Add database**; an index lists its databases to **Add**, each with its version and date, and keeps them up to date. For a local `.zip`, the card says which folder to unzip it into. **Remove** deletes a database added by link or from an index, StashDB/FansDB (and turns its setting off), or an index with its databases, after you confirm. |
| **Scene covers** | **Generate**, and **Turn on** for new scenes. |
| **Performers with a picture** | Give performers a profile picture. |
| **Scenes with performers** | Add performers to scenes. |
| **Face gallery** | **Update faces**. |

## Visual search

| Row | What to do |
|---|---|
| **Scrubber sprites** | **Generate**, and **Turn on**. The most important row. |
| **Image thumbnails** | **Generate**, and **Turn on**. |
| **Marker screenshots** | **Generate**, if you use markers. |
| **Search index** | **Update index** once the rows above are **OK**. |

A button says **Queued** until the job is done; progress is under **Settings → Tasks**.

## Items to fix

Listed at the bottom of each column, with a **List** button and the reason under each item. **File is missing:** restore the file, or remove it with **Settings → Tasks → Clean**. **Failed to index:** press **Update index** again.

Then try each feature in the [Playground](playground.md).

## AI apps

| Row | What to do |
|---|---|
| **Allow AI apps (MCP)** | **Turn on** to let AI apps such as Claude Desktop use StashNet. They only read. |
| **Connected** | The AI apps that have connected, and when. **Not yet** until one has. |

Under them, choose your app and **Copy** its setup, ready for this Stash's folders and Python. See [AI apps (MCP)](mcp.md).

