# Face Learning

StashNet learns each performer's face from their profile picture and the scenes and images they're added to. Run **Update faces** in [Tools → StashNet](../tools/stashnet.md) (the **Update face gallery** task). Each run reads only what's new.

**Try it:** [StashNet Playground](../tools/playground.md) → **Identify**: pick a performer to see whether their learned faces find them.

![How a face is learned: a scene or image with performers added in Stash; large, clear faces in its frames; a face fits when it looks like one of the item's performers, clearly more than its other performers, with no look-alike who isn't on the item; then it is learned, up to 16 per performer without near-copies](../learning.svg)

!!! tip "Build on it"
    StashNet doesn't do these by itself, but a plugin you write could:

    - **Choose profile pictures.** For performers without one, run [`identify`](../developers/plugin-api.md#identify) across their scenes and offer the frame where their face is largest and matches best.
    - **Check performer images.** Before a scraped or downloaded picture becomes a performer's image, `identify` it and keep it only if their face is in it.
    - **Performer chapters.** `identify` a scene at moments across it and add a marker where each performer comes on screen.

    More ideas: [Endless Possibilities](../developers/ideas.md).

## How it works

1. **Profile pictures** give each performer a first face.
2. **Scenes and images** they're in add more: a face is learned when it's large and clear and looks clearly more like this performer than anyone else. Up to 16 faces each.
3. **No profile picture:** the same face in 3 frames where they're the only performer becomes their first.

Add every performer in a scene to it, so each face can be placed.

## Why faces from scenes

A profile picture is one posed, well-lit, front-on shot. The frames you ask about are not: other angles, lighting, make-up, hair, and video quality. Faces learned from your scenes look like those frames, so matching gets easier:

- **More faces help, posed ones don't.** Accuracy rises from 81% with 1 face per performer to 89% with 8 ([Accuracy](../reference/accuracy.md)), but ~16 extra posed profile shots each gave no gain (89.4% → 89.1%). What counts is faces as they look in your videos.
- **Scenes with several performers count too.** Most scenes have more than one person, so StashNet learns from those as well: each face goes to the performer on the scene it clearly looks most like.
- **No profile picture needed.** A performer who's only ever in your scenes still gets faces.
- **Varied, not repeated.** Near-copies of a face it already has are skipped, so a performer's faces cover different scenes, angles and looks.

## Add faces yourself

- **Drop folder:** photos in `<stash config>/stashnet/faces/<Performer name>/`. A new name adds a new person.
- **[External sources](performer-identification.md#external-sources):** StashDB and FansDB, female performers.
- **Premade databases:** paste the web address of a `.zip` or an index (which keeps its databases up to date) under **Add database** in [Tools → StashNet](../tools/stashnet.md), and remove it there with **Remove**; or unzip a local one into `<stash config>/stashnet/external/<name>/` ([Database Format](../developers/database-format.md)).

## Auto-update

**Auto-update every N hours** runs **Update face gallery** when it's due, then **Update search index** once you've built the index. It's checked whenever a performer, scene, image or marker is added or edited, and whenever a plugin calls `health`. It also downloads new external sources.
