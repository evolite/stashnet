# Text Reading (OCR)

StashNet reads the text in every scene, clip and image once (watermarks, website addresses, account handles, title cards and captions) and keeps it. [Studios](studios.md) and the [`text`](../developers/plugin-api.md#text) mode work from it.

![How text in frames is read and used. During Update search index, five keyframes of each scene and clip are averaged into one picture, where a watermark stays sharp while the picture blurs; PP-OCRv5 on the ML server reads it, and the five frames one by one only if it names no studio; only the text is stored. The text mode finds items by their text and the studios and performers it names, by name, alias, website or handle, never a host's. The studio mode adds the look, the studios of the 25 most alike items: a watermark wins and is sure, else the look, sure when over half the neighbours share it.](../text-flow.svg)

**Needs:** the [content index](content-indexing.md), **Read text in frames** on (Stash → Settings → Plugins → StashNet), and an ML server with the OCR model: Immich ML, or [stashnet-ml](../reference/stashnet-ml.md) 0.3 or later.

**Run it:** part of **Update index** in [Tools → StashNet](../tools/stashnet.md) (the **Update search index** task); its **Text read** row says how many items are read. Later runs only read what's new or changed.

**Try it:** [StashNet Playground](../tools/playground.md) → **Text**. API: [`text`](../developers/plugin-api.md#text): one item's text, the items whose text contains some words (case, spaces and punctuation ignored), and the studios and performers each names.

!!! tip "Build on it"
    StashNet doesn't do these by itself, but a plugin you write could:

    - **Search what's on screen.** A search box for words in title cards and captions, next to StashGifs' visual search ([`text`](../developers/plugin-api.md#text) with `query`).
    - **Find more of a performer.** Search for their account handle to find clips that show it but don't have them added yet.
    - **Suggest performers.** Offer the performers whose name or handle is on screen (`names: ['performer']`), next to the faces [`identify`](../developers/plugin-api.md#identify) suggests.

## How it works

1. **Frames are collected:** five keyframes of a scene or clip, from start to end, at up to 1280 px wide. A still image is read as it is.
2. **Averaged into one picture:** the picture blurs, but a watermark in a corner stays sharp, so one OCR call reads it.
3. **Read one by one** only if that names no studio, which finds captions and title cards too.
4. **Only the text is kept,** and nothing is read again until the file changes.

## Names in the text

Matching happens when you ask, so a new studio or alias needs no new read.

- **Studios** by their name, aliases or website (`brazzers` from `brazzers.com`); **performers** by their name, aliases or the end of a link on their page (`ann_rose` from `onlyfans.com/ann_rose`). Case, spaces and punctuation are ignored, and names under 5 characters don't count.
- **Hosts:** OnlyFans, Fansly, RedGifs, Pornhub, ManyVids, Reddit, XVideos, Instagram, Twitter and TikTok put other people's work online, so their names never count. The word after one, or after `@`, is read as an account handle.
- **Tags aren't matched:** tag names are rarely on screen (in 2 of 60 scenes tested), and short ones would match words that aren't about the tag.

## The model

PaddleOCR's `PP-OCRv5_mobile`, which Immich ML downloads by default and stashnet-ml serves too. Text is found with `maxResolution` 736 and kept with a recognition score of 0.8 or more. On Immich ML with ROCm it takes about 5.6 GB, and the first use takes a few minutes to prepare, again for each new picture size.

## Size and speed

The text goes in `<stash config>/stashnet/search/text.json`, a few hundred bytes per item. Reading takes about 1 s per video, mostly ffmpeg getting the frames, and 0.07 s per OCR call on a GPU; *Update search index* reads several videos at once. Items that fail are retried on the next update; unreadable files wait in `text-failed.json` until they change.
