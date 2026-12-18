# Text Reading

StashNet reads the text in every scene, clip and image once (watermarks, website addresses, account handles, title cards, captions) and keeps it, to find items by their words and suggest [studios](#studios).

![How text in frames is read and found. During Read text, five keyframes of each scene and clip are averaged into one picture, where a watermark stays sharp while the picture blurs; PP-OCRv5 on the ML server reads it once; only the text is stored. The text mode then answers from what's stored: one item's text and account handles, the items whose text contains some words, or the studios and performers each item names, never a host's.](../text-flow.svg)

**Needs:** **Text reading** on, and an ML server with the OCR model: Immich ML, or [stashnet-ml](https://evolite.github.io/stashnet-ml/) 0.3 or later. [Visual search](content-indexing.md) is optional ([Studios](#studios)).

**Run it:** **Read text** on [the StashNet page](stashnet-page.md); its **Text read** row says how many are read and left. Later runs read only new or changed files, and [Auto-update](performers.md#auto-update) runs it after **Update search index**.

**Try it:** [Playground](../developers/playground.md) → **Text** (and **Studio** under it). API: [`text`](../developers/plugin-api.md#text) (one item's text, the items whose text has some words, the names each item mentions) and [`studio`](../developers/plugin-api.md#studio).

!!! tip "Build on it"
    StashNet doesn't do these itself, but a plugin could:

    - **Search what's on screen:** words in title cards and captions ([`text`](../developers/plugin-api.md#text) with `query`).
    - **Find more of a performer:** search their account handle, for clips not yet added to them.
    - **Suggest performers:** whose name or handle is on screen (`names: ['performer']`).
    - **Fill in missing studios:** apply the sure guesses from [`studio`](../developers/plugin-api.md#studio).
    - **Check new scrapes:** compare a scraper's studio with the one on screen.

## Previews or files

Set under **Text reading** on the StashNet page:

- **Low:** each scene's preview (640×360) and each still's thumbnail. Reads no scene or image file, so nothing over a NAS's network.
- **High:** the video and image files, at up to 1280 px. Names more studios right, as small watermarks are unreadable at 640×360.
- Clips are read from their files either way: a clip's preview is only its first 30 s.
- Changing the choice reads every scene and still image again.

Measured in [Accuracy](../reference/accuracy.md#text-from-previews-or-files).

## Longest scene or clip

**All** (the default), **1 h**, **30 min**, **10 min** or **3 min**, under **Text reading**.

- *Read text* skips longer scenes and clips; images are always read.
- Text already read from a longer scene is kept.
- Asking for a skipped scene's text answers `too_long` ([Troubleshooting](../reference/troubleshooting.md#text-search-finds-nothing)); with **Visual search** on, its studio is still guessed from its look.

## Names in the text

Matched when you ask, so a new studio or alias needs no new read.

| Rule | What it does | Example |
|---|---|---|
| Written as | Case, spaces and punctuation are ignored | `Bright Wave`, `BRIGHTWAVE` and `bright-wave` are the same |
| Shortest name | Names under 5 characters don't count | `Ann` names nobody |
| Studio | Its name, alias or website | `brightwave` from `brightwave.tv` |
| Counters | A label and a number on screen is never a watermark | `SWALLOWED: 72` names no studio Swallowed |
| Website first | A studio written as a site wins over one written as a plain word, yours or one you don't have yet | `PREMIUMBUKKAKE.COM` beats a bare `Swallowed` |
| Website at the root only | A studio that links a page on a network's site isn't named by the network's watermark | `network.com/series/x` names the network, not that series |
| One letter off | A studio name of 8 or more letters also counts with one letter misread, missing or extra, when no studio is written exactly, also in a logo stacked on two lines | `Brightwaves` for Brightwave |
| Studios you don't have | A watermark of a studio from the list StashNet ships (about 15,000): only by a name of 8 or more letters or its website, never by a handle | `new_studio`, ready to add |
| Your studio first | One of yours wins unless the listed one's name holds it | Studio X Raw over your Studio X |
| Performer | Their name, alias or the end of a link on their page | `ann_rose` from `instagram.com/ann_rose` |
| Performer you don't have | A handle that names nobody in your Stash, found as a name or alias in your [performer indexes](performers.md#your-own-indexes): only a handle of 8 or more letters, or with a digit, an underscore or a capital inside | `u/soika_here` gives `new_performer`; `u/brenda` gives nobody |
| Hosts | Video sites and social networks are never a studio; their handles are read (below) | `REDGIFS` alone names nothing |
| Tags | Not matched: their names are rarely on screen | |

### Account handles

| Written as | Example | Host |
|---|---|---|
| A host's site, then the handle | `onlyfans.com/ann_rose`, `instagram/ann_rose`, `fansly: ann_rose` | that host |
| The same with a profile word in between | `reddit.com/user/ann_rose`, `pornhub.com/model/ann_rose`, `…/channel/`, `…/profile/`, `…/creator/` | that host |
| A host's site as OCR misreads it | `OniyFans.com/ann_rose` (a letter off, for OnlyFans, ManyVids and Instagram), `yFans.com/…` (cut off at the left, 5 letters or more), `OnlyFan5.com/…`, `OnlyFans,com/…`, `OnlyFans com/…`, `fansly.co.uk/…` | that host |
| A cam site, then the handle | `chaturbate.com/ann_rose` | the cam site |
| A host's name, a space, the handle | `OnlyFans Mary_VX` (only when the word ends its line or has a digit, an underscore or a capital inside) | that host |
| Reddit's user form | `u/ann_rose`, `/u/ann_rose` | Reddit |
| Instagram's short form | `IG: ann_rose`, `insta:ann_rose` | Instagram |
| OnlyFans' short form | `OF: ann_rose` (with the colon, so "proud of @ann" isn't one) | OnlyFans |
| X | `x.com/ann_rose` | Twitter |
| Fansly's short links | `fans.ly/ann_rose` | Fansly |
| `@` | `@ann_rose` | none |

The hosts are OnlyFans, Fansly, RedGifs, Pornhub, ManyVids, Reddit, XVideos, Instagram, Twitter, TikTok, Patreon, Fanvue and VK, and the sites that repost clips (PornFans, XXXTik, FanFapper, OurLiveChat), unless you set your own. A short form counts only while its host is one of them.

- A studio named as a host's site (`pornfans.net`) is a host too.
- **Cam sites** (Chaturbate, Stripchat, CamSoda, MyFreeCams, BongaCams) are studios, not hosts, but the word after their site is the performer's handle.
- A fragment of a handle read beside the whole one (`soika` beside `soika_here`) is left out.
- A handle of 8 or more letters one OCR error from a performer's (`lilah_Iovesyou`) still finds them.
- **Links:** each item comes with the places its text points at: a handle's profile page (`onlyfans.com/ann_rose`, `reddit.com/user/ann_rose`, `x.com/ann_rose`…), a subreddit (`r/CamDolls`) and the site of a studio it names: from that studio's own links in Stash or the known-studios list, else the site as written when it is the studio's name exactly (`TEAMSKEET.COM`), never a misread one. A handle after `@` alone, or on a host without profile pages (ManyVids, XVideos, the reposting sites), gets no link.
- **Face suggestions:** a suggested performer whose handle is on screen comes with that `handle` ([`identify`](../developers/plugin-api.md#identify)): face and handle agree, so it's all but sure.

## Studios

![How a studio is guessed. The watermark: a studio named in the text read in the item, never a host such as Instagram or a video site. The look: the studios of the 25 most alike items in the search index, hosts left out, which needs no text. The guess: a watermark wins and is sure; else the look, sure when over half the neighbours share its studio, otherwise with its share to judge by.](../studio-flow.svg)

1. **The watermark:** a studio named in the text.
2. **The look:** the studios of the 25 most alike scenes (or images) in the [content index](content-indexing.md), hosts left out. Needs no text; with **Visual search** off, only watermarks guess.
3. **The guess:** a watermark wins and is sure. Otherwise the look is sure when over half the neighbours share its studio; below that, its share says how much to trust it.

- `which: 'missing'`: items without a studio (or with a host as studio) that have a guess.
- `which: 'differs'`: items whose watermark names another studio than Stash's, parent and children aside.
- With the look added, 50 of 60 scenes got the right studio ([issue #29](https://github.com/evolite/stashnet/issues/29)). Without text, trust only the sure guesses.
- Most misses are watermarks that don't match a studio's name: split words, short names, a network's logo, only a site's handle.
- **Cam recordings:** an item showing the Lovense overlay of a cam stream is one (`cam`). Its look takes a cam site among the alike items, and a look of any other studio isn't sure.
- **Text that names nothing:** [`unmatched`](../developers/plugin-api.md#unmatched) lists the watermarks that recur across your library but name no studio or performer you have, most items first, with the known studio one names, if any. Add that studio or an alias once, and every item showing it finds it.
- **Known reads ship with StashNet,** in two files kept apart from the code:
    - `studio_reads.json`: how studios' watermarks read (POV Master for POV Masters), by the studio's stash-box id. They count for the studio, in your Stash or not.
    - `handle_reads.json`: how performers' handles read, by the performer's stash-box id. They count as handles of the performer in your Stash linked to that id.
    - Each entry is `"<stash-box id>": {"name": ..., "reads": [...]}`: the name is only for people reading the file. Only reads seen in real libraries go in, and no ordinary words, since they count in every library.
- **Studios you don't have yet:** StashNet ships a list of about 15,000 known studios and networks, updated for every release, so updating StashNet brings the newest studios. A watermark of one that isn't in your Stash comes back as `new_studio`, with its parent network and a link to add it, instead of no guess. A listed studio counts only by a name of 8 or more letters or its website (`studio.com`, not `studio`), never by a handle after a host. One of your own studios wins unless the listed one's name holds it (Studio X Raw over your Studio X).

## The model

- PaddleOCR's `PP-OCRv5_mobile`, Immich ML's default, served by stashnet-ml too. Licence: Apache-2.0 ([Model licences](../getting-started/configuration.md#model-licences)).
- Text is found at `maxResolution` 736 and kept at a recognition score of 0.8 or more.
- On Immich ML with ROCm it takes about 3 GB; the first use of each picture size takes a few minutes to prepare.

## Size and speed

- About 1.5 s per item on a GPU and 2 s on a CPU, mostly ffmpeg getting the frames; several at once ([Performance](../reference/performance.md#text-reading)).
- Stored in `<stash config>/stashnet/search/text.db` (SQLite): a few hundred bytes per item, saved every minute. Before 0.23.0 it was `text.json`; the first run moves it in and keeps the old file as `text.json.bak`.
- Failed items retry on the next run; unreadable files wait in `text-failed.json` until they change.
- Asking reads nothing: `text` answers in about a second, `studio` in a few.
