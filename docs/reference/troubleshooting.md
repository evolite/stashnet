# Troubleshooting

Start with [the StashNet page](#the-stashnet-page) in Stash: it shows what is missing or still to run, and has the buttons to fix it.

## The StashNet page

Open it from **Settings → Tools → StashNet**, and work down it until no row you care about says **Fix** or **Run**.

!!! note
    The page needs a StashNet version newer than 0.12.2. If **StashNet** isn't under **Tools**, update the plugin and reload the browser tab.

![The StashNet page on a new Stash: requirements at the top, then a Faces column and a Visual search column](stashnet-page.png)

Open it once you've [installed StashNet](../getting-started/tldr.md) and Stash has scanned your content. The first time, Immich ML downloads its models (about 2.4 GB), so **Checking your library…** can stay up for a few minutes.

### Playground

**Settings → Tools → StashNet playground** tries Identify, Search, Similar, Duplicates and For you: choose one and press **Run**. It runs `health` when it opens and lists what's wrong. Each test has an input of its own (your newest scene, all clips, or a fixed phrase). To test something else, type to search your library or paste a Stash link: a scene, image or performer for Identify, a scene, image or marker for Similar, a scene or image for Duplicates. Search takes your own words and looks in scenes, images and markers; untick what you don't want. The answer shows as pictures, as JSON and as code for [your own plugin](../developers/plugin-api.md).

### What the badges mean

| Badge | Meaning |
|---|---|
| **OK** | Done. |
| **Fix** | Something is missing or switched off. |
| **Run** | A StashNet task has work to do. |
| **Info** | Nothing you have to do. |

### Requirements

| Row | If it says Fix |
|---|---|
| **Immich ML** | **Not reachable:** check the container runs and that **Immich ML address** in StashNet's settings is right. **A model doesn't load:** the line under it says why. See [Troubleshooting](#immich-ml-isnt-reachable). |
| **numpy** | See [numpy couldn't be installed](#numpy-couldnt-be-installed). The rest of the page appears once it's installed. |

If the page shows only **StashNet can't run**, Stash couldn't run the plugin, usually because `python3` isn't available to it. The line under it says why.

### Faces

Skip this column if you only want visual search.

#### Face databases

**Your library** is what StashNet learns from your own performers. To also get suggestions for people who aren't in your Stash, turn on [external sources](../features/external-sources.md) in the plugin's settings, or paste a link to a database and press **Add database**. Then press **Update faces**.

#### Steps

| Row | What to do |
|---|---|
| **Scene covers** | Press **Generate**. Press **Turn on**, if it's there, so Scan makes covers for new scenes. |
| **Performers with a picture** | Give your performers a profile picture, for example with Stash's performer tagger. |
| **Scenes with performers** | Add performers to your scenes. The more you add, the better suggestions get. |
| **Face gallery** | Do the three rows above first, then press **Update faces**. |

### Visual search

Skip this column if you only want performer suggestions.

| Row | What to do |
|---|---|
| **Scrubber sprites** | Press **Generate**, and **Turn on** if it's there. The most important row: visual search reads each scene from its sprite. |
| **Image thumbnails** | Press **Generate**, and **Turn on** if it's there. |
| **Marker screenshots** | Press **Generate**, if you use markers. |
| **Search index** | Press **Update index** once the rows above are **OK**. The first run can take hours on a large library. |

Why each picture matters: [Your Stash library](../getting-started/stash-library.md).

### While something runs

A button says **Queued** until Stash has finished the job, then the page checks again. Follow the progress under **Settings → Tasks**. You can leave the page: reopen it to check again.

### Items to fix

Things that concern single items show up at the bottom of each column, with a **List** button that links to them.

| Row | What to do |
|---|---|
| **Items the face gallery couldn't read** | The line under each item says why. |
| **Markers starting after their video ends** | Move or delete the marker. |
| **Items that can't be read** | The line under each says why. **File is missing:** put the file back, or remove its entry with **Settings → Tasks → Clean** (turn on **Dry Run** first to see what it would remove). A broken file needs replacing. |
| **Items that failed to index** | Press **Update index** again. |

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
