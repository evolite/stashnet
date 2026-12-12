# Performer Identification

Names the people in a frame, an image or a whole scene: your performers and, with [external sources](#external-sources) on, female StashDB and FansDB performers who aren't in your Stash yet.

**Needs:** Immich ML and a face gallery (**Tasks → StashNet: Update face gallery**).

**Try it:** [StashNet Playground](../tools/playground.md) → **Identify**. In [StashGifs](https://github.com/evolite/stashgifs), turn on **Suggest performers**.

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
2. In **Settings → Plugins → StashNet**, turn on **Fetch external sources: StashDB (female)**, **FansDB (female)**, or both.
3. Run **Update faces**.

To remove one, press **Remove** next to it under **Face databases** in [Tools → StashNet](../tools/stashnet.md). That deletes its faces and turns its setting off.

| Source | Performers | Download |
|---|---|---|
| StashDB (female) | about 55,000 | about 82 MB |
| FansDB (female) | about 9,400 | about 11 MB |

Each update downloads a database only when it has changed; **Auto-update every N hours** keeps them current.

!!! info "Personal, non-commercial use"
    The databases and the `buffalo_l` face model are for personal, non-commercial use. To have a performer removed, [open an issue](https://github.com/evolite/stashnet/issues) with their StashDB or FansDB ID.

!!! tip "Build on it"
    StashNet doesn't do these by itself, but a plugin you write could:

    - Suggest performers for scenes that have none, as a review queue.
    - Spot co-stars missing from a scene: identify it with `exclude_ids` set to the performers already on it.
    - Offer to create a performer from a StashDB or FansDB match. StashGifs does this.
