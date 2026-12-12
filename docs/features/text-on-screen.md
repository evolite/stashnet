# Text on Screen

What's written in your scenes and clips: watermarks, website addresses, account handles, title cards and captions. StashNet reads it once, then finds scenes by it and names the studios and performers it mentions. It changes nothing in Stash.

**Needs:** the [content index](content-indexing.md), **Read text in frames** on (Stash → Settings → Plugins → StashNet), and an ML server with the OCR model: Immich ML, or [stashnet-ml](../reference/stashnet-ml.md) 0.3 or later. Then run *Update search index*.

**Try it:** [StashNet Playground](../tools/playground.md) → **Text**. API: [`text`](../developers/plugin-api.md#text).

![How text in frames is read and used. During Update search index, five keyframes of each scene and clip are averaged into one picture, where a watermark stays sharp while the picture blurs; PP-OCRv5 on the ML server reads it, and the five frames one by one only if it names no studio; only the text is stored. The text mode finds items by their text and the studios and performers it names, by name, alias, website or handle, never a host's. The studio mode adds the look, the studios of the 25 most alike items: a watermark wins and is sure, else the look, sure when over half the neighbours share it.](../text-flow.svg)

!!! tip "Build on it"
    StashNet doesn't do these by itself, but a plugin you write could:

    - **Search what's on screen.** A search box for words in title cards and captions, next to StashGifs' visual search ([`text`](../developers/plugin-api.md#text) with `query`).
    - **Find more of a performer.** Search for their account handle to find clips that show it but don't have them added yet.
    - **Suggest performers.** Offer the performers whose name or handle is on screen ([`text`](../developers/plugin-api.md#text) with `names: ['performer']`), next to the faces [`identify`](../developers/plugin-api.md#identify) suggests.

## What you can ask

- **One item:** what was read in a scene or image, and the account handles in it.
- **Words:** the scenes and images whose text contains them. Case, spaces and punctuation don't matter, so `vixen.com` finds "VIXEN . COM".
- **Names:** the studios and performers each item's text names. Watermarks are matched to [studios](studios.md), and an account handle to the performer whose name, alias or link ends with it.

## How it works

1. **Reading:** *Update search index* reads each new or changed scene and clip once. Five keyframes, from start to end, are averaged into one picture: the picture blurs, but a watermark in a corner stays sharp, so one OCR call reads it. Only if that names no studio are the five frames read one by one, which finds captions and title cards too. A still image is read as it is. Only the text is kept, and nothing is read again until the file changes.
2. **Names:** a studio counts by its name, aliases or website (`brazzers` from `brazzers.com`), a performer by their name, aliases or the end of a link on their page (`ann_rose` from `onlyfans.com/ann_rose`). Case, spaces and punctuation are ignored, and names under 5 characters don't count.
3. **Hosts:** OnlyFans, Fansly, RedGifs, Pornhub, ManyVids, Reddit, XVideos, Instagram, Twitter and TikTok put other people's work online, so their names never count. The word after one, or after `@`, is read as an account handle.

Tags aren't matched: tag names are rarely on screen (in 2 of 60 scenes tested), and short ones would match words that aren't about the tag.

## Speed

Reading takes about 1 s per video, mostly ffmpeg getting the frames, and 0.07 s per OCR call on a GPU; *Update search index* reads several videos at once. On Immich ML with ROCm the OCR model takes about 5.6 GB, and the first use takes a few minutes to prepare, again for each new picture size. Asking reads nothing: `text` answers in about a second for a whole library.
