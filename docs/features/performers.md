# Performers

Suggests the performers in a frame, an image or a whole scene: from your library, and from your [performer indexes](#your-own-indexes) for people not in your Stash yet. StashNet learns each performer from their profile picture and the scenes and images they're in.

!!! warning "StashNet comes with no indexes"
    StashNet doesn't ship performer indexes, now or ever. Your performer gallery is built from your own library; any other index you make yourself ([Make an index](../developers/index-format.md#make-an-index)) or import.

!!! danger "Indexes are biometric data"
    A performer index holds face embeddings linked to named persons. Such embeddings are biometric data within the meaning of Article 4(14) of the EU General Data Protection Regulation (GDPR) and the UK GDPR, and their processing for the purpose of uniquely identifying a natural person is prohibited under Article 9(1) unless an exception applies, such as the data subject's explicit consent (Article 9(2)(a)).

    Use confined to a purely personal or household activity falls outside the GDPR (Article 2(2)(c)). Publishing, distributing or otherwise making an index available to others does not, and may constitute unlawful processing of special category data.

    In the United States, comparable obligations arise under state law, including the Illinois Biometric Information Privacy Act (740 ILCS 14), which prohibits the disclosure or sale of biometric identifiers without consent and provides a private right of action; Texas Business and Commerce Code § 503.001; and Washington RCW 19.375. Other jurisdictions may impose similar restrictions.

    You are solely responsible for the lawfulness of any index you create, import or hold. This notice is provided for information only and does not constitute legal advice.

**Run it:** **Update performers** on [the StashNet page](stashnet-page.md) (the **Update performer gallery** task). Each run reads only what's new, and a stopped run picks up where it left off.

**Try it:** [Playground](../developers/playground.md) → **Identify**. In [StashGifs](https://github.com/evolite/stashgifs), turn on **Suggest performers**. API: [`identify`](../developers/plugin-api.md#identify).

!!! tip "Build on it"
    StashNet doesn't do these itself, but a plugin can:

    - **Review your library.** Run [`identify`](../developers/plugin-api.md#identify) on scenes and images without performers, and accept or skip each suggestion. Stash's Identify needs a stash-box fingerprint and skips images; suggestions need neither.
    - **Review only what matters.** Skip anyone who isn't a favourite or is in fewer than, say, 5 of your scenes.
    - **Catch wrong performers.** A performer on a scene that `identify` never finds there may have been added by mistake. List those scenes for a second look.
    - **Confirm with a name.** A name read by [`text`](../developers/plugin-api.md#text) with `names: ['performer']` is a second signal.
    - **Choose profile pictures.** For performers without one, run [`identify`](../developers/plugin-api.md#identify) across their scenes and offer the frame where they're largest and match best.
    - **Check performer images.** Before a scraped or downloaded picture becomes a performer's image, `identify` it and keep it only if the performer is in it.
    - **Performer chapters.** `identify` a scene at moments across it and add a marker where each performer comes on screen.

## How performers are learned

![How a performer is learned: a scene or image with performers added in Stash; large, clear people in its frames; one fits when it looks like one of the item's performers, clearly more than its other performers, with no performer who isn't on the item looking as much like it; then it is learned, up to 16 per performer without near-copies](../learning.svg)

1. **Profile pictures** give each performer a first picture.
2. **Scenes and images** add more: up to 8 scenes (5 frames each) and 12 images per performer, those where they're alone first. A picture is learned when it's large, clear, and clearly more like this performer than anyone else.
3. **No profile picture:** the same person in 3 frames where they're the only performer becomes their first.

- Up to 16 pictures each; near-copies are skipped, and full performers' later scenes aren't read.
- Matching uses an average per performer, so more pictures don't slow it down.
- Add every performer in a scene, so each person can be placed.

## Speed or accuracy

Chosen under **Performers** on the StashNet page, before the first update; nothing is read until you choose. The bars beside each choice compare accuracy and first-update time for your library.

- **Indexes only:** reads no files; suggests only from the indexes you add, linked by stash-box ID or a name or alias only one entry has. Least accurate.
- **Low:** one scene per performer, right about 9 times in 10, from what Stash generated (covers, marker screenshots, previews, thumbnails). Pick this on a NAS or a CPU.
- **Medium:** all their scenes and images, about as accurate, reading more of the same files.
- **High:** all their scenes and images from your video and image files, for a local disk. Twice the pictures, about as accurate.
- **Off:** no performers.

- Items without a Stash preview or thumbnail are read from their files at every choice ([Your Stash library](../getting-started/requirements.md#your-stash-library)).
- Switching to a faster choice keeps what was learned; switching back reads only what wasn't read. **High** reads again from the files.

Measured in [Accuracy](../reference/accuracy.md#speed-or-accuracy).

## Add pictures yourself

- **Drop folder:** photos in `<stash config>/stashnet/faces/<Performer name>/`. A new name adds a new performer.
- **[Performer indexes](#your-own-indexes):** enough on their own with **Indexes only**.

## Auto-update

**Auto-update** runs **Update performer gallery**, **Update search index** and **Read text** right after you add, edit or delete a performer, scene, image or marker, so new items are found within minutes and deleted ones stop being suggested.

StashNet hears about changes through **StashNet hooks**, a second entry under **Settings → Plugins** that is installed with StashNet. Keep it enabled. It runs inside Stash, so scans aren't slowed down by starting StashNet for every file.

Pick one of three modes in **General → Settings** on the StashNet page:

- **Off**: the updates run only when you start them.
- **On**: right after each change, as described below.
- **Relaxed**: at most once a day. An edit is noted; the updates run a day after the last ones, once nothing has changed for 10 minutes. New items can take a day to show up, but StashNet reads media less often: useful when the ML server shares a machine or a GPU with other work. Deleted scenes, images and markers stop being suggested at once; they leave the index at the next update.

With **On**:

- Each runs only once you've run it yourself the first time, as a first run can take hours.
- It asks Stash only for what changed since the last update (and, for the gallery, every item of a performer whose profile picture changed), and forgets what you deleted, so an edit costs seconds on any library. Once a day, and whenever you run an update yourself, it checks the whole library, which also finds sprites Stash made since.
- **Read text** waits for **Update search index** to end.
- It waits until no edit has come in for a minute, so a bulk edit finishes first, and starts at least 5 minutes after the last auto-update ended, so edits that keep coming run it every few minutes, not after each one. Meanwhile the job shows 0% and the log says it's waiting.
- Edits the updates don't read don't run it: a rating, a play count, a favourite, or a performer's tags or other details than their name, aliases, gender, picture and Stash IDs. Other plugins that rate or tag performers often (auto-raters, sync plugins) don't keep it busy.
- While it rebuilds the people index after a performer changed, performer suggestions use the index there; a performer just added is suggested once that build ends.
- Stash's own jobs queued behind it, such as **Generate**, go first, so new items have their previews and sprites when it reads them.
- Bulk edits run it twice at most: edits made while it runs queue one more round.
- Only what changed is read: with nothing new, an update takes seconds.
- Once a day without edits, a plugin opening StashNet (`health`) runs it too, which checks your catalogs for new indexes.

## How suggestions work

![How performers are learned and matched. Build: profile pictures and scenes they're in; 4 stills per scene; buffalo_l finds people and turns each into a 512-d vector; only one of the item's performers is kept; up to 16 each; one average per person in the people list, with the performer indexes you add. Match: a frame; 7 more from 12 seconds around it; the same person followed through every frame; 8 frames averaged with the one on screen counting double; the top 3 at cosine 0.25 or more](../identify.svg)

1. **8 frames are read,** around a moment (`at`, or `?t=` in a link) or across the scene.
2. **People are found** in each frame by the ML server (`buffalo_l`).
3. **Each person is followed** through the frames and scored against everyone. The frame on screen counts double.
4. **Up to 3 performers per person** come back, best first.

![Every picture is a dot, and the same performer's pictures land close together around their average. The 8 frames of a person land near each other; their weighted mean, with the frame on screen counting double, is compared with every average, and the 3 most alike are the suggestions](../performer-map.svg)

- Send the frame on screen with its scene for the best results.
- Right about 9 times in 10 with 8 frames ([Accuracy](../reference/accuracy.md)), in under a second on a GPU.

## Results

- **`local: true`:** one of your performers.
- **`local: false`:** a performer from one of your indexes who isn't in your Stash, with what's needed to add them.
- **Score:** 0 to 1. Above 0.40 is a strong match.
- Each performer appears once; `exclude_ids` leaves out those already on the item.
- **Suggest genders** limits the genders, by each performer's gender in Stash.
- **Match threshold** higher: fewer, surer suggestions ([Configuration](../getting-started/configuration.md#choosing-a-match-threshold)).

## Same Type

Finds who matches one of your performers best, or the person in a scene, an image or a picture: in your library, and by face in your [performer indexes](#your-own-indexes). They needn't look alike: the face is one trait, and can be left out. Each trait they share says how well it matches, such as 87 % for breast size.

- **Hard facts first:** ethnicity, height, age and breast size have to match: the same ethnicity, within 8 cm, 8 years and 2 cups. Anyone else isn't compared, however alike the face. They come from your performers' fields in Stash; someone with a fact missing stays in while at least half are known.
- **Then similarity:** the face ranks who is left; body, hair, eyes and fake or natural move them up or down.
- **Face:** each person's average face, as a whole. It can't look for the same nose or eyes.
- **Body** compares bust, waist and hips, from **Measurements** such as `32D-24-35`, `36-24-35` or in cm. A performer without measurements isn't compared by body.
- **Breast size** comes from the measurements too. For a performer without any, it's guessed from their profile picture and up to 8 scene frames and images StashNet recognised their face in. What in a picture says breast size ships with StashNet: nothing is learned on your machine, and no measured performers are needed. Enough to tell small from large, not a B from a C. A picture that shows more counts for more; one that hardly shows the chest isn't used, and with none that does there's no guess. A guess may be 1 cup further off, and answers mark it. **Update performer gallery** reads the pictures, with **Visual search** on.
- **A picture of someone who isn't in your Stash** is compared by face and breast size only.
- Two performers whose faces score about 0.5 or more may be one person added twice.

**Try it:** [Playground](../developers/playground.md) → **Performer**. API: [`performer`](../developers/plugin-api.md#performer): what is known of someone, and who matches them.

## Your own indexes

Indexes add people who aren't in your Stash yet. How to add or make one: [Index format](../developers/index-format.md).

!!! info "Personal, non-commercial use"
    The `buffalo_l` model is for personal, non-commercial use. See [Model licences](../getting-started/configuration.md#model-licences).
