# Performer Identification

Names the people in a frame, an image or a whole scene: your performers and, with [external sources](#external-sources) on, female StashDB and FansDB performers who aren't in your Stash yet.

**Needs:** Immich ML and a face gallery (**Tasks → StashNet: Update face gallery**).

**Try it:** [StashNet Playground](../tools/playground.md) → **Identify**. In [StashGifs](https://github.com/evolite/stashgifs), turn on **Suggest performers**.

!!! tip "Build on it"
    StashNet doesn't do these by itself, but a plugin you write could:

    - Name performers in scenes stash-box doesn't know: Stash's Identify needs a fingerprint match, so amateur and re-encoded files get nothing, but faces still match.
    - Tag performers on images and galleries, which have no fingerprints at all.
    - Flag likely mistakes: performers on a scene whose face StashNet never matches there.
    - Tag the right performer: search a scene for a tag such as "tattoos", identify who's on screen at each hit, and tag only them, not their co-stars.

## How it works

1. **8 frames are read,** around a moment (`at`, or `?t=` in a link) or across the scene.
2. **Faces are found** by Immich ML (`buffalo_l`).
3. **Each face on screen is followed** through the frames and scored against everyone. The frame on screen counts double.
4. **Up to 3 people per face** come back, best first.

Send the frame on screen with its scene for the best results.

## Results

- **`local: true`:** one of your performers.
- **`local: false`:** a StashDB or FansDB performer not in your Stash, with what's needed to add them.
- **Score:** 0 to 1. Above 0.40 is a strong match.
- Each person appears once. `exclude_ids` leaves out performers already on the item.

Set **Suggest genders** to only see the genders you want; it uses the gender on each performer in Stash. Raise **Match threshold** for fewer, surer suggestions ([Configuration](../getting-started/configuration.md)). With 8 frames, the right performer is found 83 % of the time ([Accuracy](../reference/accuracy.md)), in under a second on a GPU.

## External sources

Face databases of female StashDB and FansDB performers, updated weekly: 1 to 3 face vectors per performer (no images), with their stash-box ID, name, aliases and picture link. When one of your performers is the same person, StashNet suggests yours.

1. Add the site under **Settings → Metadata Providers**, with your API key.
2. Under **Face databases** in [Tools → StashNet](../tools/stashnet.md), press **Add** next to it. It's downloaded right away.

**Remove** next to it deletes it again.

| Source | Performers | Download |
|---|---|---|
| StashDB (female) | ~55,000 | ~82 MB |
| FansDB (female) | ~9,400 | ~11 MB |

Each update downloads a database only when it has changed; **Auto-update every N hours** keeps them current.

!!! info "Personal, non-commercial use"
    The databases and the `buffalo_l` face model are for personal, non-commercial use. To have a performer removed, [open an issue](https://github.com/evolite/stashnet/issues) with their StashDB or FansDB ID.
