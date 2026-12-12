# Performer Identification

Names the people in a frame, an image or a whole scene, from your performers and, with [external sources](external-sources.md) on, StashDB and FansDB.

**Needs:** Immich ML and a face gallery (**Tasks → StashNet: Update face gallery**).

**Try it:** [Playground](../using/playground.md) → **Identify**. In [StashGifs](https://github.com/evolite/stashgifs), turn on **Suggest performers**.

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

Raise **Match threshold** for fewer, surer suggestions ([Configuration](../getting-started/configuration.md)). With 8 frames, the right performer is found 83 % of the time ([Accuracy](../reference/accuracy.md)), in under a second on a GPU.
