# StashNet

**Your Stash knows who's in it, what's happening in it and what's written on it, the way you tag it.**

A [Stash](https://stashapp.cc) plugin that looks at your scenes, clips and images the way you do: it recognises the people, understands what's shown, and reads the text on screen. Then it answers questions about your library.

## What it does

StashNet enables three features for Stash through an [easy to use API](developers/plugin-api.md):

![StashNet enables three features for Stash: facial recognition names who's on screen, visual search finds a scene by describing it, and text reading (OCR) reads what's written on screen. All three are available through one easy to use API.](features.svg)

## 1. Facial Recognition: who is that?

Pause on a face and StashNet names the performer: right **[83% of the time](reference/accuracy.md#thresholds)**. It knows each performer from how they look in your scenes, not just their profile picture, and can learn from other sources. [Learn more](features/performer-identification.md)

![How a face is learned and matched: StashNet learns each performer's face from your library, then compares the faces in a frame and the frames around it with them, and suggests the closest](identify.svg)

## 2. Visual Search: find it by describing it

Type "red dress", "beach" or "cap and glasses" and find it, down to the moment in a scene. No tags needed. [Learn more](features/visual-search.md)

Search any tag you use, like "Tattoos", and it finds what your tagged items look like, untagged ones too: over twice as well as searching the tag's name ([Your tags](features/visual-search.md#your-tags)).

![How StashNet searches by what is shown. In the background it takes a few stills of every marker, clip, scene and image, turns each into a fingerprint with a picture ML model, and saves them in a search index; it also notes how new clips start, to spot duplicates, and learns a query for each of your tags from the items that carry it. When you search, the name of a learned tag uses that tag's query; other words, a frame, an item or your favourites are turned into the same kind of fingerprint. It compares the query with every picture in the index and ranks each item by its best matching picture.](search-flow.svg)

## 3. Text Reading (OCR): what's written on screen

StashNet reads watermarks, website addresses and handles in your scenes and clips. Find scenes by the words on them, see which studios and performers they name, and get a [studio suggestion](features/text-reading.md#studios) for scenes without one: right for 50 of 60 scenes tested. [Learn more](features/text-reading.md)

![How StashNet reads what's on screen: five frames of a video differ, but its watermark is in the same place in each; averaged into one picture, the picture blurs and the watermark stays sharp, so OCR reads it in one go. Only the text is kept. From it StashNet finds scenes by their words, names the studios and performers they mention, and suggests a studio.](ocr-home.svg)

## Why StashNet

- **It learns from your library.** Not from a fixed list of tags or someone else's photos: it learns each performer's face from your own scenes, and each of your tags from the items you tagged. The more you've tagged, the better it gets.
- **Everything stays on your computer.** Nothing is uploaded, no account, no subscription. Your library is never changed: StashNet suggests, you decide.
- **One plugin, one ML server, for everything.** Faces, search, text and duplicates share one ML server: Immich ML (which you may already run for photos) or stashnet-ml without Docker. A CPU is enough, and any GPU makes it faster: NVIDIA, AMD, Intel or Apple.
- **Fast to keep up to date.** After the first run, updates only look at what's new or changed.
- **Other plugins build on it.** [StashGifs](https://github.com/evolite/stashgifs) and your own plugins use the same answers through the [Plugin API](developers/plugin-api.md).

## Better together

Each feature answers one question. Put together, they answer the questions you actually have:

- **"Who's in this, for sure?"** A face that matches *and* the performer's name or handle on screen is a sure answer.
- **"Which studio made this?"** The watermark on screen, checked against the studio of the scenes that look most like it. StashNet already does this one for you.
- **"Find her on a beach."** Search "beach", and keep the moments where her face is on screen.
- **"Fill in what's missing."** Scenes without performers or a studio get suggestions from all three at once, ready for you to accept.

StashNet gives the answers; a plugin such as [StashGifs](https://github.com/evolite/stashgifs), or one you write, puts them together. Recipes: [Combining calls](developers/plugin-api.md#combining-calls).

## And from the same index

- **[Similar](features/similar.md):** more scenes, clips and moments like this one.
- **[For you](features/for-you.md):** a feed from what you rate highly.
- **[Duplicates](features/duplicate-clips.md):** videos you have twice, at any resolution, quality or length, with the best copy picked.

## Set up in minutes

1. Start an ML server: Immich ML in Docker, or stashnet-ml without.
2. Install StashNet from Stash's plugin list.
3. Open [Tools → StashNet](tools/stashnet.md) and press the button on each row left to do.
4. Try every feature on your own library in the [Playground](tools/playground.md).

[Quick start](getting-started/tldr.md) · [Requirements](getting-started/requirements.md)

!!! note "Licence"
    StashNet is MIT licensed. The `buffalo_l` face model is licensed separately, for non-commercial use only. The PP-OCRv5 text model is Apache-2.0.
