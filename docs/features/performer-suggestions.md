# Performer Suggestions

Suggests the performers in a frame, an image or a whole scene: performers from your library, and performers from your [performer indexes](#your-own-indexes) who aren't in your Stash yet.

**Needs:** the ML server, and a performer gallery (**Tasks → StashNet: Update performer gallery**) or a performer index. On a NAS, the performer indexes alone are enough: [Speed or accuracy](performer-learning.md#speed-or-accuracy).

**Try it:** [StashNet Playground](../tools/playground.md) → **Identify**. In [StashGifs](https://github.com/evolite/stashgifs), turn on **Suggest performers**.

![How performers are learned and matched. Build: profile pictures and scenes they're in; 4 stills per scene; buffalo_l finds people and turns each into a 512-d vector; only one of the item's performers is kept; up to 16 each; one average per person in the people list, with the performer indexes you add. Match: a frame; 7 more from 12 seconds around it; the same person followed through every frame; 8 frames averaged with the one on screen counting double; the top 3 at cosine 0.25 or more](../identify.svg)

!!! tip "Build on it"
    StashNet doesn't make these suggestions itself, but a plugin can:

    - **Review your library.** Run [`identify`](../developers/plugin-api.md#identify) on scenes and images without performers, and accept or skip each suggestion. Stash's Identify needs a stash-box fingerprint and skips images; suggestions need neither.
    - **Review only what matters.** Skip anyone who isn't a favourite or is in fewer than, say, 5 of your scenes.
    - **Catch wrong performers.** A performer on a scene that `identify` never finds there may have been added by mistake. List those scenes for a second look.
    - **Tag the right person.** For a tag such as "glasses", [`search`](../developers/plugin-api.md#search) the scene, `identify` the performers on screen at each hit, and tag only them.
    - **Confirm with a name.** A name read by [`text`](../developers/plugin-api.md#text) with `names: ['performer']` is a second signal.

## How it works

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

A performer index is a set of vectors with the performers they belong to ([format](../developers/index-format.md)). Add yours under **Performers → Indexes** in [Tools → StashNet](../tools/stashnet.md), by:

- pasting the web address of a `.zip` index and pressing **Add**;
- pasting the web address of a catalog, a list of indexes that is kept up to date, and pressing **Add**; or
- unzipping an index into `<stash config>/stashnet/external/<name>/`.

**Remove** deletes an index again.

Add only the indexes you need: each one is another set of performers a person can be mistaken for. An index can carry stash-box IDs. Its performers are linked to yours by the same ID, or by a name or alias that only one entry has, and StashNet then suggests yours.

With **Performers**: **Performer indexes only**, these linked performers are suggested even when StashNet learns nothing from your library.

!!! info "Personal, non-commercial use"
    The `buffalo_l` model is for personal, non-commercial use. See [Model licences](../getting-started/configuration.md#model-licences).
