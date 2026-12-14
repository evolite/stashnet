# Performers

Suggests the performers in a frame, an image or a whole scene: performers from your library, and performers from your [performer indexes](#your-own-indexes) who aren't in your Stash yet.

StashNet learns each performer from their profile picture and the scenes and images they appear in. Run **Update performers** (the **Update performer gallery** task) in [Tools → StashNet](stashnet-page.md). Each run reads only what's new. Progress is saved every minute, so a stopped run's next one picks up where it left off.

**Needs:** the ML server, and a performer gallery (**Tasks → StashNet: Update performer gallery**) or a performer index. On a NAS, the performer indexes alone are enough: [Speed or accuracy](#speed-or-accuracy).

**Try it:** [StashNet Playground](../developers/playground.md) → **Identify**: pick a performer to see whether what StashNet learned finds them, or try a frame. In [StashGifs](https://github.com/evolite/stashgifs), turn on **Suggest performers**.

!!! tip "Build on it"
    StashNet doesn't do these itself, but a plugin can:

    - **Review your library.** Run [`identify`](../developers/plugin-api.md#identify) on scenes and images without performers, and accept or skip each suggestion. Stash's Identify needs a stash-box fingerprint and skips images; suggestions need neither.
    - **Review only what matters.** Skip anyone who isn't a favourite or is in fewer than, say, 5 of your scenes.
    - **Catch wrong performers.** A performer on a scene that `identify` never finds there may have been added by mistake. List those scenes for a second look.
    - **Tag the right person.** For a tag such as "glasses", [`search`](../developers/plugin-api.md#search) the scene, `identify` the performers on screen at each hit, and tag only them.
    - **Confirm with a name.** A name read by [`text`](../developers/plugin-api.md#text) with `names: ['performer']` is a second signal.
    - **Choose profile pictures.** For performers without one, run [`identify`](../developers/plugin-api.md#identify) across their scenes and offer the frame where they're largest and match best.
    - **Check performer images.** Before a scraped or downloaded picture becomes a performer's image, `identify` it and keep it only if the performer is in it.
    - **Performer chapters.** `identify` a scene at moments across it and add a marker where each performer comes on screen.

## How performers are learned

![How a performer is learned: a scene or image with performers added in Stash; large, clear people in its frames; one fits when it looks like one of the item's performers, clearly more than its other performers, with no performer who isn't on the item looking as much like it; then it is learned, up to 16 per performer without near-copies](../learning.svg)

1. **Profile pictures** give each performer a first picture.
2. **Scenes and images** add more: up to 8 scenes (5 frames each) and 12 images per performer, those where they're alone first. A picture is learned when it's large, clear, and clearly more like this performer than anyone else. Up to 16 each; near-copies are skipped.
3. **No profile picture:** the same person in 3 frames where they're the only performer becomes their first.
4. **Matching** uses an average per performer, so the number of pictures doesn't slow it down.

Once a performer reaches those limits, later scenes aren't read for them. Add every performer in a scene, so each person can be placed.

## Speed or accuracy

Before the first update, choose how much StashNet reads under **Performers**, at the top of [Tools → StashNet](stashnet-page.md). The bars beside the choices compare how often each names the right performer and how long the first update takes, for your number of performers. Click **Performers** to change it later. Until you choose, nothing is read. **Off** turns performer learning off.

- **Performer indexes only:** reads no files. Suggestions come only from the performer indexes you add. Least accurate.
- **One scene per performer:** right about 9 times in 10. Reads what Stash generated: a scene's cover, marker screenshots and preview video, a clip's preview and a still image's thumbnail. On a NAS or a CPU, choose this.
- **All scenes and images:** right about 9 times in 10 too. Reads as much, from the same generated files.
- **All, full size:** reads the video and image files themselves, which on a NAS means over the network. For files on a local disk, where cutting frames is quicker than downloading Stash's previews. Learns about twice as many pictures, and is about as often right.

A scene, clip or image with no Stash preview or thumbnail is read from its file at every choice, so generate them first ([Your Stash library](../getting-started/requirements.md#your-stash-library)). With **Performer indexes only**, a performer is suggested when an index links them by stash-box ID, or when exactly one entry has their name or alias. Performers that no index you added links to aren't suggested.

What was learned before is kept when you switch to a faster choice. Switching back reads only what wasn't read yet. The exception is **All, full size**, which reads again from the files what was read from previews.

## Add pictures yourself

- **Drop folder:** photos in `<stash config>/stashnet/faces/<Performer name>/`. A new name adds a new performer.
- **[Performer indexes](#your-own-indexes):** add yours under **Performers → Indexes** in [Tools → StashNet](stashnet-page.md), by pasting the web address of a `.zip` or a catalog and pressing **Add**, or by unzipping one into `<stash config>/stashnet/external/<name>/` ([Index Format](../developers/index-format.md)). Enough on their own with **Performer indexes only** ([Speed or accuracy](#speed-or-accuracy)).

## Auto-update

**Auto-update** runs **Update performer gallery**, **Update search index** and **Read text** right after you add or edit a performer, scene, image or marker, so new items are found within minutes. **Read text** waits until **Update search index** has ended. Each runs only once you've run it yourself the first time, as a first run can take hours. With **Performer indexes only**, a performer index you added is enough, as the performer update then reads nothing.

- **Bulk edits run it twice at most:** edits made while it runs queue one more round when it ends.
- **Only what changed is read.** With nothing new, an update takes seconds.
- **Once a day without edits,** a plugin opening StashNet (`health`) runs it too, which checks your catalogs for new indexes.

## How suggestions work

![How performers are learned and matched. Build: profile pictures and scenes they're in; 4 stills per scene; buffalo_l finds people and turns each into a 512-d vector; only one of the item's performers is kept; up to 16 each; one average per person in the people list, with the performer indexes you add. Match: a frame; 7 more from 12 seconds around it; the same person followed through every frame; 8 frames averaged with the one on screen counting double; the top 3 at cosine 0.25 or more](../identify.svg)

1. **8 frames are read,** around a moment (`at`, or `?t=` in a link) or across the scene.
2. **People are found** in each frame by the ML server (`buffalo_l`).
3. **Each person is followed** through the frames and scored against everyone. The frame on screen counts double.
4. **Up to 3 performers per person** come back, best first.

![Every picture is a dot, and the same performer's pictures land close together around their average. The 8 frames of a person land near each other; their weighted mean, with the frame on screen counting double, is compared with every average, and the 3 most alike are the suggestions](../performer-map.svg)

Send the frame on screen with its scene for the best results.

## Results

- **`local: true`:** one of your performers.
- **`local: false`:** a performer from one of your performer indexes who isn't in your Stash, with what's needed to add them.
- **Score:** 0 to 1. Above 0.40 is a strong match.
- Each performer appears once. `exclude_ids` leaves out performers already on the item.

Set **Suggest genders** to see only the genders you want; it uses the gender on each performer in Stash. Raise **Match threshold** for fewer, surer suggestions ([Configuration](../getting-started/configuration.md)). With 8 frames, the right performer is suggested about 9 times in 10 ([Accuracy](../reference/accuracy.md)), in under a second on a GPU.

## Your own indexes

A performer index is a set of vectors with the performers they belong to ([format](../developers/index-format.md)). Add yours under **Performers → Indexes** in [Tools → StashNet](stashnet-page.md), by:

- pasting the web address of a `.zip` index and pressing **Add**;
- pasting the web address of a catalog, a list of indexes that is kept up to date, and pressing **Add**; or
- unzipping an index into `<stash config>/stashnet/external/<name>/`.

**Remove** deletes an index again.

Add only the indexes you need: each one is another set of performers a person can be mistaken for. An index can carry stash-box IDs. Its performers are linked to yours by the same ID, or by a name or alias that only one entry has, and StashNet then suggests yours.

With **Performers**: **Performer indexes only**, these linked performers are suggested even when StashNet learns nothing from your library.

!!! info "Personal, non-commercial use"
    The `buffalo_l` model is for personal, non-commercial use. See [Model licences](../getting-started/configuration.md#model-licences).
