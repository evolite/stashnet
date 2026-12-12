# The StashNet page

StashNet's own page in Stash checks your setup, shows what's left to do, and has a button for each step. Open it from **Settings → Tools → StashNet**, or at [localhost:9999/plugins/stashnet](http://localhost:9999/plugins/stashnet) (use your own Stash address if it differs).

Work down the page until no row you care about says **Fix** or **Run**.

![The StashNet page on a new Stash: requirements at the top, then a Faces column and a Visual search column](stashnet-page.png)

The first time, Immich ML downloads its models (about 2.4 GB), so **Checking your library…** can take a few minutes.

## Badges

| Badge | Meaning |
|---|---|
| **OK** | Done. |
| **Fix** | Something is missing or switched off. |
| **Run** | A StashNet task has work to do. |
| **Info** | For your information. |

## Requirements

| Row | If it says Fix |
|---|---|
| **Immich ML** | **Not reachable:** start the container and check **Immich ML address** in StashNet's settings. **A model doesn't load:** the line under it says why. See [Troubleshooting](../reference/troubleshooting.md#immich-ml-isnt-reachable). |
| **numpy** | See [numpy couldn't be installed](../reference/troubleshooting.md#numpy-couldnt-be-installed). The rest of the page appears once it's installed. |

When the page shows only **StashNet can't run**, Stash couldn't start the plugin, usually because `python3` isn't available to it. The line under it says why.

## Faces

For performer suggestions.

**Face databases** lists **Your library**, the faces StashNet learned from your performers, and every external database. To suggest people who aren't in your Stash, turn on [external sources](../features/external-sources.md) in the plugin's settings, or paste a link to a database and press **Add database**. Then press **Update faces**.

| Row | What to do |
|---|---|
| **Scene covers** | Press **Generate**. Press **Turn on**, when it's there, so Scan makes covers for new scenes. |
| **Performers with a picture** | Give your performers a profile picture, for example with Stash's performer tagger. |
| **Scenes with performers** | Add performers to your scenes. The more you add, the better the suggestions. |
| **Face gallery** | Press **Update faces** once the rows above are done. |

## Visual search

For visual search, "more like this", For you and duplicates.

| Row | What to do |
|---|---|
| **Scrubber sprites** | Press **Generate**, and **Turn on** when it's there. The most important row: visual search reads each scene from its sprite. |
| **Image thumbnails** | Press **Generate**, and **Turn on** when it's there. |
| **Marker screenshots** | Press **Generate**, if you use markers. |
| **Search index** | Press **Update index** once the rows above are **OK**. The first run can take hours on a large library. |

Why each picture matters: [Your Stash library](../getting-started/stash-library.md).

## While something runs

A button says **Queued** until Stash has finished the job, then the page checks again. Follow the progress under **Settings → Tasks**. You can leave the page and reopen it later.

## Items to fix

Single items that need attention are listed at the bottom of each column, with a **List** button that links to them.

| Row | What to do |
|---|---|
| **Items the face gallery couldn't read** | The line under each item says why. |
| **Markers starting after their video ends** | Move or delete the marker. |
| **Items that can't be read** | The line under each says why. **File is missing:** put the file back, or remove its entry with **Settings → Tasks → Clean** (turn on **Dry Run** first to see what it would remove). A broken file needs replacing. |
| **Items that failed to index** | Press **Update index** again. |

Once everything is **OK**, try the features in the [Playground](playground.md).
