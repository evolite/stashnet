# Performer Identification

Names the people in a frame, an image or a whole scene: your performers and, with [external sources](#external-sources) on, StashDB and FansDB performers who aren't in your Stash yet.

**Needs:** the ML server, and a face gallery (**Tasks → StashNet: Update face gallery**) or a face database ([external sources](#external-sources)). On a NAS, the face databases alone are enough: [Speed or accuracy](face-learning.md#speed-or-accuracy).

**Try it:** [StashNet Playground](../tools/playground.md) → **Identify**. In [StashGifs](https://github.com/evolite/stashgifs), turn on **Suggest performers**.

![How a face is learned and matched. Build: profile pictures and scenes they're in; 4 stills per scene; buffalo_l finds faces and turns each into a 512-d vector; only a face of a performer on it is kept; up to 16 faces each; one average face per person in the people list, with StashDB and FansDB. Match: a frame; 7 more from 12 seconds around it; the same face followed through every frame; 8 frames averaged with the one on screen counting double; the top 3 at cosine 0.25 or more](../identify.svg)

!!! tip "Build on it"
    StashNet doesn't do these by itself, but a plugin you write could:

    - **Review your whole library.** Run [`identify`](../developers/plugin-api.md#identify) on every scene and image without performers, and show the matches one at a time to accept or skip. Stash's Identify only matches files stash-box has a fingerprint for and doesn't cover images; faces need neither.
    - **Review only the performers you care about.** Leave out suggestions for anyone who isn't a favourite or is in fewer than, say, 5 of your scenes, so a large library leaves a short list to review.
    - **Catch wrong performers.** A performer on a scene whose face `identify` never finds there was probably added by mistake: list those scenes for a second look.
    - **Tag the right performer.** For a tag about a person, such as "tattoos", [`search`](../developers/plugin-api.md#search) the scene for it, `identify` who's on screen at each hit, and tag only them, not their co-stars.
    - **Confirm with the name on screen.** A performer's name or account handle read by [`text`](../developers/plugin-api.md#text) with `names: ['performer']` is a second signal for a face match.

    More ideas: [Endless Possibilities](../developers/ideas.md).

## How it works

1. **8 frames are read,** around a moment (`at`, or `?t=` in a link) or across the scene.
2. **Faces are found** by the ML server (`buffalo_l`).
3. **Each face on screen is followed** through the frames and scored against everyone. The frame on screen counts double.
4. **Up to 3 people per face** come back, best first.

![Every face is a dot, and the same person's faces land close together around their average face. The 8 frames of a face land near each other; their weighted mean, with the frame on screen counting double, is compared with every average face, and the 3 most alike are the answer](../face-map.svg)

Send the frame on screen with its scene for the best results.

## Results

- **`local: true`:** one of your performers.
- **`local: false`:** a StashDB or FansDB performer not in your Stash, with what's needed to add them.
- **Score:** 0 to 1. Above 0.40 is a strong match.
- Each person appears once. `exclude_ids` leaves out performers already on the item.

Set **Suggest genders** to only see the genders you want; it uses the gender on each performer in Stash. Raise **Match threshold** for fewer, surer suggestions ([Configuration](../getting-started/configuration.md)). With 8 frames, the right performer is found 91.5 % of the time ([Accuracy](../reference/accuracy.md)), in under a second on a GPU.

## External sources

Face databases of StashDB and FansDB performers, three per site (female, male, and other genders), updated weekly: 1 to 3 face vectors per performer (no images), with their stash-box ID, name, aliases and picture link. When one of your performers is the same person, StashNet suggests yours.

1. Add the site under **Settings → Metadata Providers**, with your API key.
2. Under **Face databases** in [Tools → StashNet](../tools/stashnet.md), press **Add** next to it. It's downloaded right away.

**Remove** next to it deletes it again.

| Source | Performers | Download |
|---|---|---|
| StashDB (female) | ~55,000 | ~82 MB |
| StashDB (male) | ~27,000 | ~40 MB |
| StashDB (other genders) | ~4,900 | ~7 MB |
| FansDB (female) | ~9,400 | ~11 MB |
| FansDB (male) | ~2,600 | ~3 MB |
| FansDB (other genders) | ~850 | ~1 MB |

Add only the ones you collect: every database added is another set of people a face can be mistaken for. One site's databases all need that site under **Metadata Providers**, and a performer is never matched to two entries of one site. The male and other databases need StashNet 0.19.0 or later.

Each update downloads a database only when it has changed; **Auto-update** keeps them current.

Your performers linked to StashDB or FansDB in Stash, or with a name or alias only one entry there has, are suggested as yours from these faces, even when StashNet learns no faces from your library (**Faces**: **Face databases only**).

!!! info "Personal, non-commercial use"
    The databases and the `buffalo_l` face model are for personal, non-commercial use. To have a performer removed, [open an issue](https://github.com/evolite/stashnet/issues) with their StashDB or FansDB ID.
