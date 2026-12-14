# Text Reading (OCR)

StashNet reads the text in every scene, clip and image once (watermarks, website addresses, account handles, title cards, captions) and keeps it. The [`text`](../developers/plugin-api.md#text) mode finds items by it. The [`studio`](../developers/plugin-api.md#studio) mode suggests [studios](#studios) from it.

![How text in frames is read and found. During Read text, five keyframes of each scene and clip are averaged into one picture, where a watermark stays sharp while the picture blurs; PP-OCRv5 on the ML server reads it, and the five frames one by one only if it names no studio; only the text is stored. The text mode then answers from what's stored: one item's text and account handles, the items whose text contains some words, or the studios and performers each item names, never a host's.](../text-flow.svg)

**Needs:** **Text reading** on (Features on Tools → StashNet), and an ML server with the OCR model: Immich ML, or [stashnet-ml](https://evolite.github.io/stashnet-ml/) 0.3 or later. [Visual search](content-indexing.md) is optional ([Studios](#studios) says what it changes).

**Run it:** **Read text** in [Tools → StashNet](../tools/stashnet.md). Its **Text read** row shows how many items are read and how many the next run reads. Later runs read only new or changed files. [Auto-update](performer-learning.md#auto-update) runs it after **Update search index**. Results are saved every minute, so a stopped run keeps them.

**Try it:** [StashNet Playground](../tools/playground.md) → **Text** or **Studio**. API: [`text`](../developers/plugin-api.md#text) returns one item's text, the items whose text contains some words (case, spaces and punctuation ignored), and the studios and performers each item names.

!!! tip "Build on it"
    StashNet doesn't do these itself. A plugin can:

    - **Search what's on screen:** words in title cards and captions ([`text`](../developers/plugin-api.md#text) with `query`).
    - **Find more of a performer:** search their account handle, for clips not yet added to them.
    - **Suggest performers:** whose name or handle is on screen (`names: ['performer']`).
    - **Fill in missing studios:** apply the sure guesses from [`studio`](../developers/plugin-api.md#studio).
    - **Check new scrapes:** compare a scraper's studio with the one on screen.

## Previews or files

Set under **Text reading** at the top of [Tools → StashNet](../tools/stashnet.md):

- **Previews** reads each scene's preview (640×360) and each still's thumbnail.
- **Full size** reads the video and image files, at up to 1280 px. It names more studios right, because small watermarks are unreadable at 640×360.

On a NAS, **Previews** reads no scene or image file over the network. Clips are read from their files either way, as a clip's preview is only its first 30 s. Changing the choice reads every scene and still image again. Measured in [Accuracy](../reference/accuracy.md#text-from-previews-or-files).

## Longest scene or clip

Under **Text reading**, when it's on: **All** (the default), **1 h**, **30 min**, **10 min** or **3 min**. *Read text* skips scenes and clips longer than that. Images are always read. Text already read from a longer scene is kept, and its studio is still guessed from it.

Asking for the text of a scene that's too long answers `too_long` ([Troubleshooting](../reference/troubleshooting.md#text-search-finds-nothing)). With **Visual search** on, its studio is still guessed from what it looks like.

## Names in the text

Matching happens when you ask, so a new studio or alias needs no new read.

- **Studios** by name, alias or website (`brightwave` from `brightwave.tv`). **Performers** by name, alias or the end of a link on their page (`ann_rose` from `instagram.com/ann_rose`). Case, spaces and punctuation are ignored. Names under 5 characters don't count.
- **Hosts never count:** video sites and social networks (Instagram, Reddit, Twitter, TikTok). The word after a host, or after `@`, is read as an account handle.
- **Tags aren't matched.** Tag names are rarely on screen.

## Studios

[`studio`](../developers/plugin-api.md#studio) suggests which studio made a scene or clip, from two signals:

![How a studio is guessed. The watermark: a studio named in the text read in the item, never a host such as Instagram or a video site. The look: the studios of the 25 most alike items in the search index, hosts left out, which needs no text. The guess: a watermark wins and is sure; else the look, sure when over half the neighbours share its studio, otherwise with its share to judge by.](../studio-flow.svg)

1. **The watermark:** a studio named in the text (see above).
2. **The look:** the studios of the 25 scenes (or images) that look most alike, from the [content index](content-indexing.md). Hosts don't count. Needs no text. With **Visual search** off, only watermarks guess.
3. **The guess:** a watermark wins and is sure. Otherwise the look's studio is sure when over half the neighbours share it. Below that, its share shows how much to trust it.

`which: 'missing'` lists items without a studio (or with a host as studio) that have a guess. `which: 'differs'` lists items whose watermark names another studio than the one in Stash, parent and children aside.

On a real library of 60 scenes with a known studio ([issue #29](https://github.com/evolite/stashnet/issues/29)), adding the look where no watermark was read gets **50 of 60 right**. Without text, trust only the sure guesses. Most misses are watermarks that don't match a studio's name: words split in two, short names, a network's logo, or only a site's handle.

## The model

PaddleOCR's `PP-OCRv5_mobile`, downloaded by Immich ML by default and served by stashnet-ml too. Text is found at `maxResolution` 736 and kept at a recognition score of 0.8 or more. On Immich ML with ROCm it takes about 3 GB. The first use takes a few minutes to prepare, again for each new picture size.

!!! info "Licence"
    PP-OCRv5 is by PaddlePaddle, licensed [Apache-2.0](https://www.apache.org/licenses/LICENSE-2.0). See [Model licences](../getting-started/configuration.md#model-licences).

## Size and speed

The text goes in `<stash config>/stashnet/search/text.json`, a few hundred bytes per item. Reading takes about 1.5 s per item on a GPU and 2 s on a CPU, mostly ffmpeg getting the frames. **Read text** reads several at once ([Performance](../reference/performance.md#text-reading)). Failed items retry on the next run. Unreadable files wait in `text-failed.json` until they change. Asking reads nothing: `text` answers in about a second for a whole library, `studio` in a few seconds.
