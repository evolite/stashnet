# Text Reading (OCR)

StashNet reads the text in every scene, clip and image once (watermarks, website addresses, account handles, title cards and captions) and keeps it. The [`text`](../developers/plugin-api.md#text) mode finds items by it, and the [`studio`](../developers/plugin-api.md#studio) mode suggests [studios](#studios) from it.

![How text in frames is read and found. During Read text, five keyframes of each scene and clip are averaged into one picture, where a watermark stays sharp while the picture blurs; PP-OCRv5 on the ML server reads it, and the five frames one by one only if it names no studio; only the text is stored. The text mode then answers from what's stored: one item's text and account handles, the items whose text contains some words, or the studios and performers each item names, never a host's.](../text-flow.svg)

**Needs:** **Text reading** on (Features on Tools → StashNet), and an ML server with the OCR model: Immich ML, or [stashnet-ml](../reference/stashnet-ml.md) 0.3 or later. [Visual search](content-indexing.md) isn't needed ([Studios](#studios) says what changes without it).

**Run it:** **Read text** in [Tools → StashNet](../tools/stashnet.md) (the **Read text** task, StashNet 0.19.0 and later; before, **Update search index** read the text). Its **Text read** row says how many items are read and how many the next run reads. Later runs only read what's new or changed; [Auto-update](face-learning.md#auto-update) runs it after **Update search index**. What it reads is saved every minute, so a stopped run keeps it.

**Try it:** [StashNet Playground](../tools/playground.md) → **Text** or **Studio**. API: [`text`](../developers/plugin-api.md#text): one item's text, the items whose text contains some words (case, spaces and punctuation ignored), and the studios and performers each names.

!!! tip "Build on it"
    StashNet doesn't do these by itself, but a plugin you write could:

    - **Search what's on screen.** A search box for words in title cards and captions, next to StashGifs' visual search ([`text`](../developers/plugin-api.md#text) with `query`).
    - **Find more of a performer.** Search for their account handle to find clips that show it but don't have them added yet.
    - **Suggest performers.** Offer the performers whose name or handle is on screen (`names: ['performer']`), next to the faces [`identify`](../developers/plugin-api.md#identify) suggests.
    - **Fill in missing studios.** Apply the sure guesses of [`studio`](../developers/plugin-api.md#studio), and show the rest for a click.
    - **Check new scrapes.** When a scraper sets a studio, compare it with the one on screen.

## Previews or files

Chosen under **Text reading** at the top of [Tools → StashNet](../tools/stashnet.md).

| Text reading | Reads | Studio named right (60 scenes) |
|---|---|---|
| **Previews** | each scene's preview (640×360), each still's thumbnail; clips from their files | 32 |
| **Full size** | the video and image files, at up to 1280 px | 38 |

Previews name a studio less often, not more wrongly (6 wrong either way): small watermarks go unread at 640×360. On a NAS, **Previews** reads no scene or image file over the network. Clips are read from their files with both, as a clip's preview is only its first 30 s. A change of choice reads every scene and still image again. Measured: [Accuracy](../reference/accuracy.md#text-from-previews-or-files).

## Longest scene or clip

Under **Text reading** at the top of [Tools → StashNet](../tools/stashnet.md), when it's on: **All** (the default), **1 h**, **30 min**, **10 min** or **3 min**. *Read text* leaves out scenes and clips longer than that, so a library of long scenes can read only its short clips. Images are always read. Text already read from a longer scene is kept, and its studio is still guessed from it.

Asking for the text of a scene that's too long answers `too_long` ([Troubleshooting](../reference/troubleshooting.md#text-search-finds-nothing)). With **Visual search** on, its studio is still guessed from what it looks like.

## How it works

1. **Frames are collected:** five keyframes of a scene or clip, from start to end, at up to 1280 px wide (from a scene's preview with **Previews**). A still image is read as it is (its thumbnail).
2. **Averaged into one picture:** the picture blurs, but a watermark in a corner stays sharp, so one OCR call reads it.
3. **Read one by one** only if that names no studio, which finds captions and title cards too.
4. **Only the text is kept,** and nothing is read again until the file changes.

## Names in the text

Matching happens when you ask, so a new studio or alias needs no new read.

- **Studios** by their name, aliases or website (`brightwave` from `brightwave.tv`); **performers** by their name, aliases or the end of a link on their page (`ann_rose` from `instagram.com/ann_rose`). Case, spaces and punctuation are ignored, and names under 5 characters don't count.
- **Hosts:** fan sites, clip and video sites, and social networks such as Instagram, Reddit, Twitter and TikTok put other people's work online, so their names never count (the full list is `DEFAULT_HOSTS` in `text.py`). The word after one, or after `@`, is read as an account handle.
- **Tags aren't matched:** tag names are rarely on screen (in 2 of 60 scenes tested), and short ones would match words that aren't about the tag.

## Studios

[`studio`](../developers/plugin-api.md#studio) suggests which studio made a scene or clip, from two signals:

![How a studio is guessed. The watermark: a studio named in the text read in the item, never a host such as Instagram or a clip site. The look: the studios of the 25 most alike items in the search index, hosts left out, which needs no text. The guess: a watermark wins and is sure; else the look, sure when over half the neighbours share its studio, otherwise with its share to judge by.](../studio-flow.svg)

1. **The watermark:** a studio named in the text (see above).
2. **The look:** the studios of the 25 scenes (or images) that look most alike, from the [content index](content-indexing.md). Hosts don't count, and the share is of the neighbours that have a studio. This needs no text, so `studio` works with **Text reading** off too. With **Visual search** off there's no look, and only watermarks guess.
3. **The guess:** a watermark wins and is sure. Without one, the look's studio is sure when more than half the neighbours share it; below that, its share says how much to trust it.

`which: 'missing'` lists the items without a studio (or with a host as studio) that have a guess, and `which: 'differs'` the items whose watermark names another studio than the one in Stash, its parent and children aside.

Measured on a real library (60 scenes with a known studio, at most 2 per studio; [issue #29](https://github.com/evolite/stashnet/issues/29)):

![Studio named in the text, 60 scenes with a known studio, scenes out of 60: the middle frame 32 right, 0 wrong, 28 nothing; five frames averaged 39 right, 0 wrong, 21 nothing; five frames one by one 41 right, 0 wrong, 19 nothing; averaged plus the look where no watermark was read 50 right, 10 wrong or nothing.](../text-studio-accuracy.svg)

Adding the look where no watermark was read: **50 of 60 right**. The look alone was right in 30 of 60, but in 9 of 9 where over half the neighbours shared a studio, so without text, trust only the sure guesses. Most misses are watermarks that don't match a studio's name: words split in two, short names, a network's logo, or only a fan-site handle.

## The model

PaddleOCR's `PP-OCRv5_mobile`, which Immich ML downloads by default and stashnet-ml serves too. Text is found with `maxResolution` 736 and kept with a recognition score of 0.8 or more. On Immich ML with ROCm it takes about 3 GB, and the first use takes a few minutes to prepare, again for each new picture size.

## Size and speed

The text goes in `<stash config>/stashnet/search/text.json`, a few hundred bytes per item. Reading takes about 1.5 s per item on a GPU and 2 s on a CPU, mostly ffmpeg getting the frames; **Read text** reads several at once ([Performance](../reference/performance.md#text-reading)). Items that fail are retried on the next run; unreadable files wait in `text-failed.json` until they change. Asking reads nothing: `text` answers in about a second for a whole library, `studio` in a few seconds (mostly comparing each item with its look-alikes).
