# Face Learning

StashNet learns each performer's face from their profile picture and the scenes and images they're added to. Run **Update faces** in [Tools → StashNet](../tools/stashnet.md) (the **Update face gallery** task). Each run reads only what's new. What a run has read is saved every minute, so a stopped run's next one reads only the rest.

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
2. **Scenes and images** they're in add more: up to 8 scenes (5 frames each) and 12 images per performer, those where they're alone first. A face is learned when it's large and clear and looks clearly more like this performer than anyone else. Up to 16 faces each; near-copies are skipped.
3. **No profile picture:** the same face in 3 frames where they're the only performer becomes their first.
4. **Matching** uses each performer's average face, one per performer, so the number of faces doesn't slow it down.

Once a performer has reached those limits, later scenes aren't read for them, and their faces stay as they are.

Add every performer in a scene to it, so each face can be placed. Why faces from scenes match better: [Accuracy](../reference/accuracy.md#faces-per-performer).

## Speed or accuracy

Before the first update, choose how much StashNet reads under **Faces**, at the top of [Tools → StashNet](../tools/stashnet.md). Bars beside the choices compare how often each names the right performer and how long its first update takes, for your number of performers. Click **Faces** to open them again and change it. Until a choice is made, nothing is read; **Off** turns faces off altogether.

| Faces | First update, 1,000 performers, 4 CPU cores | Right performer | Read per performer |
|---|---|---|---|
| **Face databases only** | seconds | 80%, wrong 15% of the time (6% with One scene per performer) | nothing |
| **One scene per performer** | ~12 min | 91%, twice the wrong of reading the files | profile picture and one scene (where they're alone first), else one image, from the previews Stash made |
| **All scenes and images** | GPU: ~10 min | 93% | profile picture, up to 8 scenes and 12 images, from the previews Stash made |
| **All, full size** | GPU: ~10 min | 93% | as All scenes and images, from the video and image files: twice the faces, about as often right |

On a NAS or a CPU, choose **One scene per performer**. It reads only what Stash generated: a scene's cover, marker screenshots and preview video, a clip's preview and a still image's thumbnail, all in Stash's generated folder. **All scenes and images** reads as much, from the same generated files; **All, full size** reads the video and image files themselves: on a NAS, over the network. It's for files on a local disk, where cutting frames from them is quicker than downloading Stash's previews (8.5 against 10.5 min on the test library), with about the same accuracy. A scene, clip or image Stash made no preview or thumbnail for is read from its file at every choice, so generate them first ([Your Stash library](../getting-started/stash-library.md)). With **Face databases only**, suggestions come only from the face databases you added ([external sources](performer-identification.md#external-sources)): your performers are named when Stash links them to StashDB or FansDB, or when exactly one entry there has their name or alias. Performers on neither site, or in a database you didn't add, aren't suggested. Measured with 8 frames on held-out scenes: [Accuracy](../reference/accuracy.md#speed-or-accuracy).

Faces learned before are kept when you switch to a faster choice. Switching back reads only what wasn't read yet, except that **All, full size** reads again, from the files, what was read from previews. A library with faces learned before StashNet 0.18.0 starts on **All, full size**: before 0.18.0, faces were read from the files.

## Add faces yourself

- **Drop folder:** photos in `<stash config>/stashnet/faces/<Performer name>/`. A new name adds a new person.
- **[External sources](performer-identification.md#external-sources):** StashDB and FansDB: female, male and other genders, each its own database. Enough on their own with **Face databases only** ([Speed or accuracy](#speed-or-accuracy)).
- **Premade databases:** paste the web address of a `.zip` or an index (which keeps its databases up to date) under **Add database** in [Tools → StashNet](../tools/stashnet.md), and remove it there with **Remove**; or unzip a local one into `<stash config>/stashnet/external/<name>/` ([Database Format](../developers/database-format.md)).

## Auto-update

**Auto-update** runs **Update face gallery**, **Update search index** and **Read text** right after you add or edit a performer, scene, image or marker, so new items are found within minutes. **Read text** waits until **Update search index** has ended. Each runs only once you've run it yourself the first time, as a first run can take hours; text read by **Update search index** before StashNet 0.19.0 counts for **Read text**. With **Face databases only**, a face database you added is enough, as the face update then reads nothing.

- **Bulk edits run it twice at most:** edits made while it runs queue one more round when it ends.
- **Only what changed is read.** With nothing new, an update takes seconds.
- **Once a day without edits,** a plugin opening StashNet (`health`) runs it too, which downloads new external sources.
