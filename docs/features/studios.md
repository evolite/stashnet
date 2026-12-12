# Studios

Which studio made a scene or clip, from the text burned into it (a watermark, a website address) and from the studios of the scenes that look most like it. The same text also finds scenes by what's written on screen, and the performers it names. StashNet suggests; it changes nothing in Stash.

**Needs:** the [content index](content-indexing.md), **Read text in frames** on (Stash → Settings → Plugins → StashNet), and an ML server with the OCR model: Immich ML, or [stashnet-ml](../reference/stashnet-ml.md) 0.3 or later. Then run *Update search index*.

**Try it:** [StashNet Playground](../tools/playground.md) → **Studio** or **Text**. API: [`studio`](../developers/plugin-api.md#studio) and [`text`](../developers/plugin-api.md#text).

![How text in frames is read and used. During Update search index, five keyframes of each scene and clip are averaged into one picture, where a watermark stays sharp while the picture blurs; PP-OCRv5 on the ML server reads it, and the five frames one by one only if it names no studio; only the text is stored. The text mode finds items by their text and the studios and performers it names, by name, alias, website or handle, never a host's. The studio mode adds the look, the studios of the 25 most alike items: a watermark wins and is sure, else the look, sure when over half the neighbours share it.](../text-flow.svg)

!!! tip "Build on it"
    StashNet doesn't do these by itself, but a plugin you write could:

    - **Fill in missing studios.** Apply the sure guesses of [`studio`](../developers/plugin-api.md#studio), and show the rest for a click.
    - **Find more of a performer.** Search the text for their account handle ([`text`](../developers/plugin-api.md#text) with `query`) to find clips that show it but don't have them added yet.
    - **Search what's on screen.** A search box for words in title cards and captions, next to StashGifs' visual search.

## How it works

1. **Reading:** *Update search index* reads each new or changed scene and clip once. Five keyframes, from start to end, are averaged into one picture: the picture blurs, but a watermark in a corner stays sharp, so one OCR call reads it. Only if that names no studio are the five frames read one by one. A still image is read as it is. Only the text is kept.
2. **Watermarks:** the text is matched against every studio's name, aliases and website (`brazzers` from `brazzers.com`), ignoring case, spaces and punctuation. Names under 5 characters don't count.
3. **Hosts:** OnlyFans, Fansly, RedGifs, Pornhub, ManyVids, Reddit, XVideos, Instagram, Twitter and TikTok put other people's work online, so their names never count as a studio, and a studio named after one counts as no studio. The word after one, or after `@`, is read as an account handle.
4. **The look:** the studios of the 25 scenes (or images) that look most alike. Hosts don't count, and the share is of the neighbours that have a studio.
5. **The guess:** a watermark wins and is sure. Without one, the look's studio is sure when more than half the neighbours share it; below that, its share says how much to trust it.

Steps 2 and 3 work for performers too: [`text`](../developers/plugin-api.md#text) with `names: ['performer']` finds performers whose name, alias or account handle (the end of a link on their Stash page) is on screen. Tags aren't matched: tag names are rarely on screen, and short ones would match words that aren't about the tag.

## Accuracy

Measured on a real library (60 scenes with a known studio, at most 2 per studio; [issue #29](https://github.com/evolite/stashnet/issues/29)):

| From | Right | Wrong | Nothing |
|---|---|---|---|
| The middle frame | 32 | 0 | 28 |
| **Five frames averaged** | **39** | **0** | **21** |
| Five frames, one by one | 41 | 0 | 19 |

Adding the look where no watermark was read: **50 of 60 right**. The look alone was right in 30 of 60, but in 9 of 9 where over half the neighbours shared a studio.

Most misses are watermarks that don't match a studio's name: words split in two, short names, a network's logo, or only an OnlyFans handle.

**Clips:** of 300 clips with RedGifs as their studio, 42 (14 %) show a real studio's watermark (VIXEN.COM, BRAZZERS, JULESJORDAN.COM, ...).

**Speed:** reading takes about 1 s per video (mostly ffmpeg getting the frames) and 0.07 s per OCR call on a GPU; Update search index reads several videos at once. Asking costs no reading: `text` answers in about a second for a whole library. On Immich ML with ROCm the OCR model takes about 5.6 GB, and the first use takes a few minutes to prepare, again for each new picture size.
