# Set up and check with the StashNet page

StashNet has its own page in Stash that checks your setup and has buttons for what's left to do. Open it from **Settings → Tools → StashNet**, and work down it until no row you care about says **Fix** or **Run**.

!!! note
    The page needs a StashNet version newer than 0.12.2. If **StashNet** isn't under **Tools**, update the plugin and reload the browser tab.

![The StashNet page on a new Stash: requirements at the top, then a Faces column and a Visual search column](setup-page.png)

## Before you open it

1. Add your content to Stash and run **Settings → Tasks → Scan**.
2. Run Immich ML and install the plugin: [Linux](installation-linux.md), [Windows](installation-windows.md) or [Mac](installation-mac.md).

The first time you open the page, Immich ML downloads its models (about 2.4 GB), so **Checking your library…** can stay up for a few minutes.

## What the badges mean

| Badge | Meaning |
|---|---|
| **OK** | Done. |
| **Fix** | Something is missing or switched off. |
| **Run** | A StashNet task has work to do. |
| **Info** | Nothing you have to do. |

## Step 1: Requirements

| Row | If it says Fix |
|---|---|
| **Immich ML** | **Not reachable:** check the container runs and that **Immich ML address** in StashNet's settings is right. **A model doesn't load:** the line under it says why. See [Troubleshooting](../reference/troubleshooting.md#immich-ml-isnt-reachable). |
| **numpy** | See [numpy couldn't be installed](../reference/troubleshooting.md#numpy-couldnt-be-installed). The rest of the page appears once it's installed. |

If the page shows only **StashNet can't run**, Stash couldn't run the plugin, usually because `python3` isn't available to it. The line under it says why.

## Step 2: Faces

Skip this column if you only want visual search.

### Face databases

**Your library** is what StashNet learns from your own performers. To also get suggestions for people who aren't in your Stash, turn on [external sources](../features/external-sources.md) in the plugin's settings, or paste a link to a database and press **Add database**. Then press **Update faces**.

### Steps

| Row | What to do |
|---|---|
| **Scene covers** | Press **Generate**. Press **Turn on**, if it's there, so Scan makes covers for new scenes. |
| **Performers with a picture** | Give your performers a profile picture, for example with Stash's performer tagger. |
| **Scenes with performers** | Add performers to your scenes. The more you add, the better suggestions get. |
| **Face gallery** | Do the three rows above first, then press **Update faces**. |

## Step 3: Visual search

Skip this column if you only want performer suggestions.

| Row | What to do |
|---|---|
| **Scrubber sprites** | Press **Generate**, and **Turn on** if it's there. The most important row: visual search reads each scene from its sprite. |
| **Image thumbnails** | Press **Generate**, and **Turn on** if it's there. |
| **Marker screenshots** | Press **Generate**, if you use markers. |
| **Search index** | Press **Update index** once the rows above are **OK**. The first run can take hours on a large library. |

Why each picture matters: [Your Stash library](stash-library.md).

## While something runs

A button says **Queued** until Stash has finished the job, then the page checks again. Follow the progress under **Settings → Tasks**. You can leave the page: reopen it to check again.

## Items to fix

Things that concern single items show up at the bottom of each column, with a **List** button that links to them.

| Row | What to do |
|---|---|
| **Items the face gallery couldn't read** | The line under each item says why. |
| **Markers starting after their video ends** | Move or delete the marker. |
| **Items that can't be read** | The line under each says why. **File is missing:** put the file back, or remove its entry with **Settings → Tasks → Clean** (turn on **Dry Run** first to see what it would remove). A broken file needs replacing. |
| **Items that failed to index** | Press **Update index** again. |

## After setup

- Set **Auto-update every N hours** (for example `24`) to keep faces and external sources up to date.
- Run **Update index** again after adding content.
- Come back to this page whenever suggestions or search results seem to be missing something.
- Still stuck? [Open an issue](https://github.com/evolite/stashnet/issues) with a screenshot of the page and the StashNet lines from **Settings → Logs**. Check the screenshot and lines for names you'd rather not share.
