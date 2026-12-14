# Performer Learning

StashNet learns each performer from their profile picture and the scenes and images they appear in. Run **Update performers** (the **Update performer gallery** task) in [Tools → StashNet](../tools/stashnet.md). Each run reads only what's new. Progress is saved every minute, so a stopped run's next one picks up where it left off.

**Try it:** [StashNet Playground](../tools/playground.md) → **Identify**: pick a performer to see whether what StashNet learned finds them.

![How a performer is learned: a scene or image with performers added in Stash; large, clear people in its frames; one fits when it looks like one of the item's performers, clearly more than its other performers, with no performer who isn't on the item looking as much like it; then it is learned, up to 16 per performer without near-copies](../learning.svg)

!!! tip "Build on it"
    StashNet doesn't do these by itself, but a plugin you write could:

    - **Choose profile pictures.** For performers without one, run [`identify`](../developers/plugin-api.md#identify) across their scenes and offer the frame where they're largest and match best.
    - **Check performer images.** Before a scraped or downloaded picture becomes a performer's image, `identify` it and keep it only if the performer is in it.
    - **Performer chapters.** `identify` a scene at moments across it and add a marker where each performer comes on screen.

## How it works

1. **Profile pictures** give each performer a first picture.
2. **Scenes and images** add more: up to 8 scenes (5 frames each) and 12 images per performer, those where they're alone first. A picture is learned when it's large, clear, and clearly more like this performer than anyone else. Up to 16 each; near-copies are skipped.
3. **No profile picture:** the same person in 3 frames where they're the only performer becomes their first.
4. **Matching** uses an average per performer, so the number of pictures doesn't slow it down.

Once a performer reaches those limits, later scenes aren't read for them. Add every performer in a scene, so each person can be placed.

## Speed or accuracy

Before the first update, choose how much StashNet reads under **Performers**, at the top of [Tools → StashNet](../tools/stashnet.md). The bars beside the choices compare how often each names the right performer and how long the first update takes, for your number of performers. Click **Performers** to change it later. Until you choose, nothing is read. **Off** turns performer learning off.

- **Performer indexes only:** reads no files. Suggestions come only from the performer indexes you add. Least accurate.
- **One scene per performer:** right about 9 times in 10. Reads what Stash generated: a scene's cover, marker screenshots and preview video, a clip's preview and a still image's thumbnail. On a NAS or a CPU, choose this.
- **All scenes and images:** right about 9 times in 10 too. Reads as much, from the same generated files.
- **All, full size:** reads the video and image files themselves, which on a NAS means over the network. For files on a local disk, where cutting frames is quicker than downloading Stash's previews. Learns about twice as many pictures, and is about as often right.

A scene, clip or image with no Stash preview or thumbnail is read from its file at every choice, so generate them first ([Your Stash library](../getting-started/stash-library.md)). With **Performer indexes only**, a performer is suggested when an index links them by stash-box ID, or when exactly one entry has their name or alias. Performers that no index you added links to aren't suggested.

What was learned before is kept when you switch to a faster choice. Switching back reads only what wasn't read yet. The exception is **All, full size**, which reads again from the files what was read from previews.

## Add pictures yourself

- **Drop folder:** photos in `<stash config>/stashnet/faces/<Performer name>/`. A new name adds a new performer.
- **[Performer indexes](performer-suggestions.md#your-own-indexes):** add yours under **Performers → Indexes** in [Tools → StashNet](../tools/stashnet.md), by pasting the web address of a `.zip` or a catalog and pressing **Add**, or by unzipping one into `<stash config>/stashnet/external/<name>/` ([Index Format](../developers/index-format.md)). Enough on their own with **Performer indexes only** ([Speed or accuracy](#speed-or-accuracy)).

## Auto-update

**Auto-update** runs **Update performer gallery**, **Update search index** and **Read text** right after you add or edit a performer, scene, image or marker, so new items are found within minutes. **Read text** waits until **Update search index** has ended. Each runs only once you've run it yourself the first time, as a first run can take hours. With **Performer indexes only**, a performer index you added is enough, as the performer update then reads nothing.

- **Bulk edits run it twice at most:** edits made while it runs queue one more round when it ends.
- **Only what changed is read.** With nothing new, an update takes seconds.
- **Once a day without edits,** a plugin opening StashNet (`health`) runs it too, which checks your catalogs for new indexes.
