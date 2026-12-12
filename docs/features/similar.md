# Similar

Finds markers, images and scene moments that look like the one you're watching: the same pose, angle or setting, without words.

**Needs:** the [content index](content-indexing.md). Immich ML only for the frame on screen.

**Try it:** [StashNet Playground](../tools/playground.md) → **Similar**. API: [`similar`](../developers/plugin-api.md#similar).

## How it works

1. **The starting picture** is the item's saved pictures: a marker, image or clip as a whole, a scene at its current moment. Or send the frame on screen.
2. **Every picture in the index is compared** with it.
3. **The closest come first,** leaving out the item and the rest of its scene.

!!! tip "Build on it"
    StashNet only gives the answers. To use them like this, build it into your own plugin:

    - Suggest tags for the frame on screen: those of the items that look most like it. StashGifs does this.
    - An "up next" row after a scene ends.
    - Related markers and images on a scene's page.
